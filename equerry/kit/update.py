"""The updater: verify, widening check, stage, preflight, switch, health, roll back.

``run_update`` takes a source directory (a checkout or an unpacked tag holding the release),
and walks the steps of the design in order, stopping at the first that fails::

    session health of what is live now (roll back to last-good if it fails)
    -> bring the shared regions in line with what is live (idempotent, every run)
    -> validate the manifest, verify files, re-derive capabilities, verify the signature
    -> widening check (hold the whole release before staging); no downgrade below last-good
    -> unsigned and not confirmed: announce only
    -> stage generations/N -> preflight in a throwaway home -> switch ``current`` (one rename,
       under the lock) and link what is new -> health -> or ``current`` goes back

``last-good`` moves to a generation only after that generation's own updater has completed one
run successfully (:func:`run_selfcheck`, recorded as ``kit_code_verified``), so the channel never
has a last-good whose updater has not been seen to work.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import regions, state as st
from ._atomic import file_lock
from .checks import run_checks
from .hashing import sha256_bytes, tree_hash
from .place import (PlacementError, drop_unshipped, hook_entries, is_ours, move_to_trash, place_links, place_regions, prune_generations,
                    switch_generation)
from .release import (BOOTSTRAP_REL, KIT_CODE_DIR, LIST_CAPABILITIES, RELEASE_FILE, UNREADABLE, build_release,
                      component, load_release, source_files, target_prefix)
from .state import DEFAULT_REF, DEFAULT_URL
from .verify import SIGNED, VerificationError, check_release, verify_signature

CLONE_TIMEOUT_S = 120
SYNC_ATTEMPTS = 3
SYNC_BACKOFF_S = 0.05
HealthCheck = Callable[..., list[str]]


@dataclass
class Outcome:
    """What an update did: ``status`` is one of up-to-date, available, held, applied, rolled-back,
    refused, paused, not-installed, error."""

    status: str
    message: str = ""
    generation: int | None = None


# --- helpers ------------------------------------------------------------------------------------

def optional_components(state: dict) -> frozenset[str]:
    """Components the person declined or that are held: their absence is not a health problem."""
    return frozenset({h["item"] for h in state["held"]} | set(state["declined"]))


def release_label(release: dict) -> str:
    """``version (commit prefix)``: how a release is named in the ledger and in holds."""
    return release["version"] + (f" ({release['commit'][:8]})" if release["commit"] else "")


def version_key(version: str) -> tuple[int, ...]:
    """The numbers in a version, for ordering (``1.0.10`` after ``1.0.9``)."""
    return tuple(int(n) for n in re.findall(r"\d+", version))


def widened_capabilities(accepted: dict | None, new: dict) -> list[str]:
    """What ``new`` may do beyond ``accepted`` (empty: nothing wider). The bootstrap counts, by hash."""
    accepted = accepted or {}
    wider = [f"{key}: {item}" for key in LIST_CAPABILITIES
             for item in sorted(set(new.get(key, [])) - set(accepted.get(key, [])))]
    if accepted.get("bootstrap_sha256") != new.get("bootstrap_sha256"):
        wider.append(f"bootstrap: changed ({str(new.get('bootstrap_sha256'))[:12]})")
    return wider


def merge_capabilities(accepted: dict | None, new: dict) -> dict:
    """``accepted`` widened to include everything ``new`` declares."""
    merged = dict(accepted or {})
    for key in LIST_CAPABILITIES:
        merged[key] = sorted(set(merged.get(key, [])) | set(new.get(key, [])))
    merged["bootstrap_sha256"] = new.get("bootstrap_sha256")
    merged["instructions_sha256"] = new.get("instructions_sha256")
    return merged


def generation_matches(gen: Path, release: dict) -> bool:
    """Whether the generation at ``gen`` already holds exactly the files ``release`` ships."""
    return all((gen / e["path"]).is_file() and sha256_bytes((gen / e["path"]).read_bytes()) == e["sha256"]
               for comp in release["components"] for e in comp["files"])


def hold(lay: st.Layout, item: str, reason: str, **extra) -> None:
    """Record a held item (replacing an earlier hold of the same item)."""
    def change(state):
        state["held"] = [h for h in state["held"] if h["item"] != item]
        state["held"].append({"item": item, "reason": reason, **extra})
    st.edit_state(lay, change)


def fetch_source(url: str, ref: str, dest: Path) -> Path:
    """Clone ``url`` at ``ref`` into ``dest``, with its history (adopt needs earlier shipped versions)."""
    problem = "could not fetch the release source"
    try:
        run = subprocess.run(["git", "clone", "--quiet", "--branch", ref, url, str(dest)],
                             capture_output=True, text=True, timeout=CLONE_TIMEOUT_S)
    except (OSError, subprocess.SubprocessError) as exc:  # no git on this machine, or a clone that never ends
        raise RuntimeError(problem) from exc
    if run.returncode != 0:
        raise RuntimeError(problem)
    return dest


def copy_component(source: Path, comp: dict, root: Path) -> None:
    """Copy the files of ``comp`` from ``source`` into ``root`` (a generation, or its ``pending/`` folder)."""
    for entry, src in source_files(source, comp):
        dest = root / entry["path"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)


def write_release_file(gen: Path, release: dict) -> None:
    """Write ``release.json`` into a generation folder."""
    (gen / RELEASE_FILE).write_text(json.dumps(release, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def stage_release(lay: st.Layout, release: dict, source: Path, *, number: int | None = None) -> int:
    """Build generation ``number`` (default: the next) from ``source``; it appears whole or not at all."""
    numbers = st.generation_numbers(lay)
    number = number if number is not None else (numbers[-1] + 1 if numbers else 1)
    lay.generations_dir.mkdir(parents=True, exist_ok=True)
    staging = lay.generations_dir / f".staging-{number}"
    if staging.exists():
        move_to_trash(lay, staging, reason="stale-staging")
    for comp in release["components"]:
        copy_component(source, comp, staging)
    write_release_file(staging, release)
    staging.rename(lay.generation(number))
    return number


def preflight(lay: st.Layout, gen: Path, release: dict, *, block_mode: str = "import") -> list[str]:
    """Place the generation into a throwaway home and run the probes there."""
    from .place import place_release
    with tempfile.TemporaryDirectory(prefix="equerry-kit-preflight-") as tmp:
        fixture = st.Layout(Path(tmp).resolve() / "home", lay.source)  # resolved: links are relative
        fixture.claude_dir.mkdir(parents=True)
        gen = gen.resolve()
        statuses = place_release(fixture, release, base=gen, block_mode=block_mode)
        problems = [f"{item}: {status}" for item, (status, _) in statuses.items()
                    if status not in ("placed", "written", "unchanged")]
        return problems + run_checks(home=fixture.home, base=gen, release=release)


def rollback_to_last_good(lay: st.Layout, *, why: str) -> bool:
    """Rename ``current`` back to ``last-good``; ``False`` if there is nothing to go back to."""
    good, now = st.link_generation(lay.last_good), st.link_generation(lay.current)
    if good is None or good == now:
        return False
    switch_generation(lay, lay.current, good)
    st.log(lay, "rolled-back", to=good, why=why)
    st.notify(lay, "equerry kit: went back to the previous version because the new one failed its checks.")
    return True


def session_health(lay: st.Layout, *, health: HealthCheck) -> list[str]:
    """Health of what is live now; if it fails, roll back to ``last-good``. Returns the problems."""
    if st.link_generation(lay.current) is None:
        return []
    state = st.load_state(lay)
    problems = health(home=lay.home, base=lay.current, release=load_release(lay.current),
                      optional=optional_components(state), settled=True)
    if problems:
        rollback_to_last_good(lay, why="; ".join(problems)[:200])
    return problems


# --- shared regions: idempotent, every run -----------------------------------------------------------

def sync_regions(lay: st.Layout, release: dict, *, block_mode: str) -> None:
    """Bring the links, the shared regions and the bootstrap in line with the live release, under the
    conffile rule; edited ones are held with the shipped text staged under ``pending/``, and staged
    again from the live release when another generation was live before. A held skill or hook whose live path
    is empty waits for nothing (an ``accept`` that stopped midway): the shipped one is put there.

    Safe to run any number of times. May raise :class:`regions.Conflict` (see :func:`settle`)."""
    _restage_held(lay, release)
    _place_held_and_gone(lay, release)
    state = st.load_state(lay)
    skip = optional_components(state)
    base = lay.current
    link_status, _ = place_links(lay, release, base=base, skip=skip)
    drop_unshipped(lay, release)
    statuses = dict(link_status)
    statuses.update(place_regions(lay, release, base=base, recorded=state["regions"], block_mode=block_mode,
                                  old=state["entries"], skip=skip))
    number = st.link_generation(lay.current)
    new_entries = hook_entries(base, lay.home)
    for item, (status, digest) in statuses.items():
        if status == "held":
            _stage_pending(lay, release, item, number)
        elif status == "declined":
            st.log(lay, "kept-declined", item=item)
        elif digest and item.split(":")[0] in ("instruction", "settings"):
            def record(s, i=item, d=digest):
                s["regions"][i] = d
                if i.startswith("settings"):
                    s["entries"][i] = new_entries
            st.edit_state(lay, record)
    refresh_bootstrap(lay, state)


def copy_pending(lay: st.Layout, comp: dict, number: int) -> Path:
    """The shipped version of ``comp`` under generation ``number``'s ``pending/``; written if it is not there
    yet, or not whole. It appears whole or not at all."""
    pending = lay.generation(number) / "pending" / target_prefix(comp)
    src = lay.generation(number) / target_prefix(comp)
    if not src.exists() or (pending.exists() and tree_hash(pending) == tree_hash(src)):
        return pending
    pending.parent.mkdir(parents=True, exist_ok=True)
    tmp = pending.with_name(f".{pending.name}.copying")
    for old in (tmp, pending):
        if old.exists():
            move_to_trash(lay, old, reason="unfinished")
    shutil.copy2(src, tmp) if src.is_file() else shutil.copytree(src, tmp, ignore_dangling_symlinks=True)
    tmp.rename(pending)
    return pending


def _fill_generations(lay: st.Layout, placement: dict) -> None:
    """Move an item staged under ``pending/`` to its place, in every generation that lacks it there (only adopt
    leaves one so): any of them may be live again, and the link goes through ``current``."""
    for number in st.generation_numbers(lay):
        pending = lay.generation(number) / "pending" / placement["target"]
        dest = lay.generation(number) / placement["target"]
        if pending.exists() and not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(pending), str(dest))


def _place_held_and_gone(lay: st.Layout, release: dict) -> None:
    """End the hold of each skill or hook with nothing at its live path, so that it is linked like the others."""
    held = {h["item"] for h in st.load_state(lay)["held"]}
    for comp in component(release, "skill") + component(release, "hook"):
        live = lay.home / comp["placement"]["live"]
        if comp["id"] in held and not (live.exists() or live.is_symlink()):
            _fill_generations(lay, comp["placement"])
            st.edit_state(lay, lambda s, i=comp["id"]: s.update(held=[h for h in s["held"] if h["item"] != i]))
            st.log(lay, "nothing-held", item=comp["id"])


def _restage_held(lay: st.Layout, release: dict) -> None:
    """Point each held item at the live generation, so that ``accept`` installs what is live; the person's
    version is not touched. An item the live release does not ship has nothing to accept: its hold ends.
    Only what is still held when the state is written is changed (a ``decline`` in between stands)."""
    number = st.link_generation(lay.current)
    shipped = {c["id"]: c for c in release["components"]}
    stale = [h["item"] for h in st.load_state(lay)["held"]
             if h.get("generation", number) != number]  # a held release, or the bootstrap's entry, has none
    if not stale:
        return
    pending = {i: st.home_relative(lay, copy_pending(lay, shipped[i], number)) for i in stale if i in shipped}

    def change(state):
        state["held"] = [{**h, "generation": number, "pending": pending[h["item"]]} if h["item"] in pending else h
                         for h in state["held"] if h["item"] in pending or h["item"] not in stale]
    st.edit_state(lay, change)
    for item in stale:
        st.log(lay, "restaged" if item in shipped else "no-longer-shipped", item=item, generation=number)


def _stage_pending(lay: st.Layout, release: dict, item: str, number: int) -> None:
    pending = copy_pending(lay, next(c for c in release["components"] if c["id"] == item), number)
    if not any(h["item"] == item for h in st.load_state(lay)["held"]):
        hold(lay, item, "edited by the person; the shipped version is staged", generation=number,
             pending=st.home_relative(lay, pending))
        st.log(lay, "held", item=item, why="edited")


def settle(lay: st.Layout, *, block_mode: str | None = None, sleep: Callable[[float], None] = time.sleep) -> bool:
    """:func:`sync_regions` for what is live, retried a few times if a shared file keeps changing under
    us (Claude Code writes settings.json too). Never raises: a failure is a ledger line, and the next
    run tries again."""
    state = st.load_state(lay)
    if st.link_generation(lay.current) is None:
        return True
    mode = block_mode or state["block_mode"]
    for attempt in range(SYNC_ATTEMPTS):
        try:
            sync_regions(lay, load_release(lay.current), block_mode=mode)
            return True
        except regions.Conflict:
            sleep(SYNC_BACKOFF_S * (attempt + 1))
        except (OSError, UnicodeError, VerificationError) as exc:
            st.log(lay, "sync-failed", why=type(exc).__name__)
            return False
    st.log(lay, "sync-deferred", why="a shared file kept changing; the next run will retry")
    return False


def refresh_bootstrap(lay: st.Layout, state: dict) -> None:
    """Install the generation's bootstrap if the person accepted it (its hash is the accepted one)."""
    shipped = lay.current / KIT_CODE_DIR / BOOTSTRAP_REL
    if not (shipped.is_file() and lay.bootstrap.is_file()):
        return
    wanted = sha256_bytes(shipped.read_bytes())
    if wanted != sha256_bytes(lay.bootstrap.read_bytes()) and wanted == (state["accepted"] or {}).get("bootstrap_sha256"):
        install_bootstrap(lay, shipped)
        st.log(lay, "bootstrap-updated")


