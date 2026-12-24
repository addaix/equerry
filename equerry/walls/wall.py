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
starts *above* a walled folder and does not name it, a path a script builds for itself, a second clone,
a session that takes an allowed session's name, and anything that is not Claude Code. It stops accidents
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
import shutil
import sys
import tempfile
import time
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from glob import escape as glob_escape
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
#: Above this many words (a heredoc) a repeated word is looked at once.
MANY_WORDS = 2000
_SPLIT = re.compile(r"[\s;&|<>()`\"',=]+")
_LINK = re.compile(r"\[([^\]\n]*)\]\(([^)\s]*)[^)\n]*\)")
_URL = re.compile(r"https?://[^\s)>\]\"'<|`]+")
_REPO = re.compile(r"[\w.-]+/[\w.-]+")
#: A name this short is replaced only where it stands alone.
SHORT_NAME = 4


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


def _strings(doc: Mapping, key: str) -> list[str]:
    value = doc.get(key) or []
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        raise ValueError(f"{key} must be a list of non-empty texts")
    return value


def _pattern(name: str) -> str:
    """``name`` when it is a regular expression, else the text itself, so that a name like
    ``C++ Corp`` is still hidden and never takes the wall down with it."""
    try:
        re.compile(name)
    except re.error:
        return re.escape(name)
    return name


def _worktrees(root: str) -> list[str]:
    """The git worktrees of the project, which are copies of it elsewhere."""
    found = []
    for path in glob(os.path.join(glob_escape(root), ".git", "worktrees", "*", "gitdir")):
        try:
            found.append(os.path.dirname(Path(path).read_text(encoding="utf-8").strip()))
        except OSError:
            continue
    return [_real(f) for f in found if os.path.isabs(f)]


def load_wall(path: str | Path) -> Wall:
    """The wall in one file. Its project's own folder and git worktrees are always covered;
    other folders are relative to it, or start with ``~``."""
    path = Path(path).absolute()
    doc = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA or not doc.get("code"):
        raise ValueError(f"not a wall (schema {SCHEMA}, with a code)")
    root = _real(str(path.parents[1]))
    folders = [root]
    for named in _strings(doc, "folders"):
        folder = _real(named, root)
        if "$" in named or _inside(_real("~"), folder) or (folder != root and _inside(root, folder)):
            raise ValueError("a walled folder may not hold a variable, the home folder or the project itself")
        folders.append(folder)
    repos = _strings(doc, "repos")
    if not all(_REPO.fullmatch(r) for r in repos):
        raise ValueError("repos are written owner/name")
    return Wall(str(doc["code"]), tuple(dict.fromkeys([*folders, *_worktrees(root)])), tuple(repos),
                tuple(_strings(doc, "sessions")), tuple(map(_pattern, _strings(doc, "names"))))


def load(roots: Iterable[str | Path], *, strict: bool = False) -> list[Wall]:
    """The walls of every project folder directly under ``roots``.

    A wall that cannot be read is reported on stderr and skipped, or raises with ``strict``
    (for a caller that must not go on without it).
    """
    walls = []
    for root in roots:
        for path in sorted(glob(os.path.join(glob_escape(os.path.expanduser(str(root))), "*", WALL_FILE))):
            try:
                walls.append(load_wall(path))
            except (OSError, ValueError) as exc:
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
    # macOS ignores case in file names, and may store an accent apart from its letter
    path, folder = (unicodedata.normalize("NFC", p).casefold() for p in (path, folder))
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def _expand(token: str, variables: Mapping[str, str]) -> str:
    for name, value in variables.items():
        token = re.sub(r"\$(?:%s\b|\{%s\})" % (name, name), lambda _m, v=value: v, token)
    return token


def _words(command: str) -> Iterable[list[str]]:
    """The command cut two ways: as a shell reads it (a quoted path with a space is one word),
    and at every separator, which also sees into ``bash -c "..."`` and ``--file=...``."""
    lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        yield list(lexer)
    except ValueError:  # an unbalanced quote, as in many heredocs
        pass
    yield [w for w in _SPLIT.split(command) if w]


