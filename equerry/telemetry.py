"""How the principal decides, read from the desk's event log: a baseline before any change.

Pilot 1 of addaix/equerry#20 ("baseline with no UI change"). Before decision cards,
policies or act-then-report change anything, measure what the log already records: how
long the principal takes to answer an item once it is shown, what they answer, by class
of action, and how long their runs of consecutive accepts get. A high acceptance rate
cannot tell good recommendations from unread ones; a short latency and a long run of
accepts are the first signs of approving without reading.

Read only, and from the log alone: nothing here writes, and nothing needs a client.
What a client would have to report (reading time, expansions of the detail layer) is
not here.

>>> import tempfile
>>> from equerry.store import mk_desk
>>> from equerry.verbs import respond, submit
>>> desk = mk_desk(tempfile.mkdtemp())
>>> item = submit(desk, {'dedupe_key': 'k', 'title': 't', 'ask': 'a', 'why_now': 'w', 'raised_by': 's',
...     'action_class': 'reversible'}, state='input-required', machine='m1', now='2026-12-06T09:00:00Z')['item']
>>> _ = respond(desk, {'item': item['id'], 'verb': 'accept', 'revision': 1, 'by': 'principal',
...     'surface': 'tap', 'at': '2026-12-06T09:00:04Z'}, machine='m1', now='2026-12-06T09:00:05Z')
>>> stats = decision_stats(decisions(read_log(desk)))
>>> stats['answered'], stats['by_class']['reversible']['accept_rate'], stats['by_class']['reversible']['median_latency_s']
(1, 1.0, 4.0)
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from datetime import datetime, timezone
from statistics import median
from typing import Any

from equerry.events import EventLog
from equerry.store import Desk

#: An answer faster than this, after the item was shown, is counted as quick.
DFLT_QUICK_S = 10.0


def read_log(desk: Desk, *, since: str | None = None) -> Iterator[dict]:
    """The desk's events, oldest first (every machine's files)."""
    return EventLog(desk.rootdir / "events").read(since=since)


def _moment(text: Any) -> datetime | None:
    try:
        moment = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _revision(value: Any) -> int:
    try:
        return int(value or 1)
    except (TypeError, ValueError):
        return 0  # matches no revision shown: the latency is then unknown


def decisions(events: Iterable[Mapping[str, Any]]) -> list[dict]:
    """One row per response: ``item``, ``revision``, ``verb``, ``by``, ``surface``,
    ``action_class`` (the gate's, else the item's, else ``None``), ``shown_at`` (when that
    revision reached the desk), ``answered_at`` and ``latency_s`` (``None`` when either
    time is unknown or the answer predates the revision)."""
    shown: dict[tuple[str, int], str] = {}
    classes: dict[str, str] = {}
    rows = []
    for event in events:
        if not isinstance(event, Mapping) or not isinstance(event.get("data") or {}, Mapping):
            continue  # the log is read without validation: skip what is not an event
        kind, data, subject = event.get("type"), event.get("data") or {}, event.get("subject")
        if kind == "equerry.item.submitted":
            item = data.get("item") or {}
            subject = item.get("id") or subject
            shown[(subject, _revision(item.get("revision")))] = event.get("time")
            if item.get("action_class"):
                classes[subject] = item["action_class"]
        elif kind == "equerry.item.revised" and data.get("revision"):
            shown[(subject, _revision(data["revision"]))] = event.get("time")
            for op in data.get("patch") or ():  # a JSON Patch
                if isinstance(op, Mapping) and op.get("path") == "/action_class" and op.get("op") in ("add", "replace"):
                    classes[subject] = op.get("value")
        elif kind == "equerry.item.routed" and data.get("action_class"):
            classes[subject] = data["action_class"]  # the gate's class wins over the raiser's
        elif kind == "equerry.item.responded":
            item_id = data.get("item") or subject
            revision = _revision(data.get("revision"))
            shown_at = shown.get((item_id, revision))
            answered_at = data.get("at") or event.get("time")
            start, end = _moment(shown_at), _moment(answered_at)
            latency = (end - start).total_seconds() if start and end and end >= start else None
            rows.append({"item": item_id, "revision": revision, "verb": data.get("verb"), "by": data.get("by"),
                         "surface": data.get("surface"), "action_class": classes.get(item_id),
                         "shown_at": shown_at, "answered_at": answered_at, "latency_s": latency})
    rows.sort(key=lambda r: str(r["answered_at"] or ""))
    return rows


def _summary(rows: list[dict], quick_s: float) -> dict:
    verbs = Counter(r["verb"] for r in rows)
    latencies = [r["latency_s"] for r in rows if r["latency_s"] is not None]
    return {
        "answered": len(rows),
        "verbs": dict(verbs),
        "accept_rate": round(verbs["accept"] / len(rows), 3) if rows else None,
        "median_latency_s": median(latencies) if latencies else None,
        "quick_share": round(sum(x < quick_s for x in latencies) / len(latencies), 3) if latencies else None,
    }


def longest_accept_run(rows: Iterable[Mapping[str, Any]]) -> int:
    """The most consecutive ``accept`` answers, in the order they were given."""
    best = run = 0
    for row in rows:
        run = run + 1 if row.get("verb") == "accept" else 0
        best = max(best, run)
    return best


def decision_stats(rows: Iterable[Mapping[str, Any]], *, quick_s: float = DFLT_QUICK_S,
                   by: str = "principal") -> dict:
    """The baseline over the principal's answers (``by``): overall, by action class and by
    surface, with the longest run of consecutive accepts. Answers by others are counted
    apart, never mixed in."""
    rows = list(rows)
    mine = [r for r in rows if r.get("by") == by]
    groups: dict[str, dict[str, list]] = {"by_class": {}, "by_surface": {}}
    for row in mine:
        groups["by_class"].setdefault(row.get("action_class") or "unclassified", []).append(row)
        groups["by_surface"].setdefault(row.get("surface") or "unknown", []).append(row)
    return {
        **_summary(mine, quick_s),
        "quick_s": quick_s,
        "longest_accept_run": longest_accept_run(mine),
        "by_class": {k: _summary(v, quick_s) for k, v in sorted(groups["by_class"].items())},
        "by_surface": {k: _summary(v, quick_s) for k, v in sorted(groups["by_surface"].items())},
        "by_others": len(rows) - len(mine),
    }