def install_bootstrap(lay: st.Layout, source_file: Path) -> None:
    """Copy the stdlib-only bootstrap to ``data/bin/update`` (executable)."""
    lay.bootstrap.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source_file, lay.bootstrap)
    lay.bootstrap.chmod(0o755)


# --- verification of a generation's own updater -------------------------------------------------------

def running_generation() -> int | None:
    """The generation this code runs from (``.../generations/N/kit_code/equerry_kit/``), if any."""
    parts = Path(__file__).resolve().parents
    if len(parts) > 3 and parts[1].name == "kit_code" and parts[2].name.isdigit() and parts[3].name == "generations":
        return int(parts[2].name)
    return None


def mark_verified(lay: st.Layout, number: int) -> None:
    """Record that generation ``number``'s updater completed a run, and make it ``last-good`` if it is live."""
    if st.link_generation(lay.current) == number:  # first: stopped in between, the self-check is run again
        switch_generation(lay, lay.last_good, number)
    st.edit_state(lay, lambda s: s["kit_code_verified"].__setitem__(
        slice(None), sorted(set(s["kit_code_verified"]) | {number})))
    st.log(lay, "verified", generation=number)


def run_selfcheck(*, home: str | Path | None = None, health: HealthCheck = run_checks,
                  number: int | None = None) -> Outcome:
    """The first run of a new generation's own updater: it must see itself healthy. On success the
    generation is verified and becomes ``last-good``; on failure ``current`` goes back."""
    lay = st.layout(home)
    number = number if number is not None else running_generation()
    now = st.link_generation(lay.current)
    if number is None or number != now:
        return Outcome("error", "the self-check runs from the live generation's own code")
    problems = session_health(lay, health=health)
    if problems:
        return Outcome("rolled-back", "; ".join(problems)[:200])
    mark_verified(lay, number)
    return Outcome("up-to-date", f"generation {number} verified", number)


