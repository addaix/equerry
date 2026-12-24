#!/usr/bin/env python3
"""Walls: keep a confidential project's folders and name inside its own team.

A project that must stay private to its team keeps one file, ``.claude/wall.json``, in its own
repository: the code name others may say, the folders and repositories it covers, the sessions
allowed in from elsewhere, and the names that must not get out. Nothing outside the project
repeats that list. Two readers use it:

- **the guard**, a Claude Code ``PreToolUse`` hook (``wall.py hook``): a tool call that names a
  walled folder or repository is denied, unless the session was started inside the wall or its
  name is on the wall's list;
- **the neutraliser** (:func:`neutralise`): a page about many projects passes its text through it
  before it is written, and the names come out as the code name.

What the guard cannot see, on purpose stated here and in ``docs/client-teams.md``: a search that
starts *above* a walled folder and does not name it, a path a script builds for itself, a session
that takes an allowed session's name, and anything that is not Claude Code. It stops accidents
and curiosity, not a program that sets out to get in. A guard that fails lets the call through (a
bug here would otherwise stop every session on the machine) and says so on stderr.

Standard library only and Python 3.9: hooks run under the system's ``python3``, where no package
is installed, so this file is also run by its path::

    python3 wall.py install --root <folder of project folders>   # register the hook
    python3 wall.py off | on | status                            # the switch

>>> wall = Wall(code="larkspur", folders=("/p/acme-port",), repos=("example/acme-port",),
...             sessions=("acme-lead",), names=("acme",))
>>> call = {"tool_name": "Read", "tool_input": {"file_path": "/p/acme-port/PLAN.md"}, "cwd": "/p/other"}
>>> refusal(call, [wall], started_in="/p/other", session="somebody").split(":")[0]
'This belongs to a walled project (larkspur)'
>>> refusal(call, [wall], started_in="/p/acme-port", session="somebody") is None
True
>>> refusal(call, [wall], started_in="/p/other", session="acme-lead") is None
True
>>> neutralise("Merged [Acme port 9](https://github.com/example/acme-port/pull/9) today", [wall])
'Merged larkspur port 9 today'
"""

from __future__ import annotations

import json
import os
import re
import shlex
import sys
import time
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from glob import glob
from pathlib import Path

SCHEMA = "equerry/wall/v1"
#: Where a project keeps its wall, relative to its own root.
WALL_FILE = ".claude/wall.json"
#: This machine's switch and the folders whose children may hold walls. Names no project.
CONFIG_ENV = "EQUERRY_WALLS_CONFIG"
DFLT_CONFIG = "~/.config/equerry/walls.json"
#: Agent homes whose session registry gives a session's name, and whose settings take the hook.
HOMES_GLOB = "~/.claude*"
PATH_KEYS = ("file_path", "notebook_path", "path")
FILE_TOOLS = ("Read", "Edit", "MultiEdit", "Write", "NotebookEdit", "Grep", "Glob")
SHELL_TOOLS = ("Bash", "Monitor", "PowerShell")
MATCHER = "|".join((*FILE_TOOLS, *SHELL_TOOLS, "WebFetch", "mcp__.*"))
HOOK_TIMEOUT_S = 10
_SPLIT = re.compile(r"[\s;&|<>()`\"',=]+")
_LINK = re.compile(r"\[([^\]\n]*)\]\(([^)\s]*)[^)\n]*\)")
_URL = re.compile(r"https?://[^\s)>\]]+")


@dataclass(frozen=True)
class Wall:
    """One project's wall. ``folders`` are absolute; ``names`` are regular expressions."""

    code: str
    folders: tuple[str, ...]
    repos: tuple[str, ...] = ()
    sessions: tuple[str, ...] = ()
    names: tuple[str, ...] = ()


# ------------------------------------------------------------------ reading


def _real(path: str, base: str = "") -> str:
    return os.path.realpath(os.path.join(base, os.path.expanduser(path)))


def load_wall(path: str | Path) -> Wall:
    """The wall in one file. Its project's own folder is always covered; other folders are
    relative to it, or start with ``~``."""
    path = Path(path)
    doc = json.loads(path.read_text(encoding="utf-8"))
    if doc.get("schema") != SCHEMA or not doc.get("code"):
        raise ValueError(f"not a wall (schema {SCHEMA}, with a code)")
    root = str(path.resolve().parents[1])
    folders = dict.fromkeys([root, *(_real(f, root) for f in doc.get("folders") or [])])
    names = tuple(doc.get("names") or ())
    for name in names:
        re.compile(name)
    return Wall(str(doc["code"]), tuple(folders), tuple(doc.get("repos") or ()),
                tuple(doc.get("sessions") or ()), names)


