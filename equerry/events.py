"""The desk's event log: append-only CloudEvents, one JSON line per change, one file per machine.

::

    <rootdir>/events/<machine>.jsonl                   the live file a machine appends to
    <rootdir>/events/<machine>.<YYYYmmddTHHMMSS>.jsonl  a retired file (rotation; read, never written)

Each machine writes only its own file, so machines never contend; a synced folder
gathers them. Appends go through :class:`dol.atomic.LockedAppender`: one ``O_APPEND``
write per event under a lock, and a torn last line is completed before the next append.

Reading loads the events it returns into memory (enough for a desk; a streaming merge
can replace it behind :meth:`EventLog.read`). It follows crowsnest's session log rules: oldest first, unparseable
lines skipped, and **no validation**: a reader skips event types and fields it does not
know, so a newer writer never breaks an older reader. Events with the same
``(source, id)`` are one event.

>>> import tempfile
>>> log = EventLog(tempfile.mkdtemp(), machine='m1')
>>> e = cloudevent('equerry.source.checked', {'source': 'adapter:x', 'ok': True},
...                source='/equerry/desk/m1', id='ev-1', time='2026-11-10T06:00:00Z')
>>> log.append(e); log.append(e)   # the same event twice
>>> [x['id'] for x in log.read()]
['ev-1']
"""

from __future__ import annotations

from typing import Any
import hashlib
import json
import os
import re
import socket
import uuid
from collections.abc import Iterable, Iterator, Mapping
from datetime import datetime, timezone
from pathlib import Path

from dol.atomic import LockedAppender

SPECVERSION = "1.0"
MACHINE_PATTERN = re.compile(r"^[a-z0-9-]+$")
_FILE = re.compile(r"^(?P<machine>[a-z0-9-]+)(?:\.(?P<stamp>\d{8}T\d{6}(?:-\d+)?))?\.jsonl$")


def utc_now() -> str:
    """The current time as an ISO 8601 UTC string with a ``Z``."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def machine_id(machine: str | None = None) -> str:
    """This machine's id: ``machine``, else ``$EQUERRY_MACHINE``, else the host name, as ``[a-z0-9-]+``.

    A name with nothing usable left (non-Latin letters only) becomes ``m-`` and a short
    hash of it. Set ``$EQUERRY_MACHINE`` on each machine to choose the names yourself:
    two host names that clean to the same id would write to one file.

    >>> machine_id('Mac-Studio.local'), machine_id('m1')
    ('mac-studio', 'm1')
    """
    raw = machine or os.environ.get("EQUERRY_MACHINE") or socket.gethostname()
    name = re.sub(r"[^a-z0-9-]+", "-", raw.split(".")[0].lower()).strip("-")  # a dot ends a machine id
    if not MACHINE_PATTERN.match(name):
        name = "m-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:8]
    return name


def cloudevent(
    type: str,
    data: Mapping[str, Any],
    *,
    source: str,
    subject: str | None = None,
    id: str | None = None,
    time: str | None = None,
) -> dict[str, Any]:
    """One CloudEvents 1.0 event in JSON form.

    ``id`` should be derived from the cause when the cause is idempotent (a response's
    key), so a replay is the same event; otherwise a random one is made.
    """
    event = {
        "specversion": SPECVERSION,
        "id": id or f"ev-{uuid.uuid4().hex}",
        "source": source,
        "type": type,
        "time": time or utc_now(),
        "datacontenttype": "application/json",
        "data": dict(data),
    }
    if subject is not None:
        event["subject"] = subject
    return event


class EventLog:
    """The events folder of one desk, written as one machine and read across all of them."""

    def __init__(self, rootdir: str | os.PathLike[str], *, machine: str | None = None):
        """Keep this machine's event file under ``rootdir`` (created if missing); ``machine`` names the machine (default: this one) and sets the event ``source``."""
        self.rootdir = Path(rootdir)
        self.rootdir.mkdir(parents=True, exist_ok=True)
        self.machine = machine_id(machine)
        self.source = f"/equerry/desk/{self.machine}"
        self._appender: LockedAppender | None = None

    @property
    def path(self) -> Path:
        """The file this machine appends to."""
        return self.rootdir / f"{self.machine}.jsonl"

    def append(self, event: Mapping[str, Any]) -> None:
        """Append one event as one line."""
        if self._appender is None:
            self._appender = LockedAppender(self.path, line_end=b"\n")
        line = json.dumps(event, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        self._appender.append(line.encode("utf-8") + b"\n")

    def extend(self, events: Iterable[Mapping[str, Any]]) -> None:
        """Append several events, in order."""
        for event in events:
            self.append(event)

    def files(self) -> list[Path]:
        """Every machine's files, live and retired, retired first within a machine."""
        found = [(m["machine"], m["stamp"] is None, m["stamp"] or "", p)
                 for p in self.rootdir.iterdir() if (m := _FILE.match(p.name))]
        return [p for *_, p in sorted(found)]

    def read(self, *, since: str | None = None, types: Iterable[str] | None = None) -> Iterator[dict[str, Any]]:
        """Every event, oldest first, once per ``(source, id)``; bad lines skipped.

        ``since``: only events whose ``time`` is at or after it (ISO 8601 strings in UTC
        compare as text). ``types``: only these event types.
        """
        wanted = set(types) if types is not None else None
        seen: set[tuple[Any, ...]] = set()
        events = []
        for path in self.files():
            stamp = _FILE.match(path.name)["stamp"]
            if since is not None and stamp and _stamp_time(stamp) < since:
                continue  # a file retired before `since` holds nothing after it
            for event in _records(path):
                key = (event.get("source"), event.get("id"))
                if key in seen:
                    continue
                seen.add(key)
                if wanted is not None and event.get("type") not in wanted:
                    continue
                if since is not None and str(event.get("time", "")) < since:
                    continue
                events.append(event)
        events.sort(key=lambda e: str(e.get("time", "")))  # stable: file order breaks ties
        return iter(events)

    def __iter__(self) -> Iterator[dict[str, Any]]:
        """Iterate over every event, as :meth:`read` does."""
        return self.read()

    def close(self) -> None:
        """Close this machine's file handle (reopened on the next append)."""
        if self._appender is not None:
            self._appender.close()
            self._appender = None


def _stamp_time(stamp: str) -> str:
    """A retired file's stamp (``YYYYmmddTHHMMSS``) as an ISO 8601 UTC time."""
    d, t = stamp.split("T")
    return f"{d[:4]}-{d[4:6]}-{d[6:8]}T{t[:2]}:{t[2:4]}:{t[4:6]}Z"


def _records(path: Path) -> Iterator[dict[str, Any]]:
    try:
        lines = path.read_bytes().splitlines()
    except FileNotFoundError:
        return
    for raw in lines:
        try:
            record = json.loads(raw)
        except ValueError:
            continue  # a torn or foreign line
        if isinstance(record, dict) and "id" in record and "type" in record:
            yield record