# --- the update ---------------------------------------------------------------------------------

def run_update(*, home: str | Path | None = None, source: str | Path | None = None, url: str | None = None,
               ref: str | None = None, yes: bool = False, block_mode: str | None = None,
               health: HealthCheck = run_checks, signers: Path | None = None) -> Outcome:
    """Apply the release found in ``source`` (default: a clone of ``url`` at ``ref``).

    ``yes`` is the person's own command: it applies a release that is only verified-unsigned.
    It never overrides a failed signature or a widening that has not been accepted."""
    lay = st.layout(home)
    if st.link_generation(lay.current) is None:
        return Outcome("not-installed", "nothing is adopted yet; run `equerry kit adopt`")
    if st.load_state(lay)["uninstalled"]:
        return Outcome("not-installed", "the kit was uninstalled; run `equerry kit adopt` to install it again")
    session_health(lay, health=health)
    state = st.load_state(lay)
    if state["paused"] and not yes:
        return Outcome("paused", "updates are paused (`equerry kit resume`)")
    settle(lay, block_mode=block_mode)
    url = url or state.get("source_url") or DEFAULT_URL
    ref = ref or state.get("channel") or DEFAULT_REF
    with tempfile.TemporaryDirectory(prefix="equerry-kit-source-") as tmp:
        try:
            src = Path(source) if source else fetch_source(url, ref, Path(tmp) / "src")
        except RuntimeError as exc:
            st.log(lay, "error", why=str(exc))
            return Outcome("error", str(exc))
        return _apply(lay, src, state, yes=yes, block_mode=block_mode or state["block_mode"], health=health,
                      signers=signers or lay.signers_file)


