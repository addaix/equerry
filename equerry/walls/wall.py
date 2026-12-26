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
import stat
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
_SPLIT = re.compile(r"[\s\0;&|<>()`\"',=:@{}]+")
_SEPARATOR = re.compile(r"[;&|()<>]+")
_LINK = re.compile(r"\[([^\]\n]*)\]\(([^)\s]*)[^)\n]*\)")
_URL = re.compile(r"https?://[^\s)>\]\"'<|`]+")
_REPO = re.compile(r"[\w.-]+/[\w.-]+")
#: A name this short is replaced only where it stands alone.
SHORT_NAME = 3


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
    """``name`` when it is a regular expression that needs at least one letter, else the text
    itself, so that a name like ``C++ Corp`` is still hidden and never takes the wall down."""
    try:
        return re.escape(name) if re.compile(name).search("") else name
    except re.error:
        return re.escape(name)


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


def _home(path: str) -> str:
    """``path`` with a leading ``~`` replaced; left as it is when no user can have that name."""
    try:
        return os.path.expanduser(path)
    except ValueError:
        return path


def _place(path: str, base: str = "") -> str:
    """:func:`_real` for the words of a call: one that no file can have as its name is read as
    a path that does not exist."""
    path = os.path.join(base, _home(path))
    try:
        return os.path.realpath(path)
    except ValueError:
        path = path if os.path.isabs(path) else os.path.abspath(path)
        return _join(path, os.sep, {}) if os.sep == "/" else os.path.normpath(path)


def _as_written(path: str, base: str = "") -> str:
    """``path`` from ``base``, with each ``..`` taken off as text, before any link is followed."""
    return os.path.abspath(os.path.join(base, _home(path)))


def _readings(path: str, base: str) -> set[str]:
    """Where ``path`` may lead: the system follows a link before a ``..`` after it, and a tool
    that tidies its paths first does not."""
    return {_place(path, base), *([_place(_as_written(path, base))] if ".." in os.path.join(base, path) else [])}


def _fold(path: str) -> str:
    # macOS ignores case in file names, and may store an accent apart from its letter
    return unicodedata.normalize("NFC", path).casefold()


def _inside(path: str, folder: str) -> bool:
    return _any_inside([_fold(path)], folder)


def _any_inside(folded: Iterable[str], folder: str) -> bool:
    """Whether one of the paths, folded already, is ``folder`` or in it."""
    folder = _fold(folder)
    below = folder.rstrip(os.sep) + os.sep
    return any(path == folder or path.startswith(below) for path in folded)


def _expand(token: str, variables: Mapping[str, str]) -> str:
    if "$" not in token:
        return token
    for name, value in variables.items():
        token = re.sub(r"\$(?:%s\b|\{%s\})" % (name, name), lambda _m, v=value: v, token)
    return token


def _words(command: str, variables: Mapping[str, str]) -> Iterable[list[str]]:
    """The command cut two ways: as a shell reads it (a quoted path with a space is one word),
    and at every separator, which also sees into ``bash -c "..."`` and ``--file=...``."""
    lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        yield [_expand(w, variables) for w in lexer]
    except ValueError:  # an unbalanced quote, as in many heredocs
        pass
    yield [w for w in _SPLIT.split(_expand(command, variables)) if w]


#: What :func:`_join` found in one call: a path whose folder is real, to its real path and
#: whether anything can be below it.
Known = dict[str, tuple[str, bool]]


def _join(word: str, base: str, known: Known) -> str:
    """``_place(word, base)`` for an already real ``base``, asking the disk once for each part
    of a path (again for the parts of where a link leads), and not at all for what is below
    a folder that does not exist."""
    if os.sep != "/":
        return _place(word, base)
    word = _home(word)
    here, there = ("/", True) if word.startswith("/") else (base, True)
    for part in word.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            here, there = os.path.dirname(here), True
            continue
        here, there = _below(here, part, known) if there else (f"{here}/{part}", False)
    return here


def _below(folder: str, part: str, known: Known) -> tuple[str, bool]:
    """Where ``part`` of a real folder leads, and whether anything can be below it."""
    path = f"{folder.rstrip('/')}/{part}"
    if path not in known:
        try:
            link = stat.S_ISLNK(os.lstat(path).st_mode)
        except (OSError, ValueError):  # not there, or no name a file can have
            known[path] = (path, False)
        else:
            real = os.path.realpath(path) if link else path
            # still a link: of links that lead to each other, which open nothing
            known[path] = (real, not (link and os.path.islink(real)))
    return known[path]


