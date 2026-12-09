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
from .state import DATA_REL, KEEP_GENERATIONS, Layout, generation_numbers, link_generation

Placer = Callable[[Path, Path], None]
BOOTSTRAP_EVENT = "SessionStart"
BOOTSTRAP_TIMEOUT_S = 10
BOOTSTRAP_ID = "settings:bootstrap"


class PlacementError(Exception):
    """A live path is occupied by something the kit does not own."""


def switch_link(link: Path, target: Path | str, *, relative: bool = True) -> None:
    """Point ``link`` at ``target`` with one atomic rename (a temp link renamed over it)."""
    link = Path(link)
    if link.exists() and not link.is_symlink():
        raise PlacementError(f"{link.name} is not a link the kit made")
    link.parent.mkdir(parents=True, exist_ok=True)
    value = os.path.relpath(target, link.parent) if relative else str(target)
    tmp = link.with_name(f".{link.name}.{os.getpid()}.tmp")
    if tmp.is_symlink():
        tmp.unlink()
    os.symlink(value, tmp)
    os.replace(tmp, link)


def link_placer(live: Path, target: Path) -> None:
    """The default placer: ``live`` becomes a relative symlink to ``target``."""
    switch_link(live, target)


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
    registrations = json.loads((Path(release_base) / "hooks" / "registrations.json").read_text())
    return settings_entries(registrations, hooks_dir=str(Path(home) / ".claude" / "hooks"))


def place_release(lay: Layout, release: dict, *, base: Path, recorded: dict | None = None,
                  block_mode: str = "import", placer: Placer = link_placer,
                  skip: frozenset[str] = frozenset(),
                  before_commit: Callable[[], None] | None = None) -> dict[str, tuple[str, str | None]]:
    """Place every component of ``release`` into ``lay.home``, files taken from ``base``.

    Skills and hooks become links (``placed``; ``held`` if the live path is someone's own file);
    the block and the settings entries are written under the conffile rule. ``recorded`` is the
    ``state['regions']`` map; ``skip`` names components to leave alone. Returns
    ``{component id: (status, hash)}``."""
    recorded = recorded or {}
    out: dict[str, tuple[str, str | None]] = {}
    for comp in component(release, "skill") + component(release, "hook"):
        if comp["id"] in skip:
            continue
        live = live_path(lay.home, comp)
        if live.exists() and not live.is_symlink():
            out[comp["id"]] = ("held", None)
            continue
        placer(live, Path(base) / comp["placement"]["target"])
        out[comp["id"]] = ("placed", comp["hash"])
    for comp in component(release, "instruction"):
        if comp["id"] in skip:
            continue
        template = (Path(base) / comp["placement"]["target"]).read_text()
        rid = comp["placement"]["region"]
        block = regions.render_block(template, rid, mode=block_mode, import_path=import_path(lay, comp))
        out[comp["id"]] = regions.write_region(lay.home / comp["placement"]["file"], rid, block,
                                               recorded=recorded.get(comp["id"]), before_commit=before_commit)
    for comp in component(release, "settings"):
        if comp["id"] in skip:
            continue
        out[comp["id"]] = regions.write_settings(lay.home / comp["placement"]["file"],
                                                 hook_entries(base, lay.home),
                                                 recorded=recorded.get(comp["id"]), before_commit=before_commit)
    return out