def _downgrade(lay: st.Layout, release: dict) -> bool:
    good = st.link_generation(lay.last_good)
    if good is None or not (lay.generation(good) / RELEASE_FILE).is_file():
        return False
    try:
        return version_key(release["version"]) < version_key(load_release(lay.generation(good))["version"])
    except VerificationError:
        return False


def _apply(lay: st.Layout, src: Path, state: dict, *, yes: bool, block_mode: str, health: HealthCheck,
           signers: Path) -> Outcome:
    built_locally = not (src / RELEASE_FILE).is_file()
    try:
        release = build_release(src) if built_locally else load_release(src)
        caps = check_release(src, release, built_locally=built_locally)
        signature = "unsigned" if built_locally else verify_signature(src, signers)
    except (VerificationError, *UNREADABLE) as exc:
        reason = str(exc) if isinstance(exc, VerificationError) else "the release could not be read"
        st.log(lay, "refused", why=reason)
        st.notify(lay, f"equerry kit: refused a release: {st.safe_text(reason, limit=120)}.")
        return Outcome("refused", reason)
    label = release_label(release)
    shown = st.safe_text(label)
    if generation_matches(lay.current, release):
        return Outcome("up-to-date", f"release {label} is already live")
    if _downgrade(lay, release):
        st.log(lay, "refused", release=label, why="older than the last good release")
        return Outcome("refused", f"release {label} is older than the last good one; use `rollback` to go back")
    if f"release:{label}" in state["declined"] or any(h["item"] == f"release:{label}" for h in state["held"]):
        return Outcome("held", f"release {label} is held on this machine (`equerry kit status`)")
    wider = [w for w in widened_capabilities(state["accepted"], caps) if w not in state["accepted_widenings"]]
    if wider:
        hold(lay, f"release:{label}", "widens what it may do: " + "; ".join(wider), widened=wider)
        st.log(lay, "held", release=label, why="widens", widened=wider)
        st.notify(lay, f"equerry kit: release {shown} wants more than you accepted "
                       f"({st.safe_text('; '.join(wider), limit=160)}). See `equerry kit status`.")
        return Outcome("held", "widens: " + "; ".join(wider))
    if signature != SIGNED and not yes:
        st.log(lay, "available", release=label)
        st.notify(lay, f"equerry kit: an update is available ({shown}). See `equerry kit status`.")
        return Outcome("available", f"an update is available ({label}); run `update --yes` to apply it")
    return _stage_and_switch(lay, src, release, caps, label, block_mode=block_mode, health=health)


