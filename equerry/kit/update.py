"""The updater: verify, widening check, stage, preflight, switch, health, roll back.

``run_update`` takes a source directory (a checkout or an unpacked tag holding the release),
and walks the steps of the design in order, stopping at the first that fails::

    session health of what is live now (roll back to last-good if it fails)
    -> verify files and signature -> widening check (hold the whole release before staging)
    -> unsigned and not confirmed: announce only
    -> stage generations/N -> preflight in a throwaway home -> switch ``current`` (one rename,
       under the lock) -> health on the live paths -> ``last-good`` moves, or ``current`` goes back

Nothing here writes a shared file between the switch and a failed health check, so a rollback
never touches the person's edits. Shared regions are brought in line only after health passes.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import state as st
from ._atomic import file_lock
from .checks import run_checks
from .hashing import sha256_bytes
from .place import (move_to_trash, place_release,
                    prune_generations, switch_generation)
from .release import (BOOTSTRAP_REL, KIT_CODE_DIR, LIST_CAPABILITIES, RELEASE_FILE, build_release, load_release, source_files, target_prefix)
from .verify import SIGNED, VerificationError, verify_files, verify_signature

DEFAULT_URL = "https://github.com/addaix/equerry"
DEFAULT_REF = "stable"
CLONE_TIMEOUT_S = 120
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


def widened_capabilities(accepted: dict | None, new: dict) -> list[str]:
    """What ``new`` may do beyond ``accepted`` (empty: nothing wider). The bootstrap counts."""
    accepted = accepted or {}
    wider = [f"{key}: {item}" for key in LIST_CAPABILITIES
             for item in sorted(set(new.get(key, [])) - set(accepted.get(key, [])))]
    if accepted.get("bootstrap_sha256") != new.get("bootstrap_sha256"):
        wider.append("bootstrap: changed")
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
    """Clone ``url`` at ``ref`` into ``dest``, with its history and tags.

    Not shallow on purpose: a release built from the clone hashes every earlier shipped
    version of each component, which is how ``adopt`` tells an old copy from a person's edit."""
    run = subprocess.run(["git", "clone", "--quiet", "--branch", ref, url, str(dest)],
                         capture_output=True, text=True, timeout=CLONE_TIMEOUT_S)
    if run.returncode != 0:
        raise RuntimeError("could not fetch the release source")
    return dest


def copy_component(source: Path, comp: dict, root: Path) -> None:
    """Copy the files of ``comp`` from ``source`` into ``root`` (a generation, or its ``pending/`` folder)."""
    for entry, src in source_files(source, comp):
        dest = root / entry["path"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)


def write_release_file(gen: Path, release: dict) -> None:
    """Write ``release.json`` into a generation folder."""
    (gen / RELEASE_FILE).write_text(json.dumps(release, indent=2, sort_keys=True) + "\n")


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
    with tempfile.TemporaryDirectory(prefix="equerry-kit-preflight-") as tmp:
        fixture = st.Layout(Path(tmp).resolve() / "home", lay.source)  # resolved: links are relative
        fixture.claude_dir.mkdir(parents=True)
        gen = gen.resolve()
        statuses = place_release(fixture, release, base=gen, block_mode=block_mode)
        problems = [f"{item}: {status}" for item, (status, _) in statuses.items() if status not in ("placed", "written", "unchanged")]
        return problems + run_checks(home=fixture.home, base=gen, release=release)


def rollback_to_last_good(lay: st.Layout, *, why: str) -> bool:
    """Rename ``current`` back to ``last-good``; ``False`` if there is nothing to go back to."""
    good, now = st.link_generation(lay.last_good), st.link_generation(lay.current)
    if good is None or good == now:
        return False
    switch_generation(lay, lay.current, good)
    st.log(lay, "rolled-back", to=good, why=why)
    st.notify(lay, f"equerry kit: went back to the previous version ({why}).")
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


def sync_regions(lay: st.Layout, release: dict, *, block_mode: str, source: Path | None = None) -> None:
    """After a healthy switch, bring the shared regions and the bootstrap in line with the release,
    under the conffile rule; edited ones are held with the shipped text staged under ``pending/``."""
    state = st.load_state(lay)
    statuses = place_release(lay, release, base=lay.current, recorded=state["regions"], block_mode=block_mode,
                             skip=optional_components(state))
    number = st.link_generation(lay.current)
    for item, (status, digest) in statuses.items():
        if status == "held":
            comp = next(c for c in release["components"] if c["id"] == item)
            pending = lay.generation(number) / "pending" / target_prefix(comp)
            pending.parent.mkdir(parents=True, exist_ok=True)
            src = lay.current / target_prefix(comp)
            shutil.copy2(src, pending) if src.is_file() else shutil.copytree(src, pending, dirs_exist_ok=True)
            hold(lay, item, "edited by the person; the shipped version is staged", generation=number,
                 pending=st.home_relative(lay, pending))
            st.log(lay, "held", item=item, why="edited")
        elif status == "declined":
            st.log(lay, "kept-declined", item=item)
        elif digest:
            st.edit_state(lay, lambda s, i=item, d=digest: s["regions"].__setitem__(i, d))
    refresh_bootstrap(lay, state)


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


