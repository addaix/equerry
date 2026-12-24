"""Shared regions: the CLAUDE.md block and the settings.json entries, written under the conffile rule.

A region is something equerry writes into a file that belongs to the person. It is found by a
stable id prefix (``<!-- equerry: fix-at-source block`` ... ``<!-- /equerry: fix-at-source block``),
never by the full marker line, and settings entries are found by their command string. A region
is replaced only if it still matches the hash of what the kit wrote; otherwise the person's
version is kept and the item is held (status ``"held"``). A region whose markers were removed
counts as declined and is not added back. Every write re-reads the file just before the rename and
aborts with :class:`Conflict` if another writer got there first.

Statuses returned by the writers: ``written``, ``unchanged``, ``held``, ``declined``. A region the kit
never wrote (``recorded`` is ``None``) that differs from ours is the person's: ``held``, unless the
person said yes (``force``). A file that is not UTF-8 (or not JSON) is held, never rewritten.

:func:`find_region`, :func:`count_regions`, :func:`with_region` and :func:`cas_edit` are the plain primitives,
with no conffile rule of their own: ``equerry.refs`` uses them for a region that is generated from other files
and so is always rewritten.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from ._atomic import atomic_write
from .hashing import json_hash, sha256_bytes, text_hash

START_PREFIX = "<!-- equerry: "
END_PREFIX = "<!-- /equerry: "
BLOCK_MODES = ("import", "inline")
_HEADING = re.compile(r"^#{1,2} ")


class Conflict(Exception):
    """The file changed between our read and our write; nothing was written."""


@dataclass(frozen=True)
class Region:
    """A found region: character offsets into the text, its text, whether it has its end marker."""

    start: int
    end: int
    text: str
    complete: bool


def start_marker(rid: str) -> str:
    return f"{START_PREFIX}{rid} (managed by the equerry kit; edit a copy of the skill, not this block) -->"


def end_marker(rid: str) -> str:
    return f"{END_PREFIX}{rid} -->"


def count_regions(text: str, rid: str) -> int:
    """How many start markers for ``rid`` the text holds (a healthy file has one)."""
    return sum(1 for line in text.splitlines() if line.startswith(START_PREFIX + rid))


def find_region(text: str, rid: str) -> Region | None:
    """The first region for ``rid``: start marker through end marker (or, for an old block
    that never had an end marker, through the line before the next level-1 or 2 heading after
    the block's own, else the end of the text)."""
    lines = text.splitlines(keepends=True)
    offsets, pos = [], 0
    for line in lines:
        offsets.append(pos)
        pos += len(line)
    start = next((i for i, line in enumerate(lines) if line.startswith(START_PREFIX + rid)), None)
    if start is None:
        return None
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith(END_PREFIX + rid)), None)
    complete = end is not None
    if end is None:
        headings = [i for i in range(start + 1, len(lines)) if _HEADING.match(lines[i])]
        end = (headings[1] if len(headings) > 1 else len(lines)) - 1
    stop = offsets[end] + len(lines[end])
    return Region(offsets[start], stop, text[offsets[start]:stop].rstrip("\n"), complete)


def render_block(template: str, rid: str, *, mode: str = "import", import_path: str = "") -> str:
    """The block written into CLAUDE.md: markers and one import line, or the full template."""
    if mode not in BLOCK_MODES:
        raise ValueError(f"block_mode must be one of {BLOCK_MODES}, not {mode!r}")
    if mode == "inline":
        return template.strip("\n")
    return "\n".join([start_marker(rid), f"@{import_path}", end_marker(rid)])


def with_region(text: str, rid: str, block: str | None) -> str:
    """``text`` with the ``rid`` region replaced by ``block`` (appended if absent; removed if ``None``)."""
    found = find_region(text, rid)
    if found is None:
        if block is None:
            return text
        separator = "" if not text else ("\n" if text.endswith("\n") else "\n\n")
        return f"{text}{separator}{block}\n"
    head, tail = text[:found.start], text[found.end:]
    if block is not None:
        return head + block + ("\n" if text[:found.end].endswith("\n") else "") + tail
    head, tail = head.rstrip("\n"), tail.lstrip("\n")
    return "\n\n".join(part for part in (head, tail) if part) + ("\n" if head or tail else "")


