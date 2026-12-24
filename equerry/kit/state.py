"""Where the kit keeps things, and its two records: ``state.json`` and the ledger.

Everything is derived from one ``home`` root (default ``Path.home()``), so a test points the
whole kit at a temporary folder. Layout under ``home``::

    .claude/                                  the agent home (skills, hooks, settings.json, CLAUDE.md)
    .local/share/equerry-kit/
        bin/update                            the bootstrap
        sources/<source>/generations/N/       tool-owned files of release N
        sources/<source>/current, last-good   links to generations
        state.json                            what is true of this machine
        ledger.jsonl                          one line per action; home-relative paths only; the last
                                              LEDGER_ENTRIES lines of the last LEDGER_DAYS days
        trash/                                what pruning and accepting move aside; never deleted

The ledger never holds file contents or excerpts of a person's edits.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from ._atomic import atomic_write, file_lock

SOURCE = "equerry"
CLAUDE_REL = ".claude"
DATA_REL = ".local/share/equerry-kit"
STATE_SCHEMA = 2
DEFAULT_URL = "https://github.com/addaix/equerry"
#: The branch or tag an install follows unless told otherwise. ``main``, until there are signed releases for a ref to name.
DEFAULT_REF = "main"
#: The default that a state of schema 1 saved, a ref DEFAULT_URL did not have: such a state follows DEFAULT_REF.
SCHEMA_1_REF = "stable"
KEEP_GENERATIONS = 3
ONE_DAY_S = 24 * 3600
#: What the ledger keeps: a line goes when it is beyond either.
LEDGER_ENTRIES = 1000
LEDGER_DAYS = 365
SAFE_TEXT_LIMIT = 80
NOTICE_LIMIT = 400
_UNSAFE_TEXT = re.compile(r"[^A-Za-z0-9 ._:+()/@=-]")


@dataclass(frozen=True)
class Layout:
    """Every path the kit touches, derived from ``home`` and the source name."""

    home: Path
    source: str = SOURCE

    @property
    def claude_dir(self) -> Path:
        return self.home / CLAUDE_REL

    @property
    def data_dir(self) -> Path:
        return self.home / DATA_REL

    @property
    def source_dir(self) -> Path:
        return self.data_dir / "sources" / self.source

    @property
    def generations_dir(self) -> Path:
        return self.source_dir / "generations"

    @property
    def current(self) -> Path:
        return self.source_dir / "current"

    @property
    def last_good(self) -> Path:
        return self.source_dir / "last-good"

    @property
    def state_file(self) -> Path:
        return self.data_dir / "state.json"

    @property
    def ledger_file(self) -> Path:
        return self.data_dir / "ledger.jsonl"

    @property
    def trash_dir(self) -> Path:
        return self.data_dir / "trash"

    @property
    def bootstrap(self) -> Path:
        return self.data_dir / "bin" / "update"

    @property
    def lock_file(self) -> Path:
        return self.data_dir / "update"

    @property
    def signers_file(self) -> Path:
        return self.data_dir / "allowed_signers"

    @property
    def notice_file(self) -> Path:
        return self.data_dir / "notice"

    @property
    def worker_lock(self) -> Path:
        return self.data_dir / "worker.lock"

    @property
    def settings_file(self) -> Path:
        return self.claude_dir / "settings.json"

    @property
    def claude_md(self) -> Path:
        return self.claude_dir / "CLAUDE.md"

    def generation(self, number: int) -> Path:
        return self.generations_dir / str(number)


def layout(home: str | Path | None = None, *, source: str = SOURCE) -> Layout:
    """The :class:`Layout` for ``home`` (default ``Path.home()``)."""
    return Layout(Path(home) if home is not None else Path.home(), source)


def home_relative(lay: Layout, path: str | Path) -> str:
    """``path`` relative to the home root, so a ledger line never names the user or the machine."""
    try:
        return str(Path(path).relative_to(lay.home))
    except ValueError:
        return Path(path).name


# --- state.json -------------------------------------------------------------------------------

def default_state() -> dict:
    """A fresh state: nothing accepted, nothing held, not paused, not uninstalled."""
    return {"schema": STATE_SCHEMA, "paused": False, "uninstalled": False, "accepted": None, "accepted_widenings": [],
            "regions": {}, "entries": {}, "held": [], "declined": [], "channel": DEFAULT_REF, "source_url": None, "signer": None,
            "block_mode": "import", "kit_code_verified": []}


class DamagedState(Exception):
    """``state.json`` cannot be read as the kit's state; the message names the file and what to do."""

    def __init__(self, lay: Layout, what: str):
        super().__init__(f"{home_relative(lay, lay.state_file)} is damaged ({what}), so updates are paused. Put a good copy back, "
                         "or move the file away and run `equerry kit adopt`.")


