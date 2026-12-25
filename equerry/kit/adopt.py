"""Adopt an existing copy-install (or install fresh), and uninstall.

``run_adopt`` recognises what an earlier installer copied (the skill folder, the hook file, the
settings entries, the CLAUDE.md block with or without its end marker) by comparing it with the
hashes of every version ever shipped (``previous_hashes``). A match becomes tool-owned: the copy is
*copied* into generation 0 and only then does the live path become a link through ``current``, so
a crash never leaves a skill missing, and a re-run resumes from generation 0. A mismatch is the
person's own edit: it is left exactly as it is, the shipped version is staged under
``generations/0/pending/`` and the item is held, as is a symlink of the person's own at a live path.
A component that is not installed at all is simply installed. Adopt ends by installing the
bootstrap and its one SessionStart entry.

``run_uninstall`` is the way back: plain copies of generation 0 (else of ``last-good``) replace the
links, the block is removed only if it still matches what was written, and the bootstrap entry is
removed. The data folder stays, and the state says ``uninstalled``. An adopt after that is a new
install: once its release is verified, the generations of the one before go to the trash folder and
the state starts afresh (:func:`_retire`). What the kit itself had written, there or in an adopt that
was interrupted, is known by its hashes (:func:`_left_by`) and is not taken for the person's edit.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from collections.abc import Iterable
from pathlib import Path

from . import regions, state as st
from .hashing import sha256_bytes, text_hash, tree_hash
from .place import (BOOTSTRAP_ID, bootstrap_entry, drop_unshipped, hook_entries, import_path, is_ours, is_placed, live_path,
                    move_to_trash, place_release, switch_generation)
from .release import (BOOTSTRAP_REL, RELEASE_FILE, UNREADABLE, _kit_root, build_release, component, load_release,
                      target_prefix)
from .update import (DEFAULT_REF, DEFAULT_URL, Outcome, copy_component, copy_pending, fetch_source, install_bootstrap,
                     release_label, settle, write_release_file)
from .verify import VerificationError, check_release

PENDING = "pending"
STAGING = ".staging-0"


def _read_claude_md(lay: st.Layout) -> str | None:
    """The text of CLAUDE.md, ``""`` if absent, ``None`` if it is not UTF-8."""
    try:
        return lay.claude_md.read_text(encoding="utf-8") if lay.claude_md.exists() else ""
    except UnicodeDecodeError:
        return None


def _is_entries(value) -> bool:
    """Whether ``value`` is a list of settings entries (:func:`regions.entries_in`)."""
    return isinstance(value, list) and all(
        isinstance(e, dict) and isinstance(e.get("hook"), dict) and isinstance(e["hook"].get("command"), str)
        and isinstance(e.get("event"), str) and isinstance(e.get("matcher", ""), str) for e in value)


def _left(state: dict) -> dict:
    """``state["left"]`` (see :func:`_left_by`), without anything in it that has another form."""
    found = state.get("left")

    def whole(key, fits):
        value = found.get(key) if isinstance(found, dict) else None
        return [v for v in value if fits(v)] if isinstance(value, list) else []
    return {"files": whole("files", lambda v: isinstance(v, str)), "blocks": whole("blocks", lambda v: isinstance(v, str)),
            "entries": whole("entries", _is_entries)}


def _written_hashes(release: dict, comp: dict) -> set[str]:
    """The hashes a skill or hook of a generation has as the kit wrote it: the release's, or that of the earlier
    version an adopt copied into generation 0."""
    copied = release.get("copied")
    earlier = copied.get(comp["id"]) if isinstance(copied, dict) else None
    return {comp["hash"], *comp["previous_hashes"], *([earlier] if isinstance(earlier, str) else ())}


def _left_by(lay: st.Layout, state: dict, numbers: list[int]) -> dict:
    """What the kit wrote into the home from the generations ``numbers``: the hashes of ``files`` (skills and
    hooks), of ``blocks``, and the settings ``entries``; added to what ``state["left"]`` says already. The hashes
    are the manifests': a file changed inside its generation is the person's edit. Of a finished install only the
    entries written last count, so that one the person removed since is not taken for an older release's."""
    before = _left(state)
    files, blocks = set(before["files"]), set(before["blocks"])
    written = state["entries"].values() if isinstance(state["entries"], dict) else ()
    entries = [*before["entries"], *filter(_is_entries, written)]
    for gen in map(lay.generation, numbers):
        try:
            release = load_release(gen)
            for comp in release["components"]:
                target = gen / comp["placement"]["target"] if comp["placement"] else None
                if comp["kind"] in ("skill", "hook"):
                    files |= _written_hashes(release, comp)
                elif comp["kind"] == "instruction" and target.exists():
                    template, rid = target.read_text(encoding="utf-8"), comp["placement"]["region"]
                    blocks |= {text_hash(regions.render_block(template, rid, mode=mode, import_path=import_path(lay, comp)))
                               for mode in regions.BLOCK_MODES}
                elif comp["kind"] == "settings" and not state["accepted"]:
                    entries.append(hook_entries(gen, lay.home))
        except (VerificationError, *UNREADABLE):
            continue  # a damaged generation: what it wrote stays unknown, so it is held
    return {"files": sorted(files), "blocks": sorted(blocks), "entries": [e for i, e in enumerate(entries) if e not in entries[:i]]}