#: How many parts that lead nowhere a :class:`_Trail` keeps by name; of more it keeps the number.
_GONE_MAX = 64


class _Trail:
    """The folder of a shell as it names it: the parts it came by, where ``..`` takes off the
    last one. A move costs the parts of its own word, however long the way is by then."""

    def __init__(self, path: str, known: Known):
        self.known = known
        self.real = [os.sep]  # the real folder each part led to; before the first, its own parents
        self.gone: list[str] = []  # the first part that leads nowhere, whole, and what follows it
        self.deeper = 0  # how many more there are
        self.move(path)

    @property
    def leads(self) -> str:
        """The real folder it is; of a way that is not there, its first ``_GONE_MAX`` parts."""
        return "/".join(self.gone) or self.real[-1]

    def move(self, word: str, *, links_first: bool = False) -> set[str]:
        """Follow ``cd word``; the real folders it may lead to. A shell follows the links before
        a ``..`` when it is told to (``cd -P``, ``links_first``), and when the way without them
        is not there: some look at its end only, some at each part of it."""
        before, word = self.leads, _home(word)
        if os.sep != "/":
            self.real = [_place(word, before)]
            return {self.leads}
        known_from = word.startswith("/") or not self.deeper  # `before` is the whole way
        other = _join(word, before, self.known) if known_from and (links_first or ".." in word) else ""
        other = other if other and os.path.isdir(other) else ""
        if not (links_first and other):
            self._follow(word)
        if other and (links_first or not os.path.isdir(self.leads)):
            self.real, self.gone, self.deeper = [other], [], 0
        return {self.leads, other or self.leads}

    def _follow(self, word: str) -> None:
        if word.startswith("/"):
            self.real, self.gone, self.deeper = [os.sep], [], 0
        for part in word.split("/"):
            if part in ("", "."):
                continue
            if part == "..":
                if self.deeper:
                    self.deeper -= 1
                elif self.gone:
                    self.gone.pop()
                elif len(self.real) > 1:
                    self.real.pop()
                else:  # a real path: its parent is the text before its last part
                    self.real = [os.path.dirname(self.real[0])]
            elif len(self.gone) >= _GONE_MAX:
                self.deeper += 1
            elif self.gone:
                self.gone.append(part)
            else:
                path, there = _below(self.real[-1], part, self.known)
                (self.real if there else self.gone).append(path)


def _walk(words: Sequence[str], cwd: str, known: Known) -> Iterable[str]:
    """Every path the words of a command could name, following ``cd`` and ``-C``.

    ``cd`` is followed two ways, as :func:`_readings` says: a shell takes ``..`` off the path it
    came by, and follows the links first with ``-P`` or when that path is not there.
    A word with a slash is also read from the starting folder: a ``cd`` in brackets, or one
    that fails, leaves the shell there.
    """
    start_written, followed = _as_written(cwd), _place(cwd)
    trail = _Trail(start_written, known)
    # the real folders the shell may be in: one, or up to three where the ways differ
    here = starts = {followed, trail.leads}
    if words[:1] not in (["cd"], ["pushd"]):
        yield from starts
    pointed: set[str] = set()  # the last folder given with -C, from which later words may start
    after = ""  # "cd" or "-C", when the next word is its folder
    links_first = False  # "cd -P"
    for word in words:
        if after == "cd" and _SEPARATOR.fullmatch(word):
            followed, after = _place("~"), ""
            here = {followed, *trail.move(_as_written("~"))}
        elif word in ("cd", "pushd"):
            after, links_first = "cd", False
        elif word == "-C":
            after = "-C"
        elif word.startswith("-"):
            links_first = {"P": True, "L": False}.get(re.sub("[^PL]", "", word)[-1:], links_first)  # the last one counts
            attached = word[2:]  # make -C/folder, clang -I/folder
            if "/" in attached and not word.startswith("--"):
                yield from (named := {_join(attached, base, known) for base in here})
                pointed = named if word.startswith("-C") else pointed
        elif after == "cd":
            followed = _join(word, followed, known)
            yield from (here := {followed, *trail.move(word, links_first=links_first)})
            if "/" in word:
                yield from (_join(word, base, known) for base in starts)
                yield _join(_as_written(word, start_written), os.sep, known)
            after = ""
        else:
            bases = here | pointed | (starts if "/" in word else set())
            yield from (_join(word, base, known) for base in bases)
            if after == "-C" and not word.isdigit():  # grep -C 3
                pointed = {_join(word, base, known) for base in here}
            after = ""