def _stage_and_switch(lay: st.Layout, src: Path, release: dict, caps: dict, label: str, *, block_mode: str,
                      health: HealthCheck) -> Outcome:
    shown = st.safe_text(label)
    number = stage_release(lay, release, src)
    try:
        problems = preflight(lay, lay.generation(number), release, block_mode=block_mode)
    except OSError as exc:  # this machine's trouble (a full disk): not held, so the next run tries again
        move_to_trash(lay, lay.generation(number), reason="refused")
        reason = f"it could not be tried ({type(exc).__name__})"
        st.log(lay, "refused", release=label, why=reason)
        return Outcome("refused", reason)
    except (VerificationError, *UNREADABLE) as exc:  # its files are not what a release's are
        problems = [f"it could not be tried ({type(exc).__name__})"]
    if problems:
        move_to_trash(lay, lay.generation(number), reason="refused")
        return _refuse(lay, label, "preflight failed: " + "; ".join(problems))
    previous = st.link_generation(lay.current)
    with file_lock(lay.lock_file):
        switch_generation(lay, lay.current, number)
        optional = optional_components(st.load_state(lay))
        links, created = place_links(lay, release, base=lay.current, skip=optional)
        # not a hook: its settings entry would run what the person has there
        theirs = {i for i, (status, _) in links.items() if status == "held" and i.startswith("skill:")}
        problems = health(home=lay.home, base=lay.current, release=release, settled=False, optional=optional | theirs)
        if problems:
            switch_generation(lay, lay.current, previous)
            for live in created:  # links this release added would dangle in the old generation
                if is_ours(lay, live):
                    live.unlink()
    if problems:
        reason = "health failed: " + "; ".join(problems)
        st.log(lay, "rolled-back", release=label, to=previous, why=reason)
        st.notify(lay, f"equerry kit: release {shown} failed its health check and was undone.")
        hold(lay, f"release:{label}", reason)
        return Outcome("rolled-back", reason, previous)
    try:
        for item in sorted(theirs):
            _stage_pending(lay, release, item, number)
    except OSError as exc:  # settle and the next run stage it again
        st.log(lay, "sync-failed", why=type(exc).__name__)
    settle(lay, block_mode=block_mode)
    moved = prune_generations(lay)
    st.edit_state(lay, lambda s: s.update(release={"version": release["version"], "commit": release["commit"]},
                                          accepted=merge_capabilities(s["accepted"], caps)))
    st.log(lay, "applied", release=label, generation=number, pruned=moved)
    st.notify(lay, f"equerry kit: updated to {shown}.")
    return Outcome("applied", f"updated to {label}", number)