def _found_entries(lay: st.Layout, left: dict) -> list[dict] | None:
    """The entries of ``left`` that ``settings.json`` holds just as the kit wrote them, else ``None``."""
    try:
        settings = json.loads(lay.settings_file.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return None
    for written in left.get("entries", ()):
        commands = [e["hook"]["command"] for e in written]
        found = regions.entries_in(settings, commands)
        if regions.groups_with_more(settings, commands):
            continue  # a key of the person's own beside our hook would go
        if found and regions.entries_hash(found) == regions.entries_hash(written):
            return written
    return None


def _classify(lay: st.Layout, comp: dict, left: dict) -> tuple[str, str | None]:
    """``(action, hash of what is there)`` for one component: install, adopt, hold or skip."""
    known = {comp["hash"], *comp["previous_hashes"], *left.get("files", ())}
    kind = comp["kind"]
    if kind in ("skill", "hook"):
        live = live_path(lay.home, comp)
        if is_ours(lay, live):
            return "skip", None
        if live.is_symlink():  # a symlink of the person's own: theirs, like an edit
            return "hold", None
        if not live.exists():
            return "install", None
        digest = tree_hash(live)
        return ("adopt" if digest in known else "hold"), digest
    if kind == "instruction":
        text = _read_claude_md(lay)
        if text is None:
            return "hold", None
        rid = comp["placement"]["region"]
        found = regions.find_region(text, rid)
        if found is None:
            return "install", None
        digest = text_hash(found.text)
        multiple = regions.count_regions(text, rid) > 1
        if digest in left.get("blocks", ()) and not multiple:
            return "install", digest
        return ("adopt" if digest in known and not multiple else "hold"), digest
    return "install", None  # settings and code are data of ours


def _settings_conflict(lay: st.Layout, release: dict, gen: Path, left: dict) -> str | None:
    """A reason to hold the settings entries: the file is not JSON, or an entry of another form calls our hook."""
    try:
        settings = json.loads(lay.settings_file.read_text(encoding="utf-8")) if lay.settings_file.exists() else {}
    except ValueError:
        return "settings.json is not valid JSON; it was not touched"
    expected = [*hook_entries(gen, lay.home), *(_found_entries(lay, left) or ())]
    names = {c["placement"]["live"].rsplit("/", 1)[-1] for c in component(release, "hook")}
    odd = [c for n in names for c in regions.foreign_entries(settings, n, [e["hook"]["command"] for e in expected])]
    return "an entry of a different form already calls the hook; it was left alone" if odd else None


def run_adopt(*, home: str | Path | None = None, source: str | Path | None = None, url: str | None = None,
              ref: str | None = None, block_mode: str | None = None, allowed_signers: str | Path | None = None) -> Outcome:
    """Take over an existing install (or install) from the release in ``source``; resumes an interrupted adopt.

    The repository, channel and way to write the block it was given (``url``, ``ref``, ``block_mode``; default:
    the saved ones, which an uninstall keeps) are saved, so later updates follow them."""
    lay = st.layout(home)
    if st.lost_state(lay):
        if not _is_uninstalled(lay):
            return _rebuild_state(lay, url=url, ref=ref, block_mode=block_mode, allowed_signers=allowed_signers)
        st.edit_state(lay, lambda s: s.update(paused=True, uninstalled=True), may_lack=True)
    saved = st.load_state(lay, may_lack=True)
    url, ref = url or saved["source_url"] or DEFAULT_URL, ref or saved["channel"] or DEFAULT_REF
    block_mode = block_mode or saved["block_mode"]
    return _adopt_release(home=home, source=source, url=url, ref=ref, block_mode=block_mode, allowed_signers=allowed_signers)


def _adopt_release(*, home, source, url: str, ref: str, block_mode: str, allowed_signers) -> Outcome:
    """The adoption itself (see :func:`run_adopt`)."""
    lay = st.layout(home)
    state = st.load_state(lay, may_lack=True)
    if st.link_generation(lay.current) is not None and state["accepted"] is not None and not state["uninstalled"]:
        hint = " (uninstalled by an earlier version? run `uninstall` once more, then `adopt`)" if state["paused"] else ""
        return Outcome("up-to-date", "already adopted" + hint)
    with tempfile.TemporaryDirectory(prefix="equerry-kit-source-") as tmp:
        try:
            src = Path(source) if source else fetch_source(url, ref, Path(tmp) / "src")
            built_locally = not (src / RELEASE_FILE).is_file()
            release = build_release(src) if built_locally else load_release(src)
            caps = check_release(src, release, built_locally=built_locally)
        except (RuntimeError, VerificationError, *UNREADABLE) as exc:
            return Outcome("error", str(exc))
        if state["uninstalled"]:
            _retire(lay)
        return _adopt(lay, src, release, caps, follows={"source_url": url, "channel": ref}, block_mode=block_mode,
                      allowed_signers=allowed_signers)


def _is_uninstalled(lay: st.Layout) -> bool:
    """Whether an install whose state is lost was uninstalled: no link the kit made, no bootstrap entry and no
    block that imports the live generation's file is left."""
    for kind in ("skill", "hook"):
        folder = lay.claude_dir / f"{kind}s"
        if folder.is_dir() and any(is_placed(lay, live, kind) for live in folder.iterdir()):
            return False
    imports = import_path(lay, {"placement": {"target": ""}}) in (_read_claude_md(lay) or "")
    return not imports and not _found_entries(lay, {"entries": [[bootstrap_entry(lay)]]})


def _live_block(lay: st.Layout, comp: dict, blocks: Iterable[str]) -> tuple[str | None, str | None]:
    """``(hash, mode)`` of the block ``comp`` in CLAUDE.md; no hash where it is not one of the ``blocks`` the kit wrote."""
    found = regions.find_region(_read_claude_md(lay) or "", comp["placement"]["region"])
    if not found:
        return None, None
    digest = text_hash(found.text)
    return digest if digest in blocks else None, "import" if import_path(lay, comp) in found.text else "inline"


def _rebuild_state(lay: st.Layout, *, url: str | None, ref: str | None, block_mode: str | None,
                   allowed_signers: str | Path | None) -> Outcome:
    """Write the state of an install that lost it, from what is there and what ``adopt`` was given: the live
    generation stays live, what the kit wrote into the home is known by its hashes, anything else is held, and
    updates are paused, as they may have been. A release later than the live one was rolled back: it is held."""
    try:
        live = st.link_generation(lay.current)
        release = load_release(lay.current)
        accepted = {**release["capabilities"], "bootstrap_sha256": sha256_bytes(lay.bootstrap.read_bytes())}
    except (VerificationError, *UNREADABLE) as exc:
        return Outcome("error", f"state.json is missing and the live generation cannot be read ({type(exc).__name__}); nothing "
                                f"was changed. To install again, move ~/{st.home_relative(lay, lay.source_dir)} away and run "
                                "`equerry kit adopt`")
    numbers, mode = st.generation_numbers(lay), None
    # entries of an older release may be what the person left of the live one's; a later one's are there after a rollback
    left = {**_left_by(lay, st.default_state(), numbers),
            "entries": _left_by(lay, st.default_state(), [n for n in numbers if n >= live])["entries"]}
    regions_state, entries, held = {}, {}, []
    if allowed_signers:
        shutil.copy2(allowed_signers, lay.signers_file)
    status, digest = regions.write_settings(lay.settings_file, [bootstrap_entry(lay)], recorded=None)
    if status == "held":
        held.append({"item": BOOTSTRAP_ID, "reason": "settings.json is not JSON, or its entry for the bootstrap was edited"})
    else:
        regions_state[BOOTSTRAP_ID] = digest
    for number in (n for n in numbers if n > live):
        try:
            label = release_label(load_release(lay.generation(number)))
        except (VerificationError, *UNREADABLE):
            continue
        held.append({"item": f"release:{label}", "reason": "it had been rolled back when the state was lost"})
    for comp in component(release, "instruction"):
        digest, mode = _live_block(lay, comp, left["blocks"])
        if digest:
            regions_state[comp["id"]] = digest
    if written := _found_entries(lay, left):
        for comp in component(release, "settings"):
            regions_state[comp["id"]], entries[comp["id"]] = regions.entries_hash(written), written
    good = st.link_generation(lay.last_good)

    def change(state):
        state.update(paused=True, accepted=accepted, regions=regions_state, entries=entries, held=held,
                     block_mode=block_mode or mode or state["block_mode"], source_url=url, channel=ref or state["channel"],
                     kit_code_verified=[live if good is None else good],
                     release={"version": release["version"], "commit": release["commit"]})
    st.edit_state(lay, change, may_lack=True)
    st.log(lay, "state-rebuilt", generation=live, release=release["version"])
    for comp in component(release, "skill") + component(release, "hook"):  # copies an uninstall cut short had put back
        copy = live_path(lay.home, comp)
        if copy.exists() and not copy.is_symlink() and tree_hash(copy) in left["files"]:
            move_to_trash(lay, copy, reason="adopted")
    settle(lay)
    followed = f"{url or DEFAULT_URL}, {ref or DEFAULT_REF}"
    return Outcome("applied", f"wrote the state again from generation {live}, which stays live. Updates follow {followed} and "
                              "are paused until `equerry kit resume`; what was declined has to be declined again"
                              + (f". Held: {', '.join(h['item'] for h in held)}" if held else ""), live)


def _retire(lay: st.Layout) -> None:
    """Put an uninstalled install aside, so that adopt starts afresh: its generations go to the trash folder,
    and of its state only the repository, the channel, the block's mode and what the kit wrote into the home
    (``left``) stay. A crash in between is taken up by the next adopt."""
    _remember(lay, st.generation_numbers(lay))
    if lay.source_dir.exists():
        move_to_trash(lay, lay.source_dir, reason="uninstalled")

    def change(state):
        kept = {key: state[key] for key in ("source_url", "channel", "block_mode", "left")}
        state.clear()
        state.update(st.default_state(), **kept)
    st.edit_state(lay, change)


def _remember(lay: st.Layout, numbers: list[int]) -> dict:
    """Save what the kit wrote from the generations ``numbers`` as ``state["left"]``, until an adopt is finished."""
    return st.edit_state(lay, lambda s: s.update(left=_left_by(lay, s, numbers)), may_lack=True)["left"]


def _is_of(gen: Path, release: dict) -> bool:
    """Whether generation ``gen`` was built for ``release``."""
    def parts(r):
        return r["version"], r["commit"], sorted((c["id"], c["hash"]) for c in r["components"])
    try:
        return parts(load_release(gen)) == parts(release)
    except (VerificationError, *UNREADABLE):
        return False


def _build_gen0(lay: st.Layout, src: Path, release: dict, left: dict | None = None) -> None:
    """Assemble generation 0 by *copying* (nothing of the person's is moved or changed yet); one that is
    there already, of another release, goes to the trash once the new one is whole."""
    left = left or {}
    gen = lay.generations_dir / STAGING
    lay.generations_dir.mkdir(parents=True, exist_ok=True)
    if gen.exists():
        move_to_trash(lay, gen, reason="stale-staging")
    copied = {}
    for comp in release["components"]:
        action, digest = _classify(lay, comp, left)
        if comp["kind"] == "settings" and _settings_conflict(lay, release, src, left):
            action = "hold"
        dest = gen / comp["placement"]["target"] if comp["placement"] else None
        if action == "hold":
            if comp["kind"] in ("settings", "instruction"):  # an edited block may import the generation's own file
                copy_component(src, comp, gen)
            if comp["kind"] != "settings":
                copy_component(src, comp, gen / PENDING)
        elif action == "adopt" and comp["kind"] in ("skill", "hook"):
            live = live_path(lay.home, comp)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(live, dest, ignore_dangling_symlinks=True) if live.is_dir() else shutil.copy2(live, dest)
            copied[comp["id"]] = digest
        elif action == "adopt":  # a block: keep the old text as the generation's file
            found = regions.find_region(_read_claude_md(lay), comp["placement"]["region"])
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(found.text + "\n", encoding="utf-8")
        else:
            copy_component(src, comp, gen)
    write_release_file(gen, {**release, "adopted": True, "copied": copied})
    if lay.generation(0).exists():
        move_to_trash(lay, lay.generation(0), reason="unfinished")
    gen.rename(lay.generation(0))


def _written_since(lay: st.Layout, comp: dict, ours: Path) -> bool:
    """Whether a skill's or hook's live path holds something other than generation 0's copy ``ours``: the person
    wrote it after an adopt that was interrupted had built that generation."""
    live = live_path(lay.home, comp)
    if is_ours(lay, live) or not (live.exists() or live.is_symlink()):
        return False
    return live.is_symlink() or tree_hash(live) != tree_hash(ours)


def _put_back(lay: st.Layout, live: Path, origin: Path | None) -> bool:
    """Put a plain copy of ``origin`` where the kit's link ``live`` is; one that was stopped midway is taken up."""
    tmp = live.with_name(f".{live.name}.restoring")
    if tmp.exists() and not (live.exists() or live.is_symlink()):  # stopped after its copy, the link gone
        tmp.rename(live)
        return True
    if origin is None or not is_ours(lay, live):
        return False
    if tmp.exists():  # or while it was copying
        move_to_trash(lay, tmp, reason="unfinished")
    shutil.copytree(origin, tmp, ignore_dangling_symlinks=True) if origin.is_dir() else shutil.copy2(origin, tmp)
    live.unlink()
    tmp.rename(live)
    return True


def _keep_edits(lay: st.Layout, gen: Path) -> None:
    """Before ``gen``, of an adopt that was interrupted, goes: what the person wrote into it through a live link
    becomes a file of their own there, so it is held like any other edit. Where its manifest cannot be read, all
    of it may be theirs."""
    try:
        release = load_release(gen)
    except (VerificationError, *UNREADABLE):
        for folder in ("skills", "hooks"):
            for origin in sorted((gen / folder).iterdir()) if (gen / folder).is_dir() else ():
                _put_back(lay, lay.claude_dir / folder / origin.name, origin if origin.exists() else None)
        return
    for comp in component(release, "skill") + component(release, "hook"):
        origin = gen / comp["placement"]["target"]
        edited = origin.exists() and tree_hash(origin) not in _written_hashes(release, comp)
        _put_back(lay, live_path(lay.home, comp), origin if edited else None)


def _adopt(lay: st.Layout, src: Path, release: dict, caps: dict, *, follows: dict, block_mode: str,
           allowed_signers) -> Outcome:
    gen0 = lay.generation(0)
    left = _left(st.load_state(lay, may_lack=True))
    if gen0.is_dir() and not _is_of(gen0, release):  # an adopt of another release was interrupted
        left = _remember(lay, [0])
        _keep_edits(lay, gen0)
        _build_gen0(lay, src, release, left)
    elif not gen0.is_dir():
        _build_gen0(lay, src, release, left)
    found_entries = _found_entries(lay, left)
    held: dict[str, str] = {}
    recorded: dict[str, str] = {}
    old: dict[str, list[dict]] = {}
    adopted: list[str] = []
    for comp in release["components"]:
        prefix = target_prefix(comp)
        if comp["kind"] == "settings":
            reason = _settings_conflict(lay, release, gen0, left)
            if reason:
                held[comp["id"]] = reason
            elif found_entries:
                recorded[comp["id"]], old[comp["id"]] = regions.entries_hash(found_entries), found_entries
        elif (gen0 / PENDING / prefix).exists():
            held[comp["id"]] = "edited by the person; the shipped version is staged"
        elif (comp["kind"] == "instruction" and (gen0 / prefix).exists()
              and regions.find_region(_read_claude_md(lay) or "", comp["placement"]["region"])):
            digest = _classify(lay, comp, left)[1]
            ours = digest in left.get("blocks", ())
            recorded[comp["id"]] = digest if ours else text_hash((gen0 / prefix).read_text(encoding="utf-8"))
        if comp["kind"] in ("skill", "hook") and comp["id"] not in held and (gen0 / prefix).exists():
            if _written_since(lay, comp, gen0 / prefix):
                copy_pending(lay, comp, 0)
                held[comp["id"]] = "edited by the person; the shipped version is staged"
            else:
                adopted.append(comp["id"])
    for link in (lay.current, lay.last_good):
        switch_generation(lay, link, 0)
    statuses = place_release(lay, release, base=lay.current, recorded=recorded, block_mode=block_mode, old=old,
                             skip=frozenset(held), replace_real=frozenset(adopted))
    return _finish(lay, src, release, caps, statuses, held, allowed_signers, block_mode, follows)


def _finish(lay, src, release, caps, statuses, held, allowed_signers, block_mode, follows) -> Outcome:
    regions_state = {i: d for i, (s, d) in statuses.items()
                     if s in ("written", "unchanged") and d and i.split(":")[0] in ("instruction", "settings")}
    for item, (status, _) in statuses.items():
        if status == "held":
            held.setdefault(item, "occupied by the person's own version")
    if allowed_signers:
        shutil.copy2(allowed_signers, lay.signers_file)
    st.edit_state(lay, lambda s: None, may_lack=True)  # from here on an install without its state has lost it
    install_bootstrap(lay, _kit_root(src) / BOOTSTRAP_REL)
    boot_status, boot_hash = regions.write_settings(lay.settings_file, [bootstrap_entry(lay)], recorded=None)
    if boot_status == "held":
        held[BOOTSTRAP_ID] = "settings.json could not be edited; the bootstrap entry was not added"
    else:
        regions_state[BOOTSTRAP_ID] = boot_hash
    by_id = {c["id"]: c for c in release["components"]}
    entries = {c["id"]: hook_entries(lay.generation(0), lay.home) for c in component(release, "settings")
               if c["id"] in regions_state}

    drop_unshipped(lay, release)

    def change(state):
        state.pop("left", None)
        state.update(follows, accepted=caps)  # together: from here on the adopt is finished
        state["regions"].update(regions_state)
        state["entries"].update(entries)
        state["block_mode"] = block_mode
        state["kit_code_verified"] = [0]
        state["release"] = {"version": release["version"], "commit": release["commit"], "adopted": True}
        for item, reason in held.items():
            state["held"] = [h for h in state["held"] if h["item"] != item]
            entry = {"item": item, "reason": reason}
            if item in by_id:
                entry["generation"] = 0
                pending = lay.generation(0) / PENDING / target_prefix(by_id[item])
                if pending.exists():
                    entry["pending"] = st.home_relative(lay, pending)
            state["held"].append(entry)
    st.edit_state(lay, change, may_lack=True)
    adopted = sorted(i for i, (s, _) in statuses.items() if s == "placed")
    st.log(lay, "adopted", release=release["version"], placed=adopted, held=sorted(held))
    return Outcome("applied", f"adopted {len(adopted)} item(s); held: {', '.join(sorted(held)) or 'none'}", 0)


def run_uninstall(*, home: str | Path | None = None) -> Outcome:
    """Put plain copies back at the live paths and remove the kit's regions and entry; the data folder stays."""
    lay = st.layout(home)
    now = st.link_generation(lay.current)
    if now is None:
        return Outcome("not-installed", "nothing is adopted")
    state = st.load_state(lay)
    if not lay.current.exists():
        return Outcome("error", "an adopt was cut short; run `adopt` first, then `uninstall`" if state["accepted"] is None
                       else f"the live generation, ~/{st.home_relative(lay, lay.generation(now))}, is missing; put it back first")
    release = load_release(lay.current)
    sources = [lay.generation(n) for n in (0, st.link_generation(lay.last_good), now)
               if n is not None and lay.generation(n).is_dir()]
    restored, kept = [], []
    for comp in component(release, "skill") + component(release, "hook"):
        live = live_path(lay.home, comp)
        origin = next((g / comp["placement"]["target"] for g in sources
                       if (g / comp["placement"]["target"]).exists()), None)
        if _put_back(lay, live, origin):
            restored.append(comp["id"])
    drop_unshipped(lay, release, keep_for_rollback=False)
    for comp in component(release, "instruction"):
        status = regions.remove_region(lay.home / comp["placement"]["file"], comp["placement"]["region"],
                                       recorded=state["regions"].get(comp["id"]))
        (restored if status == "removed" else kept).append(comp["id"])
    status, _ = regions.write_settings(lay.settings_file, [], old=[bootstrap_entry(lay)],
                                       recorded=state["regions"].get(BOOTSTRAP_ID))
    st.edit_state(lay, lambda s: s.update(paused=True, uninstalled=True))
    st.log(lay, "uninstalled", restored=restored, kept=kept, bootstrap=status)
    return Outcome("applied", f"restored {len(restored)} item(s); kept {len(kept)} edited; the data folder stays")