# --- the update ---------------------------------------------------------------------------------

def run_update(*, home: str | Path | None = None, source: str | Path | None = None, url: str = DEFAULT_URL,
               ref: str = DEFAULT_REF, yes: bool = False, block_mode: str = "import",
               health: HealthCheck = run_checks, signers: Path | None = None) -> Outcome:
    """Apply the release found in ``source`` (default: a clone of ``url`` at ``ref``).

    ``yes`` is the person's own command: it applies a release that is only verified-unsigned.
    It never overrides a failed signature or a widening that has not been accepted."""
    lay = st.layout(home)
    if st.link_generation(lay.current) is None:
        return Outcome("not-installed", "nothing is adopted yet; run `equerry kit adopt`")
    session_health(lay, health=health)
    state = st.load_state(lay)
    if state["paused"] and not yes:
        return Outcome("paused", "updates are paused (`equerry kit resume`)")
    with tempfile.TemporaryDirectory(prefix="equerry-kit-source-") as tmp:
        try:
            src = Path(source) if source else fetch_source(url, ref, Path(tmp) / "src")
        except (RuntimeError, subprocess.SubprocessError) as exc:
            st.log(lay, "error", why=str(exc))
            return Outcome("error", str(exc))
        return _apply(lay, src, state, yes=yes, block_mode=block_mode, health=health,
                      signers=signers or lay.signers_file)


def _apply(lay: st.Layout, src: Path, state: dict, *, yes: bool, block_mode: str, health: HealthCheck,
           signers: Path) -> Outcome:
    release = load_release(src) if (src / RELEASE_FILE).is_file() else build_release(src)
    label = release["version"] + (f" ({release['commit'][:8]})" if release["commit"] else "")
    try:
        verify_files(src, release)
        signature = verify_signature(src, signers)
    except VerificationError as exc:
        st.log(lay, "refused", release=label, why=str(exc))
        st.notify(lay, f"equerry kit: refused release {label}: {exc}.")
        return Outcome("refused", str(exc))
    if generation_matches(lay.current, release):
        return Outcome("up-to-date", f"release {label} is already live")
    if f"release:{label}" in state["declined"] or any(h["item"] == f"release:{label}" for h in state["held"]):
        return Outcome("held", f"release {label} is held on this machine (`equerry kit status`)")
    wider = widened_capabilities(state["accepted"], release["capabilities"])
    if wider:
        hold(lay, f"release:{label}", "widens what it may do: " + "; ".join(wider), capabilities=release["capabilities"])
        st.log(lay, "held", release=label, why="widens", widened=wider)
        st.notify(lay, f"equerry kit: release {label} wants more than you accepted ({'; '.join(wider)}). "
                       f"Run `equerry kit accept {release['version']}` to allow it, or `decline`.")
        return Outcome("held", "widens: " + "; ".join(wider))
    if signature != SIGNED and not yes:
        st.log(lay, "available", release=label)
        st.notify(lay, f"equerry kit: an update is available ({label}); run `equerry kit update --yes` to apply it.")
        return Outcome("available", f"an update is available ({label}); run `update --yes` to apply it")
    return _stage_and_switch(lay, src, release, label, block_mode=block_mode, health=health)