def _walk(words: Sequence[str], cwd: str, variables: Mapping[str, str]) -> Iterable[str]:
    """Every path the words of a command could name, following ``cd`` and ``-C``."""
    if words[:1] not in (["cd"], ["pushd"]):
        yield _real(cwd)
    moving = pointing = False
    beside: list[str] = []  # folders given with -C, from which later words may start
    for word in dict.fromkeys(words) if len(words) > MANY_WORDS else words:
        word = _expand(word, variables)
        if word.startswith("-C") and len(word) > 2:  # make -C/folder
            word, pointing = word[2:], True
        if word in ("cd", "pushd"):
            moving = True
        elif word == "-C":
            pointing = True
        elif word.startswith("-"):
            continue
        elif moving:
            cwd, moving = _real(word, cwd), False
            yield cwd
        else:
            found = [_real(word, base) for base in (cwd, *beside)]
            yield from found
            if pointing:
                beside, pointing = [*beside, *found], False


def _paths(call: Mapping, variables: Mapping[str, str]) -> set[str]:
    """Every path a call names, made absolute."""
    tool, args = str(call.get("tool_name") or ""), call.get("tool_input") or {}
    cwd = str(call.get("cwd") or os.getcwd())
    if tool in FILE_TOOLS:
        named = [_real(_expand(str(args[key]), variables), cwd) for key in PATH_KEYS if args.get(key)]
        if tool in ("Grep", "Glob"):
            named = named or [_real(cwd)]
            within = args.get("pattern") if tool == "Glob" else args.get("glob")
            named += [_real(_expand(str(within), variables), named[0])] if within else []
        return set(named)
    if tool in SHELL_TOOLS:
        return {path for words in _words(str(args.get("command") or "")) for path in _walk(words, cwd, variables)}
    named = [re.sub(r"^file://", "", t) for t in _texts(args) if "/" in t and "\n" not in t]
    named = [re.sub(r"^PP/", "$PP/", n) for n in named if "://" not in n]  # a connector's way to write $PP
    return {_real(_expand(n, variables), cwd) for n in named}


