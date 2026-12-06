"""Reading the desk: the open items, most pressing first, and one item by id.

The read half of the secretary's interface (addaix/equerry#4); the write half is
:mod:`equerry.verbs`. Whatever client talks to the principal (a chat connector, a voice
app, a terminal session) asks the same two questions here and answers with the same
verbs, so it never ranks or filters items its own way. How an answer is said (spoken
forms, what may be read aloud) is the client's: this module returns the items as data.

Ranking: severity, then band (what kind of need), then the newest claim first; the id
breaks ties, so the order is stable. An item put off with ``later`` (its ``remind_at``
still ahead) is left out unless asked for.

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

import json
from collections.abc import Iterator, Mapping, Sequence
from datetime import datetime, timezone
from typing import Any

from equerry.store import Desk
from equerry.verbs import TERMINAL

#: Orders from the Item schema, most pressing first.
SEVERITY_ORDER = ("interrupt", "today", "review", "fyi")
BAND_ORDER = ("decide", "deadline", "unblock", "reply", "review", "risk", "awareness")


def _moment(text: Any) -> datetime | None:
    try:
        moment = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def rank_key(item: Mapping[str, Any]) -> tuple:
    """Severity, then band, then the newest claim first (``said.at``, else ``created``);
    the id breaks ties. Unknown severities, bands and times sort last."""

    def position(order: Sequence[str], value: Any) -> int:
        return order.index(value) if value in order else len(order)

    said = _moment((item.get("said") or {}).get("at") or item.get("created") or "")
    return (
        position(SEVERITY_ORDER, item.get("severity", "fyi")),
        position(BAND_ORDER, item.get("band", "awareness")),
        -said.timestamp() if said else float("inf"),
        str(item.get("id")),
    )


def put_off(item: Mapping[str, Any], *, now: datetime) -> bool:
    """Whether ``later`` still holds the item: its ``remind_at`` is ahead of ``now``."""
    back_at = _moment(item.get("remind_at") or "")
    return back_at is not None and back_at > now


def _readable(desk: Desk) -> Iterator[dict]:
    for key in desk.items:
        try:
            yield desk.items[key]
        except (KeyError, ValueError):  # removed meanwhile, or a write caught half-way
            continue


def open_items(desk: Desk, *, now: datetime | None = None, include_later: bool = False,
               limit: int | None = None) -> list[dict]:
    """The items not in a terminal state, ranked by :func:`rank_key`; those put off with
    ``later`` only when ``include_later``. ``limit`` keeps the first N."""
    now = now or datetime.now(timezone.utc)
    items = [i for i in _readable(desk) if i.get("state") not in TERMINAL
             and (include_later or not put_off(i, now=now))]
    items.sort(key=rank_key)
    return items[:limit] if limit is not None else items


def get_item(desk: Desk, item_id: str) -> dict:
    """One item by id, whatever its state; ``KeyError`` naming the id when there is none."""
    try:
        return desk.items[item_id]
    except (KeyError, json.JSONDecodeError):
        raise KeyError(f"no item {item_id!r} on the desk at {desk.rootdir}") from None