def _refuse(lay: st.Layout, label: str, reason: str) -> Outcome:
    st.log(lay, "refused", release=label, why=reason)
    hold(lay, f"release:{label}", reason)
    st.notify(lay, f"equerry kit: release {st.safe_text(label)} did not pass its checks and was not installed.")
    return Outcome("refused", reason)


# --- rollback, accept, decline, pause -------------------------------------------------------------

def rollback(*, home: str | Path | None = None) -> Outcome:
    """Rename ``current`` back to ``last-good`` (or, if they are the same, to the generation before it).
    The release left is held, so the next update does not apply it again."""
    lay = st.layout(home)
    now = st.link_generation(lay.current)
    if now is None:
        return Outcome("not-installed", "nothing is adopted yet")
    try:
        uninstalled = st.load_state(lay)["uninstalled"]
    except UNREADABLE:  # not a state: what is live can still go back
        uninstalled = False
    if uninstalled:
        return Outcome("error", "uninstalled: run `adopt` to install again")
    left = release_label(load_release(lay.current))
    if not rollback_to_last_good(lay, why="requested"):
        older = [n for n in st.generation_numbers(lay) if n < now]
        if not older:
            return Outcome("error", "there is no earlier generation to go back to")
        switch_generation(lay, lay.current, older[-1])
        switch_generation(lay, lay.last_good, older[-1])
        st.log(lay, "rolled-back", to=older[-1], why="requested")
    hold(lay, f"release:{left}", "rolled back at your request")
    try:  # the link of an item the release left had dropped; should it fail, the next run places it
        place_links(lay, load_release(lay.current), base=lay.current, skip=optional_components(st.load_state(lay)))
    except (VerificationError, PlacementError, *UNREADABLE) as exc:
        st.log(lay, "sync-failed", why=type(exc).__name__)
    return Outcome("rolled-back", f"current is generation {st.link_generation(lay.current)}",
                   st.link_generation(lay.current))


def find_held(state: dict, item: str) -> dict | None:
    """The held entry named by ``item``: its id, the part after the colon, a release's version or commit prefix."""
    def names(h):
        _, _, rest = h["item"].partition(":")
        version, _, commit = rest.partition(" (")
        return {h["item"], rest, version, commit.rstrip(")")}
    return next((h for h in state["held"] if item in names(h) or (len(item) >= 7 and any(
        n.startswith(item) for n in names(h)))), None)


def _trash_text(lay: st.Layout, name: str, text: str) -> None:
    """Keep what the person had (a region's text, entries) in the trash folder before ours replaces it."""
    lay.trash_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%S")
    dest = lay.trash_dir / f"{stamp}-replaced-{name.replace(':', '-')}.txt"
    n = 0
    while dest.exists():
        n += 1
        dest = lay.trash_dir / f"{stamp}-replaced-{n}-{name.replace(':', '-')}.txt"
    dest.write_text(text, encoding="utf-8")


