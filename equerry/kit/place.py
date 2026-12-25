"""Placing a release: links for skills and hooks, regions for the shared files, the generation switch.

The ``placer`` seam is ``(live, target) -> None``; the default, :func:`link_placer`, makes a
relative symlink. Switching a generation is one atomic rename of the ``current`` link
(:func:`switch_link`), and so is going back. Nothing is ever deleted: what leaves the way goes
to the trash folder (:func:`move_to_trash`).
"""

from __future__ import annotations

import os
import shutil
import time
from collections.abc import Callable
from pathlib import Path

from . import regions
from .release import component, settings_entries
from .state import DATA_REL, KEEP_GENERATIONS, Layout, generation_numbers, link_generation, log

Placer = Callable[[Path, Path], None]
BOOTSTRAP_EVENT = "SessionStart"
BOOTSTRAP_TIMEOUT_S = 10
BOOTSTRAP_ID = "settings:bootstrap"


class PlacementError(Exception):
    """A live path is occupied by something the kit does not own."""


def switch_link(link: Path, target: Path | str, *, relative: bool = True) -> None:
    """Point ``link`` at ``target`` with one atomic rename (a temp link renamed over it)."""
    link = Path(link)
    if link.is_dir() and not link.is_symlink():
        raise PlacementError(f"{link.name} is a real folder, not a link the kit made")
    link.parent.mkdir(parents=True, exist_ok=True)
    value = relative_target(link, target) if relative else str(target)
    tmp = link.with_name(f".{link.name}.{os.getpid()}.tmp")
    if tmp.is_symlink():
        tmp.unlink()
    os.symlink(value, tmp)
    os.replace(tmp, link)


def relative_target(link: Path, target: Path | str) -> str:
    """What a relative link at ``link`` says to reach ``target``. A link is read from the real folder it
    stands in, so where a folder above it is a link itself (``~/.claude``), the way up starts there."""
    value, real = _way_from(link.parent, target), os.path.realpath(link.parent)
    if os.path.realpath(os.path.join(real, value)) == os.path.realpath(target):
        return value
    return _way_from(real, os.path.abspath(target))


def _way_from(folder: Path | str, target: Path | str) -> str:
    """The relative path from ``folder`` to ``target``; the full one where there is none (another Windows drive)."""
    try:
        return os.path.relpath(target, folder)
    except ValueError:
        return os.path.abspath(target)


def link_placer(live: Path, target: Path) -> None:
    """The default placer: ``live`` becomes a relative symlink to ``target`` (left alone if it already is)."""
    live = Path(live)
    if live.is_symlink() and os.readlink(live) == relative_target(live, target):
        return
    switch_link(live, target)


def is_ours(lay: Layout, live: Path) -> bool:
    """Whether ``live`` is a symlink that resolves inside the kit's data folder: only those are ours.
    So is one that would, were no folder above it a link (:func:`relative_target`; an earlier version
    wrote it so). A symlink of the person's own is treated like their edit."""
    live = Path(live)
    if not live.is_symlink():
        return False
    data = os.path.realpath(lay.data_dir)
    if os.path.realpath(live).startswith(data + os.sep):
        return True
    as_written = os.path.normpath(os.path.join(os.path.abspath(live.parent), os.readlink(live)))
    return not live.exists() and as_written.startswith(os.path.abspath(lay.data_dir) + os.sep)


def switch_generation(lay: Layout, link: Path, number: int) -> None:
    """Point ``current`` or ``last-good`` at generation ``number``."""
    switch_link(link, lay.generation(number))


def move_to_trash(lay: Layout, path: Path, *, reason: str) -> Path:
    """Move ``path`` into the trash folder (never delete); returns where it went."""
    lay.trash_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%S")
    dest = lay.trash_dir / f"{stamp}-{reason}-{Path(path).name}"
    n = 0
    while dest.exists() or dest.is_symlink():
        n += 1
        dest = lay.trash_dir / f"{stamp}-{reason}-{n}-{Path(path).name}"
    shutil.move(str(path), str(dest))
    return dest


def prune_generations(lay: Layout, *, keep: int = KEEP_GENERATIONS) -> list[int]:
    """Move generations older than the last ``keep`` (and not ``current`` or ``last-good``) to the trash."""
    numbers = generation_numbers(lay)
    protected = set(numbers[-keep:]) | {link_generation(lay.current), link_generation(lay.last_good)}
    moved = []
    for number in numbers:
        if number not in protected:
            move_to_trash(lay, lay.generation(number), reason=f"generation-{number}")
            moved.append(number)
    return moved


def live_path(home: Path, comp: dict) -> Path:
    """Where a skill or hook component lives in ``home``."""
    return Path(home) / comp["placement"]["live"]


def is_placed(lay: Layout, live: Path, kind: str) -> bool:
    """Whether ``live`` is a link that says what the kit writes for a ``kind`` (skill, hook) of that very name."""
    target = lay.current / f"{kind}s" / live.name
    return live.is_symlink() and os.readlink(live) in (relative_target(live, target), _way_from(live.parent, target))