def cas_edit(path: Path, transform: Callable[[bytes | None], bytes | None], *,
             before_commit: Callable[[], None] | None = None) -> bool:
    """Compare-and-swap edit: ``transform(old bytes or None)`` returns the new bytes (or ``None``
    for no change); the file is re-read just before the atomic rename and :class:`Conflict` is
    raised if it differs from what ``transform`` saw. ``before_commit`` is a test seam."""
    path = Path(path)
    before = path.read_bytes() if path.exists() else None
    new = transform(before)
    if new is None or new == before:
        return False
    if before_commit:
        before_commit()
    now = path.read_bytes() if path.exists() else None
    if (None if now is None else sha256_bytes(now)) != (None if before is None else sha256_bytes(before)):
        raise Conflict(f"{path.name} changed while it was being updated; nothing was written")
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(path, new)
    return True


def _decode(old: bytes | None) -> str | None:
    """The text of a file, ``""`` when it does not exist, ``None`` when it is not UTF-8."""
    try:
        return old.decode("utf-8") if old else ""
    except UnicodeDecodeError:
        return None


def write_region(path: Path, rid: str, block: str, *, recorded: str | None, force: bool = False,
                 before_commit: Callable[[], None] | None = None) -> tuple[str, str | None]:
    """Write ``block`` as the ``rid`` region of ``path`` under the conffile rule.

    ``recorded`` is the hash of what the kit wrote last (``None`` if it never did). Returns
    ``(status, hash of the region as it now stands)``."""
    result: list = []

    def transform(old: bytes | None):
        text = _decode(old)
        if text is None or count_regions(text, rid) > 1:
            result[:] = ["held", None]
            return None
        found = find_region(text, rid)
        if found is None:
            result[:] = ["declined", None] if recorded else ["written", text_hash(block)]
            return None if recorded else with_region(text, rid, block).encode()
        if text_hash(found.text) == text_hash(block):
            result[:] = ["unchanged", text_hash(block)]
        elif force or (recorded is not None and text_hash(found.text) == recorded):
            result[:] = ["written", text_hash(block)]
            return with_region(text, rid, block).encode()
        else:
            result[:] = ["held", text_hash(found.text)]
        return None

    cas_edit(path, transform, before_commit=before_commit)
    return result[0], result[1]


def remove_region(path: Path, rid: str, *, recorded: str | None,
                  before_commit: Callable[[], None] | None = None) -> str:
    """Remove the ``rid`` region only if it still matches ``recorded``; ``removed``, ``held`` or ``absent``."""
    result: list = []

    def transform(old: bytes | None):
        text = _decode(old)
        found = find_region(text, rid) if text is not None else None
        if text is None:
            result[:] = ["held"]
        elif found is None:
            result[:] = ["absent"]
        elif recorded is None or text_hash(found.text) != recorded:
            result[:] = ["held"]
        else:
            result[:] = ["removed"]
            return with_region(text, rid, None).encode()
        return None

    cas_edit(path, transform, before_commit=before_commit)
    return result[0]


# --- settings.json entries ----------------------------------------------------------------------

def _entry_key(entry: dict) -> tuple:
    return (entry["event"], entry.get("matcher"), entry["hook"]["command"])


def entries_in(settings: dict, commands: Iterable[str]) -> list[dict]:
    """The hook entries of ``settings`` whose command is one of ``commands``, as ``{event, matcher?, hook}``."""
    wanted, found = set(commands), []
    for event, groups in (settings.get("hooks") or {}).items():
        for group in groups:
            for hook in group.get("hooks", []):
                if hook.get("command") in wanted:
                    entry = {"event": event, "hook": dict(hook)}
                    if group.get("matcher"):
                        entry["matcher"] = group["matcher"]
                    found.append(entry)
    return sorted(found, key=_entry_key)


def groups_with_more(settings: dict, commands: Iterable[str]) -> bool:
    """Whether a group that holds one of ``commands`` has a key besides its hooks and matcher."""
    wanted = set(commands)
    return any(set(group) - {"hooks", "matcher"} for groups in (settings.get("hooks") or {}).values() for group in groups
               if any(hook.get("command") in wanted for hook in group.get("hooks", [])))