def _promote_pending(lay: st.Layout, held: dict, *, block_mode: str) -> None:
    """Take the person's yes for a held skill, hook, block or settings item: their version goes to the
    trash, the shipped one (staged under ``pending/``) is put in place."""
    gen = lay.generation(held["generation"])
    release = load_release(gen)
    comp = next(c for c in release["components"] if c["id"] == held["item"])
    placement = comp["placement"]
    if comp["kind"] in ("skill", "hook"):
        _fill_generations(lay, placement)  # before theirs is moved: this can fail (a full disk)
        live = lay.home / placement["live"]
        if (live.exists() or live.is_symlink()) and not is_ours(lay, live):
            move_to_trash(lay, live, reason="replaced")
    elif comp["kind"] == "instruction":
        path = lay.home / placement["file"]
        found = regions.find_region(path.read_text(encoding="utf-8"), placement["region"]) if path.exists() else None
        if found:
            _trash_text(lay, comp["id"], found.text + "\n")
    elif comp["kind"] == "settings":
        path = lay.home / placement["file"]
        entries = hook_entries(gen, lay.home)
        known = {e["hook"]["command"] for e in entries}
        mentions = {n for c in component(release, "hook") for n in [c["placement"]["live"].rsplit("/", 1)[-1]]}
        try:
            settings = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        except ValueError:
            raise RuntimeError("settings.json is not valid JSON; fix it first") from None
        odd = {c for n in mentions for c in regions.foreign_entries(settings, n, known)}
        gone = regions.remove_commands(path, known | odd)
        if gone:
            _trash_text(lay, comp["id"], json.dumps(gone, indent=2, ensure_ascii=False) + "\n")
    others = frozenset(c["id"] for c in release["components"] if c["id"] != comp["id"])
    place_links(lay, release, base=lay.current, skip=others)
    written = place_regions(lay, release, base=lay.current, recorded={}, block_mode=block_mode, skip=others,
                            force=frozenset({comp["id"]}))
    digest = written.get(comp["id"], (None, None))[1]
    if digest:
        def record(s):
            s["regions"][comp["id"]] = digest
            if comp["kind"] == "settings":
                s["entries"][comp["id"]] = hook_entries(lay.current, lay.home)
        st.edit_state(lay, record)


def accept(item: str, *, home: str | Path | None = None, block_mode: str | None = None) -> Outcome:
    """Accept a held item. A held release (name it by version or commit): what it widens is recorded as
    accepted, and the next update, which re-derives it from the files, may apply it. A held skill, hook,
    block or settings item: the shipped version replaces the person's, which goes to the trash folder."""
    lay = st.layout(home)
    state = st.load_state(lay)
    held = find_held(state, item)
    if held is None:
        return Outcome("error", f"nothing held matches {item!r}")
    if "generation" in held:
        if state["uninstalled"]:
            return Outcome("error", "uninstalled: run `adopt` to install again")
        try:
            _restage_held(lay, load_release(lay.current))  # after a rollback, what is live is another version
            held = next((h for h in st.load_state(lay)["held"] if h["item"] == held["item"]), None)
            if held is None:
                return Outcome("error", f"the live release does not ship {item!r}; there is nothing to accept")
            _promote_pending(lay, held, block_mode=block_mode or state["block_mode"])
        except (RuntimeError, VerificationError, OSError) as exc:
            return Outcome("error", str(exc))

    def change(s):
        s["held"] = [h for h in s["held"] if h["item"] != held["item"]]
        s["declined"] = [d for d in s["declined"] if d != held["item"]]
        s["accepted_widenings"] = sorted(set(s["accepted_widenings"]) | set(held.get("widened", [])))
    st.edit_state(lay, change)
    if "generation" in held:
        settle(lay, block_mode=block_mode)
    st.log(lay, "accepted", item=held["item"])
    return Outcome("applied", f"accepted {held['item']}")


def decline(item: str, *, home: str | Path | None = None) -> Outcome:
    """Refuse a held item: it is not offered again, and the person's own version stays."""
    lay = st.layout(home)
    held = find_held(st.load_state(lay), item)
    name = held["item"] if held else item

    def change(s):
        s["held"] = [h for h in s["held"] if h["item"] != name]
        if name not in s["declined"]:
            s["declined"].append(name)
    st.edit_state(lay, change)
    st.log(lay, "declined", item=name)
    return Outcome("applied", f"declined {name}")


def set_paused(paused: bool, *, home: str | Path | None = None) -> Outcome:
    """Stop (or resume) automatic updates; the bootstrap honours the flag."""
    lay = st.layout(home)
    st.edit_state(lay, lambda s: s.update(paused=paused))
    st.log(lay, "paused" if paused else "resumed")
    return Outcome("applied", "updates paused" if paused else "updates resumed")