def drop_unshipped(lay: Layout, release: dict, *, keep_for_rollback: bool = True) -> list[str]:
    """Move to the trash the links the kit made to a skill or hook that ``release``, the live one, does not
    ship; returns their ids. Only a link that leads nowhere and says what the kit writes for that very name is
    one of them. While ``last-good`` ships it, it stays (``keep_for_rollback``): going back needs it."""
    comps = component(release, "skill") + component(release, "hook")
    shipped = {live_path(lay.home, comp) for comp in comps}
    dropped = []
    for kind in ("skill", "hook"):
        folder = lay.claude_dir / f"{kind}s"
        for live in sorted(folder.iterdir()) if folder.is_dir() else ():
            if live in shipped or live.exists() or not is_placed(lay, live, kind):
                continue
            if keep_for_rollback and (lay.last_good / f"{kind}s" / live.name).exists():
                continue
            move_to_trash(lay, live, reason="no-longer-shipped")
            log(lay, "no-longer-shipped", item=f"{kind}:{live.name}")
            dropped.append(f"{kind}:{live.name}")
    return dropped


def import_path(lay: Layout, comp: dict) -> str:
    """The text of the CLAUDE.md import: a path through ``current``, written with ``~``."""
    return f"~/{DATA_REL}/sources/{lay.source}/current/{comp['placement']['target']}"


def bootstrap_entry(lay: Layout) -> dict:
    """The one SessionStart entry that runs the bootstrap, with the same guard style as the hooks."""
    path = f"{lay.bootstrap}"
    return {"event": BOOTSTRAP_EVENT,
            "hook": {"type": "command", "timeout": BOOTSTRAP_TIMEOUT_S,
                     "command": f'[ -f "{path}" ] && python3 "{path}" || true'}}


def hook_entries(release_base: Path, home: Path) -> list[dict]:
    """The settings entries of a release, rendered for ``home`` from its ``registrations.json``."""
    import json
    registrations = json.loads((Path(release_base) / "hooks" / "registrations.json").read_text(encoding="utf-8"))
    return settings_entries(registrations, hooks_dir=str(Path(home) / ".claude" / "hooks"))


def place_links(lay: Layout, release: dict, *, base: Path, placer: Placer = link_placer,
                skip: frozenset[str] = frozenset(),
                replace_real: frozenset[str] = frozenset()) -> tuple[dict[str, tuple[str, str | None]], list[Path]]:
    """Link every skill and hook of ``release`` (files taken from ``base``) into ``lay.home``.

    ``placed`` or ``held`` (the live path is someone's own file, or a symlink that is not the
    kit's). A component in ``replace_real`` may displace a real file or folder there (adopt, which
    has already copied it into generation 0): a folder goes to the trash, a file is replaced by the
    rename. Returns the statuses and the live paths that did not exist before (to undo on rollback)."""
    out: dict[str, tuple[str, str | None]] = {}
    created: list[Path] = []
    for comp in component(release, "skill") + component(release, "hook"):
        if comp["id"] in skip:
            continue
        live = live_path(lay.home, comp)
        present = live.exists() or live.is_symlink()
        if present and not is_ours(lay, live):
            if comp["id"] not in replace_real or live.is_symlink():
                out[comp["id"]] = ("held", None)
                continue
            if live.is_dir():
                move_to_trash(lay, live, reason="adopted")
        if not present:
            created.append(live)
        placer(live, Path(base) / comp["placement"]["target"])
        out[comp["id"]] = ("placed", comp["hash"])
    return out, created


def place_regions(lay: Layout, release: dict, *, base: Path, recorded: dict | None = None,
                  block_mode: str = "import", old: dict | None = None,
                  skip: frozenset[str] = frozenset(), force: frozenset[str] = frozenset(),
                  before_commit: Callable[[], None] | None = None) -> dict[str, tuple[str, str | None]]:
    """Write the block and the settings entries of ``release`` under the conffile rule.

    ``recorded`` is ``state['regions']``, ``old`` the entries earlier releases wrote
    (``state['entries']``); ``force`` names components the person said yes to replacing."""
    recorded, old = recorded or {}, old or {}
    out: dict[str, tuple[str, str | None]] = {}
    for comp in component(release, "instruction"):
        if comp["id"] in skip:
            continue
        template = (Path(base) / comp["placement"]["target"]).read_text(encoding="utf-8")
        rid = comp["placement"]["region"]
        block = regions.render_block(template, rid, mode=block_mode, import_path=import_path(lay, comp))
        out[comp["id"]] = regions.write_region(lay.home / comp["placement"]["file"], rid, block,
                                               recorded=recorded.get(comp["id"]), force=comp["id"] in force,
                                               before_commit=before_commit)
    for comp in component(release, "settings"):
        if comp["id"] in skip:
            continue
        out[comp["id"]] = regions.write_settings(
            lay.home / comp["placement"]["file"], hook_entries(base, lay.home), old=old.get(comp["id"], ()),
            recorded=recorded.get(comp["id"]), force=comp["id"] in force, before_commit=before_commit)
    return out


def place_release(lay: Layout, release: dict, *, base: Path, recorded: dict | None = None,
                  block_mode: str = "import", placer: Placer = link_placer, old: dict | None = None,
                  skip: frozenset[str] = frozenset(), force: frozenset[str] = frozenset(),
                  replace_real: frozenset[str] = frozenset(),
                  before_commit: Callable[[], None] | None = None) -> dict[str, tuple[str, str | None]]:
    """Links, then regions: every component of ``release`` placed into ``lay.home``.

    Returns ``{component id: (status, hash)}``."""
    out, _ = place_links(lay, release, base=base, placer=placer, skip=skip, replace_real=replace_real)
    out.update(place_regions(lay, release, base=base, recorded=recorded, block_mode=block_mode, old=old,
                             skip=skip, force=force, before_commit=before_commit))
    return out