def _texts(value: object) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, Mapping):
        for item in value.values():
            yield from _texts(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _texts(item)


def _pairs(value: object) -> Iterable[str]:
    """``owner/name`` for each mapping that gives the two apart, as GitHub tools do."""
    if isinstance(value, Mapping):
        if value.get("owner") and value.get("repo"):
            yield f"{value['owner']}/{value['repo']}"
        for item in value.values():
            yield from _pairs(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _pairs(item)


def _names_repo(text: str, repo: str) -> bool:
    """Whether ``text`` names the repository, in full or as ``gh repo <verb> <name>``."""
    end = r"(?![\w-]|\.(?!git\b)\w)"
    name = re.escape(repo.split("/")[1])
    return re.search(r"(?<![\w.-])%s%s|\bgh\s+repo\s+\w+\s+(?:-\S+\s+)*%s(?!/)%s" % (re.escape(repo), end, name, end),
                     text, re.IGNORECASE) is not None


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
    texts = [] if tool in FILE_TOOLS else [t for f in (_texts, _pairs) for t in f(call.get("tool_input") or {})]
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


def _hidden(wall: Wall) -> re.Pattern | None:
    """One expression for everything of a wall that must not be read in a shared page."""
    def loose(name: str) -> str:
        name = unicodedata.normalize("NFC", name)
        if re.fullmatch(r"\w{1,%d}" % SHORT_NAME, name):
            return r"\b%s\b" % name
        if re.fullmatch(r"[\w ]+", name):  # words: Jo Field, Jo-Field, jo_field, JoField
            return r"(?:[\s_-]|%20)*".join(name.split())
        return f"{name}|{re.escape(name)}"  # as an expression, and as written: C++ Corp is both

    own = [*(r.split("/")[1] for r in wall.repos), *(os.path.basename(f) for f in wall.folders[:1])]
    parts = [*(re.escape(r) for r in wall.repos), *(loose(n) for n in wall.names if n),
             *(r"\b%s\b" % re.escape(o) for o in own if len(o) > SHORT_NAME)]
    return re.compile("|".join(f"(?:{p})" for p in parts), re.IGNORECASE) if parts else None


def neutralise(text: str, walls: Sequence[Wall]) -> str:
    """``text`` with each wall's names, repositories and folder name replaced by its code name.

    A link whose address holds a name keeps its words and loses its address (a rewritten
    address would lead nowhere); a bare address that holds one is withheld. A name written in
    another way (without its accents, abbreviated) is found only when the wall lists it.
    """
    for wall in walls:
        name = _hidden(wall)
        if name is None:
            continue
        text = unicodedata.normalize("NFC", text)
        text = _LINK.sub(lambda m: m[1] if name.search(m[2]) else m[0], text)
        text = _URL.sub(lambda m: f"(link withheld: {wall.code})" if name.search(m[0]) else m[0], text)
        text = name.sub(wall.code, text)
    return text


# ------------------------------------------------------------------ install and switch


def _replace(path: Path, text: str) -> None:
    """Write ``text`` in one step, so no session reads half a file; the file keeps its mode."""
    path = path.resolve()
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    with os.fdopen(handle, "w", encoding="utf-8") as out:
        out.write(text)
    if path.exists():
        shutil.copymode(path, temporary)
    os.replace(temporary, path)


def _write_config(**changes) -> None:
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    _replace(path, json.dumps({**read_config(), **changes}, indent=2) + "\n")


def hook_command() -> str:
    here = shlex.quote(os.path.abspath(__file__))
    return f"if [ -f {here} ]; then /usr/bin/python3 {here} hook; else echo 'walls: the guard is missing' >&2; fi"


def _registered(doc: Mapping) -> list[dict]:
    """The hook's entries in a settings document."""
    return [h for e in (doc.get("hooks") or {}).get("PreToolUse") or [] for h in e.get("hooks") or []
            if "walls/wall.py" in str(h.get("command"))]


def register(settings: str | Path) -> str:
    """Put the hook in one settings file, once, keeping a dated copy: what was done, in words."""
    path = Path(settings).expanduser()
    doc = json.loads(path.read_text(encoding="utf-8"))
    ours = _registered(doc)
    if ours and all(h["command"] == hook_command() for h in ours):
        return "already registered"
    for entry in ours:
        entry["command"] = hook_command()
    if not ours:
        doc.setdefault("hooks", {}).setdefault("PreToolUse", []).append({"matcher": MATCHER, "hooks": [
            {"type": "command", "command": hook_command(), "timeout": HOOK_TIMEOUT_S}]})
    shutil.copy2(path, path.with_name(f"{path.name}.bak-walls-{time.strftime('%Y%m%dT%H%M%S')}"))
    _replace(path, json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
    return "now points to this copy" if ours else "registered"


def registration(settings: str | Path) -> str:
    """Whether the hook in one settings file is there and would run, in words."""
    try:
        commands = [str(h["command"]) for h in _registered(json.loads(Path(settings).read_text(encoding="utf-8")))]
    except (OSError, ValueError):
        return "cannot be read"
    if not commands:
        return "not registered"
    scripts = [w for c in commands for w in _SPLIT.split(c) if w.endswith("walls/wall.py")]
    return "registered" if all(map(os.path.isfile, scripts)) else "registered, but its file is gone: run install again"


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
    settings, failed = args.settings or sorted(glob(os.path.expanduser(f"{HOMES_GLOB}/settings.json"))), False
    if args.command == "install":
        roots = list(dict.fromkeys([*(read_config().get("roots") or []), *map(os.path.abspath, args.root)]))
        if not roots:
            ap.error("install needs --root, the folder that holds the project folders")
        _write_config(roots=roots, off=False)
        if (Path(__file__).resolve().parents[2] / ".git").is_file():
            print("walls: this is a git worktree; if it goes, the guard goes. Install from the main checkout.", file=sys.stderr)
        for path in settings:
            try:
                print(f"{path}: {register(path)}")
            except (OSError, ValueError, AttributeError) as exc:
                failed = True
                print(f"{path}: left as it was ({type(exc).__name__})", file=sys.stderr)
    elif args.command in ("on", "off"):
        _write_config(off=args.command == "off")
    config = read_config()
    walls = load(config.get("roots") or [])
    print(f"walls are {'OFF' if config.get('off') else 'on'}: "
          + (", ".join(f"{w.code} ({len(w.folders)} folders)" for w in walls) or "none found"))
    if args.command == "status":
        for path in settings:
            print(f"{path}: {registration(path)}")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
