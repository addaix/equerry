"""Adopt an existing copy-install (or install fresh), and uninstall.

``run_adopt`` recognises what an earlier installer copied (the skill folder, the hook file, the
settings entries, the CLAUDE.md block with or without its end marker) by comparing it with the
hashes of every version ever shipped (``previous_hashes``). A match becomes tool-owned: the copy
moves into generation 0 and the live path becomes a link through ``current``. A mismatch is the
person's own edit: it is left exactly as it is, the shipped version is staged under
``generations/0/pending/`` and the item is held. A component that is not installed at all is
simply installed. Adopt ends by installing the bootstrap and its one SessionStart entry.

``run_uninstall`` is the way back: plain copies of generation 0 (else of ``last-good``) replace the
links, the block is removed only if it still matches what was written, and the bootstrap entry is
removed. The data folder stays.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from . import regions, state as st
from .hashing import text_hash, tree_hash
from .place import (BOOTSTRAP_ID, bootstrap_entry, hook_entries, live_path, place_release, switch_generation)
from .release import (BOOTSTRAP_REL, RELEASE_FILE, _kit_root, build_release, component, load_release,
                      target_prefix)
from .update import (DEFAULT_REF, DEFAULT_URL, Outcome, copy_component, fetch_source, install_bootstrap,
                     write_release_file)
from .verify import VerificationError, verify_files

PENDING = "pending"


def _classify(lay: st.Layout, comp: dict) -> tuple[str, str | None]:
    """``(action, hash of what is there)`` for one component: install, adopt, hold or skip."""
    known = {comp["hash"], *comp["previous_hashes"]}
    kind = comp["kind"]
    if kind in ("skill", "hook"):
        live = live_path(lay.home, comp)
        if live.is_symlink():
            return "skip", None
        if not live.exists():
            return "install", None
        digest = tree_hash(live)
        return ("adopt" if digest in known else "hold"), digest
    if kind == "instruction":
        text = lay.claude_md.read_text() if lay.claude_md.exists() else ""
        rid = comp["placement"]["region"]
        found = regions.find_region(text, rid)
        if found is None:
            return "install", None
        digest = text_hash(found.text)
        multiple = regions.count_regions(text, rid) > 1
        return ("adopt" if digest in known and not multiple else "hold"), digest
    return "install", None  # settings and code are data of ours


def _settings_conflict(lay: st.Layout, release: dict, gen: Path) -> str | None:
    """A reason to hold the settings entries: the file is not JSON, or an entry of another form calls our hook."""
    try:
        settings = json.loads(lay.settings_file.read_text()) if lay.settings_file.exists() else {}
    except ValueError:
        return "settings.json is not valid JSON; it was not touched"
    expected = hook_entries(gen, lay.home)
    names = {c["placement"]["live"].rsplit("/", 1)[-1] for c in component(release, "hook")}
    odd = [c for n in names for c in regions.foreign_entries(settings, n, [e["hook"]["command"] for e in expected])]
    return "an entry of a different form already calls the hook; it was left alone" if odd else None


def run_adopt(*, home: str | Path | None = None, source: str | Path | None = None, url: str = DEFAULT_URL,
              ref: str = DEFAULT_REF, block_mode: str = "import", allowed_signers: str | Path | None = None) -> Outcome:
    """Take over an existing install (or install) from the release in ``source``."""
    lay = st.layout(home)
    if st.link_generation(lay.current) is not None:
        return Outcome("up-to-date", "already adopted")
    import tempfile
    with tempfile.TemporaryDirectory(prefix="equerry-kit-source-") as tmp:
        try:
            src = Path(source) if source else fetch_source(url, ref, Path(tmp) / "src")
            release = load_release(src) if (src / RELEASE_FILE).is_file() else build_release(src)
            verify_files(src, release)
        except (RuntimeError, VerificationError, OSError) as exc:
            return Outcome("error", str(exc))
        return _adopt(lay, src, release, block_mode=block_mode, allowed_signers=allowed_signers)


def _adopt(lay: st.Layout, src: Path, release: dict, *, block_mode: str, allowed_signers) -> Outcome:
    plan = {c["id"]: _classify(lay, c) for c in release["components"]}
    gen = lay.generations_dir / ".staging-0"
    lay.generations_dir.mkdir(parents=True, exist_ok=True)
    held: dict[str, str] = {}
    recorded: dict[str, str] = {}
    for comp in release["components"]:
        action, digest = plan[comp["id"]]
        if comp["kind"] == "settings":
            reason = _settings_conflict(lay, release, src)
            if reason:
                action = "hold"
                held[comp["id"]] = reason
        if action == "hold":
            held.setdefault(comp["id"], "edited by the person; the shipped version is staged")
            copy_component(src, comp, gen if comp["kind"] == "settings" else gen / PENDING)
            # settings is data of ours that the checks of the generation need; the rest is staged
        elif action == "adopt" and comp["kind"] in ("skill", "hook"):
            dest = gen / comp["placement"]["target"]
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(live_path(lay.home, comp)), str(dest))
        elif action == "adopt":  # a block: keep the old text as the generation's file
            text = regions.find_region(lay.claude_md.read_text(), comp["placement"]["region"]).text
            dest = gen / comp["placement"]["target"]
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(text + "\n")
            recorded[comp["id"]] = digest
        else:
            copy_component(src, comp, gen)
    write_release_file(gen, {**release, "adopted": True})
    gen.rename(lay.generation(0))
    for link in (lay.current, lay.last_good):
        switch_generation(lay, link, 0)
    skip = frozenset(held)
    statuses = place_release(lay, release, base=lay.current, recorded=recorded, block_mode=block_mode, skip=skip)
    return _finish(lay, src, release, statuses, held, plan, allowed_signers)


def _finish(lay, src, release, statuses, held, plan, allowed_signers) -> Outcome:
    regions_state = {i: d for i, (s, d) in statuses.items() if s in ("written", "unchanged") and d and i.split(":")[0] in ("instruction", "settings")}
    for item, (status, _) in statuses.items():
        if status == "held":
            held.setdefault(item, "occupied by the person's own version")
    install_bootstrap(lay, _kit_root(src) / BOOTSTRAP_REL)
    boot_status, boot_hash = regions.write_settings(lay.settings_file, [bootstrap_entry(lay)], recorded=None)
    if boot_status == "held":
        held[BOOTSTRAP_ID] = "settings.json could not be edited; the bootstrap entry was not added"
    else:
        regions_state[BOOTSTRAP_ID] = boot_hash
    if allowed_signers:
        shutil.copy2(allowed_signers, lay.signers_file)

    by_id = {c["id"]: c for c in release["components"]}

    def change(state):
        state["accepted"] = release["capabilities"]
        state["regions"].update(regions_state)
        state["release"] = {"version": release["version"], "commit": release["commit"], "adopted": True}
        for item, reason in held.items():
            state["held"] = [h for h in state["held"] if h["item"] != item]
            entry = {"item": item, "reason": reason}
            if item in plan:
                entry["generation"] = 0
                pending = lay.generation(0) / PENDING / target_prefix(by_id[item])
                if pending.exists():
                    entry["pending"] = st.home_relative(lay, pending)
            state["held"].append(entry)
    st.edit_state(lay, change)
    adopted = sorted(i for i, (a, _) in plan.items() if a == "adopt")
    st.log(lay, "adopted", release=release["version"], adopted=adopted, held=sorted(held))
    note = f"adopted {len(adopted)} existing item(s); held: {', '.join(sorted(held)) or 'none'}"
    return Outcome("applied", note, 0)


def run_uninstall(*, home: str | Path | None = None) -> Outcome:
    """Put plain copies back at the live paths and remove the kit's regions and entry; the data folder stays."""
    lay = st.layout(home)
    now = st.link_generation(lay.current)
    if now is None:
        return Outcome("not-installed", "nothing is adopted")
    state = st.load_state(lay)
    release = load_release(lay.current)
    sources = [lay.generation(n) for n in (0, st.link_generation(lay.last_good)) if n is not None and lay.generation(n).is_dir()]
    restored, kept = [], []
    for comp in component(release, "skill") + component(release, "hook"):
        live = live_path(lay.home, comp)
        origin = next((g / comp["placement"]["target"] for g in sources if (g / comp["placement"]["target"]).exists()), None)
        if live.is_symlink() and origin is not None:
            tmp = live.with_name(f".{live.name}.restoring")
            shutil.copytree(origin, tmp) if origin.is_dir() else shutil.copy2(origin, tmp)
            live.unlink()
            tmp.rename(live)
            restored.append(comp["id"])
    for comp in component(release, "instruction"):
        status = regions.remove_region(lay.home / comp["placement"]["file"], comp["placement"]["region"],
                                       recorded=state["regions"].get(comp["id"]))
        (restored if status == "removed" else kept).append(comp["id"])
    status, _ = regions.write_settings(lay.settings_file, [], old=[bootstrap_entry(lay)],
                                       recorded=state["regions"].get(BOOTSTRAP_ID))
    st.edit_state(lay, lambda s: s.update(paused=True))
    st.log(lay, "uninstalled", restored=restored, kept=kept, bootstrap=status)
    return Outcome("applied", f"restored {len(restored)} item(s); kept {len(kept)} edited; the data folder stays")