def _saved_state(lay: Layout) -> dict | None:
    """What ``state.json`` holds, ``None`` when there is no such file. One that is not the kit's state (cut
    short, not an object, a list or a flag of another type) raises :class:`DamagedState`."""
    try:
        saved = json.loads(lay.state_file.read_bytes())
    except FileNotFoundError:
        return None
    except (ValueError, RecursionError):
        what = "it is not JSON"
    except OSError:
        what = "it cannot be read"
    else:
        if not isinstance(saved, dict):
            what = "it is not an object"
        else:
            wrong = [k for k, v in default_state().items() if isinstance(v, (bool, list, dict)) and not isinstance(saved.get(k, v), type(v))]
            if not wrong:
                return saved
            what = f"`{wrong[0]}` is of another type"
    raise DamagedState(lay, what)


def load_state(lay: Layout) -> dict:
    """Read ``state.json`` (the defaults when it does not exist); a damaged one raises :class:`DamagedState`."""
    saved = _saved_state(lay)
    if saved is None:
        return default_state()
    state = {**default_state(), **saved}
    try:
        schema = max(int(saved.get("schema")), 1)
    except (TypeError, ValueError, OverflowError):  # none, or damaged by hand: the first
        schema = 1
    from_default = str(state["source_url"] or DEFAULT_URL).rstrip("/").removesuffix(".git") == DEFAULT_URL
    if not state["channel"] or (schema == 1 and state["channel"] == SCHEMA_1_REF and from_default):
        state["channel"] = DEFAULT_REF
    state["schema"] = max(schema, STATE_SCHEMA)
    return state


def save_state(lay: Layout, state: dict) -> None:
    """Write ``state.json`` atomically."""
    lay.data_dir.mkdir(parents=True, exist_ok=True)
    atomic_write(lay.state_file, (json.dumps(state, indent=2, sort_keys=True) + "\n").encode())


def edit_state(lay: Layout, change) -> dict:
    """Apply ``change(state)`` (mutating) under the kit's lock and save; returns the new state."""
    lay.data_dir.mkdir(parents=True, exist_ok=True)
    with file_lock(lay.lock_file):
        state = load_state(lay)
        change(state)
        save_state(lay, state)
    return state


# --- ledger -----------------------------------------------------------------------------------

def log(lay: Layout, action: str, **detail) -> dict:
    """Append one ledger line ``{ts, action, ...detail}``; paths in ``detail`` become home-relative.
    When that takes the ledger over its cap (:data:`LEDGER_ENTRIES`, :data:`LEDGER_DAYS`), it is
    rewritten atomically without the oldest lines."""
    clean = {k: (home_relative(lay, v) if isinstance(v, Path) else v) for k, v in detail.items()}
    line = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "action": action, **clean}
    lay.data_dir.mkdir(parents=True, exist_ok=True)
    with file_lock(lay.ledger_file) as held:
        _append_line(lay.ledger_file, json.dumps(line, sort_keys=True))
        if not held:  # where nothing can be locked, a rewrite could lose another writer's line
            return line
        with contextlib.suppress(OSError):  # the line is written; the next one trims
            rows = lay.ledger_file.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
            kept = _within_cap(rows, now=time.time())
            if len(kept) < len(rows):
                atomic_write(lay.ledger_file, "".join(kept).encode())
    return line