def _paths(call: Mapping, variables: Mapping[str, str]) -> set[str]:
    """Every path a call names, made absolute."""
    tool, args = str(call.get("tool_name") or ""), call.get("tool_input") or {}
    cwd = str(call.get("cwd") or os.getcwd())
    if tool in FILE_TOOLS:
        named = [_expand(str(args[key]), variables) for key in PATH_KEYS if args.get(key)]
        found = {path for name in named for path in _readings(name, cwd)}
        if tool in ("Grep", "Glob"):
            folder = os.path.join(cwd, _home(named[0])) if named else cwd
            within = args.get("pattern") if tool == "Glob" else args.get("glob")
            found |= {_place(folder)} | (_readings(_expand(str(within), variables), folder) if within else set())
        return found
    if tool in SHELL_TOOLS:
        known: Known = {}
        command = str(args.get("command") or "")
        # a shell drops a zero byte; the program that starts it may end the command there
        return {path for text in {command, command.replace("\0", "")}
                for words in _words(text, {"PWD": cwd, **variables}) for path in _walk(words, cwd, known)}
    named = [re.sub(r"^file://", "", t) for t in _texts(args) if "/" in t and "\n" not in t]
    named = [re.sub(r"^PP/", "$PP/", n) for n in named if "://" not in n]  # a connector's way to write $PP
    return {path for n in named for path in _readings(_expand(n, variables), cwd)}


def _nested(value: object) -> Iterable[object]:
    """``value`` and all that is in it, however deep."""
    left = [value]
    while left:
        value = left.pop()
        yield value
        if isinstance(value, Mapping):
            left.extend(value.values())
        elif isinstance(value, (list, tuple)):
            left.extend(value)


def _texts(value: object) -> Iterable[str]:
    return (item for item in _nested(value) if isinstance(item, str))