def foreign_entries(settings: dict, needle: str, known: Iterable[str]) -> list[str]:
    """Commands in ``settings`` that mention ``needle`` but are not one of the ``known`` commands."""
    known = set(known)
    return [h["command"] for groups in (settings.get("hooks") or {}).values() for g in groups
            for h in g.get("hooks", []) if needle in h.get("command", "") and h["command"] not in known]


def _drop_entries(settings: dict, commands: set[str]) -> None:
    hooks = settings.get("hooks") or {}
    for event in list(hooks):
        groups = []
        for group in hooks[event]:
            kept = [h for h in group.get("hooks", []) if h.get("command") not in commands]
            if kept:
                groups.append({**group, "hooks": kept})
        hooks[event] = groups
        if not groups:
            del hooks[event]


def _add_entries(settings: dict, entries: list[dict]) -> None:
    hooks = settings.setdefault("hooks", {})
    for entry in entries:
        groups = hooks.setdefault(entry["event"], [])
        group = next((g for g in groups if g.get("matcher") == entry.get("matcher")), None)
        if group is None:
            group = {"hooks": []}
            if entry.get("matcher"):
                group = {"matcher": entry["matcher"], "hooks": []}
            groups.append(group)
        group["hooks"].append(dict(entry["hook"]))


def entries_hash(entries: list[dict]) -> str:
    """Hash of a list of entries in canonical form (order-independent)."""
    return json_hash(sorted(entries, key=_entry_key))


_INDENT = re.compile(r'^([ \t]+)"', flags=re.M)


def dump_settings(settings: dict, raw: bytes | None) -> bytes:
    """``settings`` as JSON in the style of the file it came from (its indent, its final newline), UTF-8."""
    text = raw.decode("utf-8") if raw else ""
    match = _INDENT.search(text)
    indent = match.group(1) if match else 2
    body = json.dumps(settings, indent=indent, ensure_ascii=False)
    return (body + ("\n" if not text or text.endswith("\n") else "")).encode("utf-8")


def write_settings(path: Path, new: list[dict], *, old: Iterable[dict] = (), recorded: str | None,
                   force: bool = False, before_commit: Callable[[], None] | None = None) -> tuple[str, str | None]:
    """Make ``new`` (and not ``old``) the kit's entries in ``path`` (settings.json) under the conffile rule.

    ``old`` are entries an earlier release wrote, so a changed command replaces them instead of
    reading as the person's decline. Returns ``(status, hash of the entries now there)``; a file
    that is not valid JSON is never touched (``held``)."""
    result: list = []
    new_hash = entries_hash(new)

    def transform(raw: bytes | None):
        try:
            settings = json.loads(raw) if raw and raw.strip() else {}
        except ValueError:
            result[:] = ["held", None]
            return None
        commands = {e["hook"]["command"] for e in [*new, *old]}
        found = entries_in(settings, commands)
        if found and entries_hash(found) == new_hash:
            result[:] = ["unchanged", new_hash]
            return None
        if not found and recorded and not force:
            result[:] = ["declined", None]
            return None
        if found and not force and (recorded is None or entries_hash(found) != recorded):
            result[:] = ["held", entries_hash(found)]
            return None
        _drop_entries(settings, commands)
        _add_entries(settings, new)
        result[:] = ["written", new_hash]
        return dump_settings(settings, raw)

    cas_edit(path, transform, before_commit=before_commit)
    return result[0], result[1]


def remove_commands(path: Path, commands: Iterable[str], *,
                    before_commit: Callable[[], None] | None = None) -> list[dict]:
    """Remove the hook entries whose command is in ``commands`` (the person said yes to replacing them);
    returns the entries removed, so the caller can keep them in the trash."""
    removed: list = []

    def transform(raw: bytes | None):
        try:
            settings = json.loads(raw) if raw and raw.strip() else {}
        except ValueError:
            return None
        removed[:] = entries_in(settings, commands)
        if not removed:
            return None
        _drop_entries(settings, set(commands))
        return dump_settings(settings, raw)

    cas_edit(path, transform, before_commit=before_commit)
    return removed
