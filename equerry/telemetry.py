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
from pathlib import Path
from statistics import median
from typing import Any

from equerry.events import EventLog
from equerry.store import Desk

#: An answer faster than this, after the item was shown, is counted as quick.
DFLT_QUICK_S = 10.0
#: How far a surface's clock may run behind the desk's before an answer's latency is unknown.
DFLT_SKEW_S = 120.0


def read_log(desk: Desk | str | Path) -> Iterator[dict[str, Any]]:
    """The events of a desk (or of the desk at a folder), oldest first, every machine's
    files; nothing when there is no events folder (reading never creates one)."""
    folder = Path(getattr(desk, "rootdir", desk)).expanduser() / "events"
    return EventLog(folder).read() if folder.is_dir() else iter(())


def _moment(text: Any) -> datetime | None:
    try:
        moment = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _revision(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def decisions(events: Iterable[Any], *, skew_s: float = DFLT_SKEW_S) -> list[dict[str, Any]]:
    """One row per response, once per idempotency key: ``item``, ``revision``, ``verb``,
    ``reason`` (a dismissal's, else ``None``), ``by``, ``surface``, ``action_class``, ``shown_at``, ``answered_at``, ``latency_s``.

    The clock starts at the latest moment that revision was put before the principal: the
    item entered ``input-required`` (at submission, or by a state change), a revision
    arrived while it was there, it woke, or a ``later`` it was given ran out (its
    ``remind_at``, unless another ``later`` replaced it before). An answer up to ``skew_s``
    before that moment (the answering surface's clock is not the writer's) counts as zero; with no such moment the latency is ``None``.
    The class is the gate's (``routed``), else the item's latest, a removal included.
    """
    events = [e for e in events if isinstance(e, Mapping) and isinstance(e.get("data"), Mapping)]
    state: dict[str, Any] = {}
    current: dict[str, int] = {}
    openings: dict[tuple[str, int], list[tuple[datetime, str]]] = {}
    reminders: dict[tuple[str, int], tuple[tuple[datetime, str], str]] = {}  # the opening the latest ``later`` set, its key
    classes: dict[str, str] = {}
    routed: dict[str, str] = {}

    def open_at(item: str, when: Any) -> None:
        moment = _moment(when)
        if item in current and moment is not None:
            openings.setdefault((item, current[item]), []).append((moment, str(when)))

    answered: set[str] = set()  # the ids of an answer's events: a replay writes them again, also under another machine
    for event in events:  # pass 1: when each revision was put before the principal, and the classes
        kind, data, when, subject = event.get("type"), event["data"], event.get("time"), _text(event.get("subject"))
        if kind in ("equerry.item.responded", "equerry.item.annotated") and (event_id := _text(event.get("id"))):
            if event_id in answered:
                continue
            answered.add(event_id)
        if kind == "equerry.item.submitted" and isinstance(data.get("item"), Mapping):
            item = data["item"]
            subject = _text(item.get("id")) or subject
            if subject is None:
                continue
            current[subject] = _revision(item.get("revision")) or 1
            state[subject] = item.get("state")
            if _text(item.get("action_class")):
                classes[subject] = item["action_class"]
            if state[subject] == "input-required":
                open_at(subject, when)
        elif subject is None:
            continue
        elif kind == "equerry.item.revised":
            current[subject] = _revision(data.get("revision")) or current.get(subject, 1)
            patch = data.get("patch")
            for op in patch if isinstance(patch, list) else ():  # a JSON Patch
                if isinstance(op, Mapping) and op.get("path") == "/action_class":
                    if op.get("op") == "remove":
                        classes.pop(subject, None)
                    elif op.get("op") in ("add", "replace") and _text(op.get("value")):
                        classes[subject] = op["value"]
            if state.get(subject) == "input-required":
                open_at(subject, when)
        elif kind == "equerry.item.state_changed":
            state[subject] = data.get("to")
            if data.get("to") == "input-required" and data.get("from") != "input-required":
                open_at(subject, when)
        elif kind == "equerry.item.woke":
            open_at(subject, when)
        elif kind == "equerry.item.responded" and data.get("verb") == "later" and _text(data.get("until")):
            at = (subject, current.get(subject, 1))
            said, (opening, key) = _moment(_text(data.get("at")) or when), reminders.get(at, (None, None))
            if opening and said and opening[0] > said and key != data.get("idempotency_key"):  # its own, logged first
                openings[at].remove(opening)  # hidden again before that date came
                del reminders[at]
        elif kind == "equerry.item.annotated" and data.get("field") == "remind_at" and _text(data.get("value")):
            open_at(subject, data["value"])  # the later runs out then: the item is back before the principal
            if subject in current and (moment := _moment(data["value"])) is not None:
                key = str(event.get("id") or "").partition("-")[2]  # ``later-<key>``
                reminders[subject, current[subject]] = (moment, data["value"]), key
        elif kind == "equerry.item.routed" and _text(data.get("action_class")):
            routed[subject] = data["action_class"]  # the gate's class wins over the raiser's

    rows: dict[str, dict[str, Any]] = {}
    for event in events:  # pass 2: the answers
        if event.get("type") != "equerry.item.responded":
            continue
        data = event["data"]
        item_id = _text(data.get("item")) or _text(event.get("subject"))
        revision = _revision(data.get("revision"))
        key = _text(data.get("idempotency_key")) or str(event.get("id"))
        if item_id is None or revision is None or key in rows:
            continue  # unreadable, or a replay written again under another machine's name
        answered_at = _text(data.get("at")) or _text(event.get("time"))
        end = _moment(answered_at)
        opened = openings.get((item_id, revision), [])
        before = [o for o in opened if (o[0] - end).total_seconds() <= skew_s] if end else opened  # no time: the latest
        start, shown_at = max(before) if before else (None, None)
        latency = max((end - start).total_seconds(), 0.0) if start and end else None
        rows[key] = {"item": item_id, "revision": revision, "verb": _text(data.get("verb")), "by": _text(data.get("by")),
                     "surface": _text(data.get("surface")), "action_class": routed.get(item_id) or classes.get(item_id),
                     "reason": (_text(data["args"].get("reason")) if _text(data.get("verb")) == "ignore" and isinstance(data.get("args"), Mapping) else None),
                     "shown_at": shown_at, "answered_at": answered_at, "latency_s": latency}
    epoch = datetime.min.replace(tzinfo=timezone.utc)
    return sorted(rows.values(), key=lambda r: _moment(r["answered_at"]) or epoch)  # stable: log order breaks ties


def _summary(rows: list[dict[str, Any]], quick_s: float, *, labelled: bool | None = None) -> dict[str, Any]:
    decided = [r for r in rows if r["verb"] != "later"]
    verbs = Counter(r["verb"] for r in decided)
    not_for_me = sum(1 for r in decided if r["verb"] == "ignore" and r.get("reason") == "not_for_me")
    latencies = [r["latency_s"] for r in decided if r["latency_s"] is not None]
    return {
        "answered": len(decided),
        "put_off": len(rows) - len(decided),
        "verbs": dict(verbs),
        "accept_rate": round(verbs["accept"] / len(decided), 3) if decided else None,
        "not_for_me": not_for_me,
        # Of the answers (not the items shown; a later decides nothing), the share that were for the principal.
        # None until some answer carries the label anywhere (``labelled``; a window with none in it is then a real
        # 100%): before a surface offers it, 1.0 would measure nothing.
        "precision": round(1 - not_for_me / len(decided), 3) if decided and (not_for_me or labelled) else None,
        "median_latency_s": median(latencies) if latencies else None,
        "quick_share": round(sum(x < quick_s for x in latencies) / len(latencies), 3) if latencies else None,
        "latency_unknown": len(decided) - len(latencies),
    }


def longest_accept_run(rows: Iterable[Mapping[str, Any]]) -> int:
    """The most consecutive ``accept`` answers, in the order they were given; a ``later``
    neither extends nor breaks a run (it decides nothing)."""
    best = run = 0
    for row in rows:
        if row.get("verb") == "later":
            continue
        run = run + 1 if row.get("verb") == "accept" else 0
        best = max(best, run)
    return best


def decision_stats(rows: Iterable[Mapping[str, Any]], *, quick_s: float = DFLT_QUICK_S,
                   by: str = "principal", since: str | None = None) -> dict[str, Any]:
    """The baseline over the answers given as ``by`` (the principal; an item's own
    ``owner`` answering under another name is not counted): overall, by action class and
    by surface, with the longest run of consecutive accepts. ``later`` is counted as
    ``put_off``, apart from the decisions. ``since`` keeps answers given at or after it
    (the log is still read whole, so an answer keeps the start of its clock)."""
    rows = list(rows)
    # Where the label exists, over all the rows (before ``since``): overall, and per class and surface, so a
    # surface that never offers it is not given a 100% that measures nothing.
    tagged = [r for r in rows if r.get("by") == by and r.get("verb") == "ignore" and r.get("reason") == "not_for_me"]
    labelled = {"all": bool(tagged), "by_class": {r.get("action_class") or "unclassified" for r in tagged},
                "by_surface": {r.get("surface") or "unknown" for r in tagged}}
    if since is not None:
        start = _moment(since)
        if start is None:
            raise ValueError(f"since: {since!r} is not an ISO time")
        rows = [r for r in rows if (moment := _moment(r.get("answered_at"))) is not None and moment >= start]
    mine = [r for r in rows if r.get("by") == by]
    groups: dict[str, dict[str, list[Any]]] = {"by_class": {}, "by_surface": {}}
    for row in mine:
        groups["by_class"].setdefault(row.get("action_class") or "unclassified", []).append(row)
        groups["by_surface"].setdefault(row.get("surface") or "unknown", []).append(row)
    return {
        **_summary(mine, quick_s, labelled=labelled["all"]),
        "quick_s": quick_s,
        "longest_accept_run": longest_accept_run(mine),
        "by_class": {k: _summary(v, quick_s, labelled=k in labelled["by_class"]) for k, v in sorted(groups["by_class"].items())},
        "by_surface": {k: _summary(v, quick_s, labelled=k in labelled["by_surface"]) for k, v in sorted(groups["by_surface"].items())},
        "by_others": len(rows) - len(mine),
    }