def _stage_and_switch(lay: st.Layout, src: Path, release: dict, label: str, *, block_mode: str,
                      health: HealthCheck) -> Outcome:
    number = stage_release(lay, release, src)
    problems = preflight(lay, lay.generation(number), release, block_mode=block_mode)
    if problems:
        move_to_trash(lay, lay.generation(number), reason="refused")
        return _refuse(lay, label, "preflight failed: " + "; ".join(problems))
    previous = st.link_generation(lay.current)
    with file_lock(lay.lock_file):
        switch_generation(lay, lay.current, number)
        problems = health(home=lay.home, base=lay.current, release=release, settled=False,
                          optional=optional_components(st.load_state(lay)))
        if problems:
            switch_generation(lay, lay.current, st.link_generation(lay.last_good) or previous)
    if problems:
        reason = "health failed: " + "; ".join(problems)
        st.log(lay, "rolled-back", release=label, to=st.link_generation(lay.current), why=reason)
        st.notify(lay, f"equerry kit: release {label} failed its health check and was undone.")
        hold(lay, f"release:{label}", reason)
        return Outcome("rolled-back", reason, st.link_generation(lay.current))
    switch_generation(lay, lay.last_good, number)
    sync_regions(lay, release, block_mode=block_mode)
    moved = prune_generations(lay)
    st.edit_state(lay, lambda s: s.update(release={"version": release["version"], "commit": release["commit"]}))
    st.log(lay, "applied", release=label, generation=number, pruned=moved)
    st.notify(lay, f"equerry kit: updated to {label}.")
    return Outcome("applied", f"updated to {label}", number)


def _refuse(lay: st.Layout, label: str, reason: str) -> Outcome:
    st.log(lay, "refused", release=label, why=reason)
    hold(lay, f"release:{label}", reason)
    st.notify(lay, f"equerry kit: release {label} did not pass its checks and was not installed.")
    return Outcome("refused", reason)


# --- rollback, accept, decline, pause -------------------------------------------------------------

def rollback(*, home: str | Path | None = None) -> Outcome:
    """Rename ``current`` back to ``last-good`` (or, if they are the same, to the generation before it)."""
    lay = st.layout(home)
    now = st.link_generation(lay.current)
    if now is None:
        return Outcome("not-installed", "nothing is adopted yet")
    if not rollback_to_last_good(lay, why="requested"):
        older = [n for n in st.generation_numbers(lay) if n < now]
        if not older:
            return Outcome("error", "there is no earlier generation to go back to")
        switch_generation(lay, lay.current, older[-1])
        switch_generation(lay, lay.last_good, older[-1])
        st.log(lay, "rolled-back", to=older[-1], why="requested")
    return Outcome("rolled-back", f"current is generation {st.link_generation(lay.current)}",
                   st.link_generation(lay.current))


def find_held(state: dict, item: str) -> dict | None:
    """The held entry named by ``item``: its id, the part after the colon, a release's version or commit prefix."""
    def names(h):
        kind, _, rest = h["item"].partition(":")
        version, _, commit = rest.partition(" (")
        return {h["item"], rest, version, commit.rstrip(")")}
    return next((h for h in state["held"] if item in names(h) or (item and any(n.startswith(item) for n in names(h)
                                                                                 if len(item) >= 7))), None)


def _promote_pending(lay: st.Layout, held: dict) -> None:
    """Take the person's yes for a held skill, hook, block or settings item: their version goes to the
    trash, the shipped one (staged under ``pending/``) is put in place."""
    gen = lay.generation(held["generation"])
    release = load_release(gen)
    comp = next(c for c in release["components"] if c["id"] == held["item"])
    if st.link_generation(lay.current) != held["generation"]:
        raise RuntimeError("the staged version belongs to an older generation; run `update` first")
    if comp["kind"] in ("skill", "hook"):
        live = lay.home / comp["placement"]["live"]
        if live.exists() and not live.is_symlink():
            move_to_trash(lay, live, reason="replaced")
    pending = gen / "pending" / comp["placement"]["target"]
    if pending.exists():
        shutil.move(str(pending), str(gen / comp["placement"]["target"]))
    others = frozenset(c["id"] for c in release["components"] if c["id"] != comp["id"])
    place_release(lay, release, base=lay.current, recorded={}, skip=others)


def accept(item: str, *, home: str | Path | None = None, block_mode: str = "import") -> Outcome:
    """Accept a held item. A held release (name it by version or commit): what it declares becomes
    accepted, and the next update may apply it. A held skill, hook, block or settings item: the shipped
    version replaces the person's, which goes to the trash folder."""
    lay = st.layout(home)
    held = find_held(st.load_state(lay), item)
    if held is None:
        return Outcome("error", f"nothing held matches {item!r}")
    try:
        if "generation" in held:
            _promote_pending(lay, held)
    except (RuntimeError, OSError) as exc:
        return Outcome("error", str(exc))

    def change(s):
        s["held"] = [h for h in s["held"] if h["item"] != held["item"]]
        s["declined"] = [d for d in s["declined"] if d != held["item"]]
        if "capabilities" in held:
            s["accepted"] = merge_capabilities(s["accepted"], held["capabilities"])
    st.edit_state(lay, change)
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