def load(roots: Iterable[str | Path], *, strict: bool = False) -> list[Wall]:
    """The walls of every project folder directly under ``roots``.

    A wall that cannot be read is reported on stderr and skipped, or raises with ``strict``
    (for a caller that must not go on without it).
    """
    walls = []
    for root in roots:
        for path in sorted(glob(os.path.join(os.path.expanduser(str(root)), "*", WALL_FILE))):
            try:
                walls.append(load_wall(path))
            except (OSError, ValueError, re.error) as exc:
                if strict:
                    raise
                print(f"walls: a wall file could not be read ({type(exc).__name__})", file=sys.stderr)
    return walls


def config_path() -> Path:
    return Path(os.path.expanduser(os.environ.get(CONFIG_ENV) or DFLT_CONFIG))


def read_config() -> dict:
    """``{"roots": [...], "off": bool}``; empty when this machine has none."""
    try:
        return json.loads(config_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def session_name(session_id: str, *, homes: str = HOMES_GLOB) -> str:
    """The name of a live session, from the agent homes' registries; ``""`` when unknown."""
    if not session_id:
        return ""
    for path in glob(os.path.join(os.path.expanduser(homes), "sessions", "*.json")):
        try:
            entry = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if entry.get("sessionId") == session_id:
            return str(entry.get("name") or "")
    return ""


# ------------------------------------------------------------------ the guard


def _inside(path: str, folder: str) -> bool:
    path, folder = path.casefold(), folder.casefold()  # macOS ignores case in file names
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def _expand(token: str, variables: Mapping[str, str]) -> str:
    for name, value in variables.items():
        token = re.sub(r"\$(?:%s\b|\{%s\})" % (name, name), lambda _m, v=value: v, token)
    return token


def _paths(call: Mapping, variables: Mapping[str, str]) -> list[str]:
    """Every path a call names, made absolute."""
    tool, args = str(call.get("tool_name") or ""), call.get("tool_input") or {}
    cwd = str(call.get("cwd") or os.getcwd())
    if tool in FILE_TOOLS:
        named = [str(args[key]) for key in PATH_KEYS if args.get(key)]
        if tool in ("Grep", "Glob"):
            named = named or ["."]
            named += [str(args["pattern"])] if tool == "Glob" and args.get("pattern") else []
        return [_real(_expand(n, variables), cwd) for n in named]
    if tool in SHELL_TOOLS:
        tokens = [t for t in _SPLIT.split(str(args.get("command") or "")) if t]
        paths, moving = [], False
        if tokens[:1] != ["cd"]:
            paths.append(_real(cwd))
        for token in (_expand(t, variables) for t in tokens):
            if token == "cd":
                moving = True
            elif moving:
                cwd, moving = _real(token, cwd), False
                paths.append(cwd)
            elif not token.startswith("-"):
                paths.append(_real(token, cwd))
        return paths
    return []


def _texts(value: object) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, Mapping):
        for item in value.values():
            yield from _texts(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _texts(item)


def _names_repo(text: str, repo: str) -> bool:
    return re.search(r"(?<![\w.-])%s(?![\w-])" % re.escape(repo), text, re.IGNORECASE) is not None


def refusal(call: Mapping, walls: Sequence[Wall], *, started_in: str, session: str = "",
            variables: Mapping[str, str] | None = None) -> str | None:
    """Why this call is refused, or ``None``. Says the code name only.

    ``started_in`` is the folder the session was started in, never its current folder: moving
    into a walled folder does not open it.
    """
    home = _real(started_in) if started_in else ""
    shut = [w for w in walls
            if session not in w.sessions and not any(home and _inside(home, f) for f in w.folders)]
    if not shut:
        return None
    paths = _paths(call, {"HOME": os.path.expanduser("~"), **(variables or {})})
    tool = str(call.get("tool_name") or "")
    texts = [] if tool in FILE_TOOLS else list(_texts(call.get("tool_input") or {}))
    for wall in shut:
        if any(_inside(p, f) for p in paths for f in wall.folders) or any(
                _names_repo(t, r) for t in texts for r in wall.repos):
            return (f"This belongs to a walled project ({wall.code}): only its own team's sessions open it. "
                    f"Do not look for another way in. Ask the principal, or hand the question to the "
                    f"{wall.code} team.")
    return None


def hook(stdin=None) -> int:
    """Answer one ``PreToolUse`` call: a deny as JSON, or nothing. Always exits 0."""
    try:
        config = read_config()
        roots = config.get("roots") or []
        walls = [] if config.get("off") else load(roots)
        if not walls:
            return 0
        call = json.load(stdin or sys.stdin)
        started_in = os.environ.get("CLAUDE_PROJECT_DIR") or str(call.get("cwd") or "")
        # $PP, the usual name of the folder of project folders, may be set or only written in notes
        variables = {"PP": os.environ.get("PP") or str(Path(os.path.expanduser(roots[0])).parent)}
        if refusal(call, walls, started_in=started_in, variables=variables) is None:
            return 0  # the common case: the session registry is not read
        reason = refusal(call, walls, started_in=started_in, variables=variables,
                         session=session_name(str(call.get("session_id") or "")))
        if reason:
            print(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PreToolUse", "permissionDecision": "deny",
                "permissionDecisionReason": reason}}))
    except Exception as exc:
        print(f"walls: the guard failed and let the call through ({type(exc).__name__})", file=sys.stderr)
    return 0