def _append_line(path: Path, line: str) -> None:
    """Append ``line``, on a line of its own when the last one was cut short."""
    with open(path, "ab+") as handle:
        if handle.seek(0, os.SEEK_END):
            handle.seek(-1, os.SEEK_END)
            line = line if handle.read(1) == b"\n" else "\n" + line
        handle.write((line + "\n").encode())


def _written_at(row: str) -> float | None:
    """When a ledger line was written (seconds), or ``None`` when it does not say."""
    try:
        return datetime.strptime(json.loads(row)["ts"], "%Y-%m-%dT%H:%M:%S%z").timestamp()
    except (ValueError, KeyError, TypeError, RecursionError):
        return None


def _within_cap(rows: list[str], *, now: float) -> list[str]:
    """The last lines of the ledger that are within its cap: from the first one of the last days
    on, whatever a wrong clock wrote after it. The newest always stays."""
    rows = rows[-LEDGER_ENTRIES:]
    times = [_written_at(row) for row in rows]
    since = _counted_from([at for at in times if at is not None], now=now) - LEDGER_DAYS * ONE_DAY_S
    recent = (i for i, at in enumerate(times) if at is not None and at >= since)
    return rows[next(recent, len(rows) - 1):]


def _counted_from(times: list[float], *, now: float) -> float:
    """The time the ledger's last days are counted back from: ``now``, or the last line before a jump of
    all those days, which is a clock that is ahead (or a long pause): a jump ages no line before it."""
    after = now
    for at in reversed(times):
        if after - at >= LEDGER_DAYS * ONE_DAY_S:
            return at
        if at < now - LEDGER_DAYS * ONE_DAY_S:
            break
        after = at
    return now


def read_ledger(lay: Layout) -> list[dict]:
    """Every ledger line that reads as one, oldest first (a line cut short does not)."""
    try:
        text = lay.ledger_file.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return []
    lines = []
    for row in text.splitlines():
        with contextlib.suppress(ValueError, RecursionError):
            lines.append(json.loads(row))
    return [line for line in lines if isinstance(line, dict) and {"ts", "action"} <= line.keys()]


def safe_text(value, *, limit: int = SAFE_TEXT_LIMIT) -> str:
    """``value`` as text that is safe to show: a strict character set and a length cap.

    Anything that came out of a manifest (versions, capability names) goes through this before it
    reaches a notice or the terminal.

    >>> safe_text('1.0.1 <b>x</b>')
    '1.0.1 ?b?x?/b?'
    """
    return _UNSAFE_TEXT.sub("?", str(value))[:limit]


def notify(lay: Layout, message: str) -> None:
    """Leave one line for the person (the bootstrap shows it at the next session start, to the
    person only). Callers pass manifest-derived pieces through :func:`safe_text`; the line is capped
    and stripped of anything but printable ASCII here too."""
    lay.data_dir.mkdir(parents=True, exist_ok=True)
    line = re.sub(r"[^\x20-\x7e]", "?", message)[:NOTICE_LIMIT]
    with open(lay.notice_file, "a", encoding="utf-8") as handle:
        handle.write(line + "\n")


# --- generations ------------------------------------------------------------------------------

def generation_numbers(lay: Layout) -> list[int]:
    """The generation numbers on disk, ascending."""
    if not lay.generations_dir.is_dir():
        return []
    return sorted(int(p.name) for p in lay.generations_dir.iterdir() if p.name.isdigit())


def link_generation(link: Path) -> int | None:
    """The generation number ``link`` (``current`` or ``last-good``) points at, if any."""
    try:
        target = Path(os.readlink(link))
    except OSError:
        return None
    return int(target.name) if target.name.isdigit() else None
