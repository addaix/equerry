"""Reading the desk: the items waiting for the principal, most pressing first, and one item by id.

The read half of the secretary's interface (addaix/equerry#4); the write half is
:mod:`equerry.verbs`. Whatever client talks to the principal (a chat connector, a voice
app, a terminal session) asks the same two questions here and answers with the same
verbs, so it never ranks or filters items its own way. How an answer is said (spoken
forms, what may be read aloud) is the client's: this module returns the items as data.

Listed: the items in a state a verb applies to (:data:`equerry.verbs.AWAITING`), so a
client never reads back an item it cannot answer. Ranking: severity, then band (what kind
of need), then the newest claim first; the id breaks ties, so the order is stable. An item
put off with ``later`` (see :func:`put_off`) is left out unless asked for. A time
with no offset is read as UTC.

>>> import tempfile
>>> from equerry.store import mk_desk
>>> from equerry.verbs import submit
>>> desk = mk_desk(tempfile.mkdtemp())
>>> ask = {'title': 'Merge the parser fix', 'ask': 'Approve the merge.', 'why_now': 'CI is green.',
...        'raised_by': 'session:release-bot'}
>>> low = submit(desk, {**ask, 'dedupe_key': 'a', 'severity': 'fyi'}, state='input-required', machine='m1')['item']
>>> high = submit(desk, {**ask, 'dedupe_key': 'b', 'severity': 'today'}, state='input-required', machine='m1')['item']
>>> [i['id'] for i in open_items(desk)] == [high['id'], low['id']]
True
>>> get_item(desk, low['id'])['severity']
'fyi'
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from datetime import datetime, timezone
from typing import Any

from equerry.store import Desk
from equerry.verbs import AWAITING, UNTIL_CHANGE

#: Orders from the Item schema, most pressing first.
SEVERITY_ORDER = ("interrupt", "today", "review", "fyi")
BAND_ORDER = ("decide", "deadline", "unblock", "reply", "review", "risk", "awareness")


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _moment(text: Any) -> datetime | None:
    try:
        moment = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    return _aware(moment)


def rank_key(item: Mapping[str, Any]) -> tuple[Any, ...]:
    """Severity, then band, then the newest claim first (``said.at``, else ``created``);
    the id breaks ties. Unknown severities, bands and times sort last."""

    def position(order: Sequence[str], value: Any) -> int:
        return order.index(value) if value in order else len(order)

    said_field = item.get("said")
    said = _moment((said_field.get("at") if isinstance(said_field, Mapping) else None) or item.get("created") or "")
    return (
        position(SEVERITY_ORDER, item.get("severity", "fyi")),
        position(BAND_ORDER, item.get("band", "awareness")),
        -said.timestamp() if said else float("inf"),
        str(item.get("id")),
    )


def put_off(item: Mapping[str, Any], *, now: datetime) -> bool:
    """Whether ``later`` still holds the item: its ``remind_at`` is ahead of ``now``, or the principal's latest
    answer put it off until it changes and it is still at the revision they saw."""
    last = item.get("last_response")
    if isinstance(last, Mapping) and last.get("until") == UNTIL_CHANGE and last.get("revision") == item.get("revision"):
        return True
    back_at = _moment(item.get("remind_at") or "")
    return back_at is not None and back_at > _aware(now)


def _readable(desk: Desk) -> Iterator[dict[str, Any]]:
    for key in desk.items:
        try:
            doc = desk.items[key]
        except (KeyError, ValueError, OSError):  # removed meanwhile, unreadable, not a file
            continue
        if isinstance(doc, dict):
            yield doc


def open_items(desk: Desk, *, now: datetime | None = None, include_later: bool = False,
               limit: int | None = None, states: frozenset[str] = AWAITING) -> list[dict[str, Any]]:
    """The items waiting for the principal (``states``), ranked by :func:`rank_key`; those
    put off with ``later`` only when ``include_later``. ``limit`` keeps the first N."""
    if limit is not None and limit < 0:
        raise ValueError(f"limit must be 0 or more, not {limit}")
    now = _aware(now or datetime.now(timezone.utc))
    items = [i for i in _readable(desk) if i.get("state") in states
             and (include_later or not put_off(i, now=now))]
    items.sort(key=rank_key)
    return items[:limit] if limit is not None else items


def expectations_due(desk: Desk, *, now: datetime | None = None) -> list[dict[str, Any]]:
    """The items whose expectation is due (``check_at`` reached) and has no outcome yet, whatever their state,
    the longest due first: what to compare with its result now. Each: ``{item, title, url, text, check_at, by,
    at}``. An item whose ``check_at`` cannot be read is listed too, at the end, so it is never silently lost."""
    now = _aware(now or datetime.now(timezone.utc))
    due = []
    for item in _readable(desk):
        expectation = item.get("expectation")
        if not isinstance(expectation, Mapping) or expectation.get("outcome"):
            continue
        check_at = _moment(expectation.get("check_at") or "")
        if check_at is not None and check_at > now:
            continue
        due.append(({"item": item.get("id"), "title": item.get("title"), "url": item.get("url"),
                     **{k: expectation.get(k) for k in ("text", "check_at", "by", "at")}},
                    check_at.timestamp() if check_at else float("inf")))
    due.sort(key=lambda pair: (pair[1], str(pair[0]["item"])))
    return [row for row, _ in due]


class UnreadableItem(ValueError):
    """The item's file exists but cannot be read as an item."""


def get_item(desk: Desk, item_id: str) -> dict[str, Any]:
    """One item by id, whatever its state: ``KeyError`` when there is none,
    :class:`UnreadableItem` when its file cannot be read."""
    try:
        doc = desk.items[item_id]
    except KeyError:
        raise KeyError(f"no item {item_id!r}") from None
    except (ValueError, OSError) as exc:
        raise UnreadableItem(f"the item {item_id!r} cannot be read ({type(exc).__name__})") from None
    if not isinstance(doc, dict):
        raise UnreadableItem(f"the item {item_id!r} is not an object")
    return doc