# ------------------------------------------------------------------ the neutraliser


def neutralise(text: str, walls: Sequence[Wall]) -> str:
    """``text`` with each wall's names replaced by its code name.

    A link whose address holds a name keeps its words and loses its address (a rewritten
    address would lead nowhere); a bare address that holds one is withheld.
    """
    for wall in walls:
        hidden = [*wall.names, *(re.escape(r) for r in wall.repos)]
        if not hidden:
            continue
        name = re.compile("|".join(f"(?:{n})" for n in hidden), re.IGNORECASE)
        text = _LINK.sub(lambda m: m[1] if name.search(m[2]) else m[0], text)
        text = _URL.sub(lambda m: f"(link withheld: {wall.code})" if name.search(m[0]) else m[0], text)
        text = name.sub(wall.code, text)
    return text


# ------------------------------------------------------------------ install and switch


def _write_config(**changes) -> None:
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({**read_config(), **changes}, indent=2) + "\n", encoding="utf-8")


def hook_command() -> str:
    here = shlex.quote(os.path.abspath(__file__))
    return f"[ -f {here} ] && /usr/bin/python3 {here} hook || true"


def register(settings: str | Path) -> bool:
    """Add the hook to one settings file, once, keeping a dated copy. ``False``: already there."""
    path = Path(settings).expanduser()
    before = path.read_text(encoding="utf-8")
    doc = json.loads(before)
    entries = doc.setdefault("hooks", {}).setdefault("PreToolUse", [])
    if any("walls/wall.py" in str(h.get("command")) for e in entries for h in e.get("hooks") or []):
        return False
    entries.append({"matcher": MATCHER, "hooks": [
        {"type": "command", "command": hook_command(), "timeout": HOOK_TIMEOUT_S}]})
    path.with_name(f"{path.name}.bak-walls-{time.strftime('%Y%m%dT%H%M%S')}").write_text(before, encoding="utf-8")
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return True


def main(argv: Sequence[str] | None = None) -> int:
    """``hook`` | ``install --root DIR [--settings FILE]`` | ``on`` | ``off`` | ``status``."""
    import argparse

    ap = argparse.ArgumentParser(prog="walls", description="Keep confidential projects inside their own team.")
    ap.add_argument("command", choices=["hook", "install", "on", "off", "status"])
    ap.add_argument("--root", action="append", default=[], help="a folder whose children are projects (install)")
    ap.add_argument("--settings", action="append", default=[],
                    help="a settings.json to register the hook in (install); default: every agent home's")
    args = ap.parse_args(argv)
    if args.command == "hook":
        return hook()
    if args.command == "install":
        roots = list(dict.fromkeys([*(read_config().get("roots") or []), *map(os.path.abspath, args.root)]))
        if not roots:
            ap.error("install needs --root, the folder that holds the project folders")
        _write_config(roots=roots, off=False)
        for settings in args.settings or sorted(glob(os.path.expanduser(f"{HOMES_GLOB}/settings.json"))):
            print(f"{settings}: {'registered' if register(settings) else 'already registered'}")
    elif args.command in ("on", "off"):
        _write_config(off=args.command == "off")
    config = read_config()
    walls = load(config.get("roots") or [])
    print(f"walls are {'OFF' if config.get('off') else 'on'}: "
          + (", ".join(f"{w.code} ({len(w.folders)} folders)" for w in walls) or "none found"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