def _pairs(value: object) -> Iterable[str]:
    """``owner/name`` for each mapping that gives the two apart, as GitHub tools do."""
    return (f"{item['owner']}/{item['repo']}" for item in _nested(value)
            if isinstance(item, Mapping) and item.get("owner") and item.get("repo"))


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
    home = _place(started_in) if started_in else ""
    shut = [w for w in walls
            if session not in w.sessions and not any(home and _inside(home, f) for f in w.folders)]
    if not shut:
        return None
    paths = {*map(_fold, _paths(call, {"HOME": os.path.expanduser("~"), **(variables or {})}))}
    tool = str(call.get("tool_name") or "")
    texts = [] if tool in FILE_TOOLS else [t for f in (_texts, _pairs) for t in f(call.get("tool_input") or {})]
    for wall in shut:
        if any(_any_inside(paths, f) for f in wall.folders) or any(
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


def _hidden(wall: Wall) -> list[re.Pattern]:
    """What of a wall must not be read in a shared page. One expression each: joined, one
    could change what another means."""
    def alone(pattern: str) -> str:  # not inside a longer word; an underscore ends a word here
        return rf"(?<![^\W_])(?:{pattern})(?![^\W_])"

    def loose(name: str) -> str:
        words = [re.escape(w) for w in re.split(r"[\s_-]+", name) if w]
        if not words or not re.fullmatch(r"[\w\s-]+", name):
            return name
        pattern = r"(?:[\s_-]|%20)*".join(words)  # Jo Field, Jo-Field, jo_field, JoField
        return alone(pattern) if len(name) <= SHORT_NAME else pattern

    own = [*(r.split("/")[1] for r in wall.repos), *(os.path.basename(f) for f in wall.folders[:1])]
    names = [unicodedata.normalize("NFC", n) for n in wall.names if n]
    signs = [re.escape(n) for n in names if not re.fullmatch(r"[\w\s-]+", n)]  # as written: C++ Corp
    return [re.compile(p, re.IGNORECASE) for p in dict.fromkeys(
        [*map(re.escape, wall.repos), *map(loose, names), *signs, *(alone(loose(o)) for o in own if len(o) > SHORT_NAME)])]


def neutralise(text: str, walls: Sequence[Wall]) -> str:
    """``text`` with each wall's names, repositories and folder name replaced by its code name.

    A link whose address holds a name keeps its words and loses its address (a rewritten
    address would lead nowhere); a bare address that holds one is withheld. A name written in
    another way (without its accents, abbreviated) is found only when the wall lists it, and one
    of three letters or fewer only where it stands alone.
    """
    for wall in walls:
        hidden = _hidden(wall)

        def named(part: str, hidden=hidden) -> bool:
            return any(h.search(part) for h in hidden)

        if not hidden:
            continue
        text = unicodedata.normalize("NFC", text)
        text = _LINK.sub(lambda m: m[1] if named(m[2]) else m[0], text)
        text = _URL.sub(lambda m: f"(link withheld: {wall.code})" if named(m[0]) else m[0], text)
        for name in hidden:
            text = name.sub(lambda _m: wall.code, text)
    return text


# ------------------------------------------------------------------ install and switch


def _replace(path: Path, text: str) -> None:
    """Write ``text`` in one step, so no session reads half a file; the file keeps its mode."""
    path = path.resolve()
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(text)
        if path.exists():
            shutil.copymode(path, temporary)
        os.replace(temporary, path)
    except BaseException:
        os.unlink(temporary)
        raise


def _write_config(**changes) -> None:
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    _replace(path, json.dumps({**read_config(), **changes}, indent=2) + "\n")


def hook_command() -> str:
    here = shlex.quote(os.path.abspath(__file__))
    return f"if [ -f {here} ]; then /usr/bin/python3 {here} hook; else echo 'walls: the guard is missing' >&2; fi"


def _entries(doc: object) -> list[dict]:
    """The ``PreToolUse`` entries of a settings document, or ``ValueError`` for an odd shape."""
    hooks = doc.get("hooks", {}) if isinstance(doc, dict) else None
    entries = hooks.get("PreToolUse", []) if isinstance(hooks, dict) else None
    if not isinstance(entries, list) or not all(
            isinstance(e, dict) and isinstance(e.get("hooks", []), list)
            and all(isinstance(h, dict) for h in e.get("hooks", [])) for e in entries):
        raise ValueError("not the shape of a settings file")
    return entries


def _ours(hook: Mapping) -> bool:
    return "walls/wall.py" in str(hook.get("command"))


def _entry() -> dict:
    return {"matcher": MATCHER, "hooks": [{"type": "command", "command": hook_command(), "timeout": HOOK_TIMEOUT_S}]}


def register(settings: str | Path) -> str:
    """Put the hook in one settings file, once, keeping a dated copy: what was done, in words."""
    path = Path(settings).expanduser()
    doc = json.loads(path.read_text(encoding="utf-8"))
    entries = _entries(doc)
    present = [e for e in entries if any(map(_ours, e.get("hooks", [])))]
    if present == [_entry()]:
        return "already registered"
    kept = [e if e not in present else {**e, "hooks": [h for h in e["hooks"] if not _ours(h)]} for e in entries]
    doc.setdefault("hooks", {})["PreToolUse"] = [
        *(e for e, was in zip(kept, entries) if e.get("hooks") or was not in present), _entry()]
    text = json.dumps(doc, indent=2, ensure_ascii=False) + "\n"
    shutil.copy2(path, path.with_name(f"{path.name}.bak-walls-{time.strftime('%Y%m%dT%H%M%S')}"))
    _replace(path, text)
    return "now points to this copy" if present else "registered"


def registration(settings: str | Path) -> str:
    """Whether the hook in one settings file is there and would run, in words."""
    try:
        entries = _entries(json.loads(Path(settings).read_text(encoding="utf-8")))
        present = [(e.get("matcher"), str(h["command"])) for e in entries for h in e.get("hooks", []) if _ours(h)]
        scripts = [w for _, c in present for w in shlex.split(c) if w.endswith("walls/wall.py")]
    except (OSError, ValueError):
        return "cannot be read"
    if not present:
        return "not registered"
    if not all(map(os.path.isfile, scripts)):
        return "registered, but its file is gone: run install again"
    return "registered" if all(m == MATCHER for m, _ in present) else "registered for some tools only: run install again"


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
            except (OSError, ValueError) as exc:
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
