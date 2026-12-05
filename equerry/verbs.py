"""Submitting items and answering them: the desk's write path.

- :func:`submit` (writer of record) creates an item, or merges a submission into the
  open item with the same ``dedupe_key``, bumping ``revision`` only when something the
  principal would have to decide again changed.
- :func:`record` (any machine) writes a response create-once under its idempotency key.
- :func:`apply` (writer of record) applies recorded responses to their items, or refuses
  them, and logs either as events.
- :func:`respond` is ``record`` then ``apply``, for the writer of record.

Every refusal is an ``equerry.item.refused`` event and changes nothing else. Item writes
are compare-and-set: a concurrent change is re-read and re-checked, never overwritten,
and never surfaced to the caller as a conflict.

>>> import tempfile
>>> from equerry.store import mk_desk
>>> desk = mk_desk(tempfile.mkdtemp())
>>> item = submit(desk, {'dedupe_key': 'https://example.com/acme/widget/pull/42',
...     'title': 'Merge the parser fix', 'ask': 'Approve the merge.', 'why_now': 'CI is green.',
...     'raised_by': 'session:release-bot'}, state='input-required', machine='m1')['item']
>>> inv = {'item': item['id'], 'verb': 'accept', 'revision': 1, 'by': 'principal', 'surface': 'tap'}
>>> [e['type'] for e in respond(desk, inv, machine='m1')['events']]
['equerry.item.responded', 'equerry.item.state_changed']
>>> desk.items[item['id']]['state']
'completed'
>>> respond(desk, inv, machine='m1')['events']   # the same answer again: already applied
[]
>>> stale = dict(inv, verb='ignore')
>>> respond(desk, stale, machine='m1')['events'][0]['data']['reason']
'terminal_state'
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping

from equerry.contract import validate
from equerry.events import EventLog, cloudevent, utc_now
from equerry.store import Desk, WriteConflict

PRINCIPAL_SURFACES = frozenset({"tap", "push_action", "voice", "terminal"})
TERMINAL = frozenset({"completed", "failed", "canceled", "rejected"})
DECISION_FIELDS = ("ask", "decision", "action_request", "action_class")
STORE_FIELDS = ("id", "revision", "state", "created", "updated", "last_response", "attention")
SUBMIT_STATES = ("submitted", "input-required")
APPLIED = "apply"  # the watermark of apply()
MAX_TRIES = 5


def idempotency_key(item: str, revision: int, verb: str, args=None, text=None, until=None) -> str:
    """The key a response is recorded under: the same answer to the same revision, the same key."""
    payload = json.dumps([item, revision, verb, args or {}, text or "", until or ""],
                         sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


def new_item_id() -> str:
    """An id for an item with no natural one: ``itm-`` and 26 hex digits."""
    return "itm-" + os.urandom(13).hex()


def _log(desk: Desk, machine: str | None) -> EventLog:
    return EventLog(desk.rootdir / "events", machine=machine)


def _open_items_by_key(desk: Desk, dedupe_key: str):
    for item_id in desk.items:
        try:
            item, version = desk.items.get_versioned(item_id)
        except KeyError:
            continue
        if item.get("dedupe_key") == dedupe_key and item.get("state") not in TERMINAL:
            yield item, version


def submit(
    desk: Desk,
    item: Mapping,
    *,
    state: str = "submitted",
    machine: str | None = None,
    now: str | None = None,
) -> dict:
    """Create ``item`` on the desk, or merge it into the open item with its ``dedupe_key``.

    The raiser's fields are kept; the store writes ``id`` (unless given), ``revision``,
    ``state``, ``created`` and ``updated``. ``state`` is ``submitted`` (for the gate) or
    ``input-required`` (an adapter whose source already asks the principal). A merge
    that changes nothing decision-relevant changes nothing; otherwise the revision goes
    up and an ``equerry.item.revised`` event records the change.

    Returns ``{'item', 'created', 'revised', 'events'}``.
    """
    if state not in SUBMIT_STATES:
        raise ValueError(f"submit takes state {SUBMIT_STATES}, not {state!r}")
    now = now or utc_now()
    log = _log(desk, machine)
    fields = {k: v for k, v in item.items() if k not in STORE_FIELDS or k == "id"}
    for _ in range(MAX_TRIES):
        existing = next(_open_items_by_key(desk, fields.get("dedupe_key", "")), None)
        if existing is None:
            new = {**fields, "id": fields.get("id") or new_item_id(), "revision": 1,
                   "state": state, "created": now, "updated": now}
            validate(new, "Item")
            try:
                desk.items.put(new["id"], new, if_none_match=True)
            except WriteConflict:
                continue
            events = [
                cloudevent("equerry.item.submitted", {"item": new}, source=log.source, subject=new["id"], time=now),
                cloudevent("equerry.item.state_changed", {"from": None, "to": state, "cause": "submit",
                           "by": new["raised_by"]}, source=log.source, subject=new["id"], time=now),
            ]
            log.extend(events)
            return {"item": new, "created": True, "revised": False, "events": events}
        current, version = existing
        changed = [k for k in DECISION_FIELDS if fields.get(k) != current.get(k)]
        if not changed:
            return {"item": current, "created": False, "revised": False, "events": []}
        merged = {**current, **{k: v for k, v in fields.items() if k != "id"},
                  "revision": current["revision"] + 1, "updated": now}
        validate(merged, "Item")
        try:
            desk.items.put(current["id"], merged, if_match=version)
        except WriteConflict:
            continue
        patch = [{"op": "replace" if k in current else "add", "path": f"/{k}", "value": merged.get(k)}
                 for k in changed]
        event = cloudevent("equerry.item.revised", {"revision": merged["revision"], "patch": patch,
                           "by": merged["raised_by"]}, source=log.source, subject=current["id"], time=now)
        log.append(event)
        return {"item": merged, "created": False, "revised": True, "events": [event]}
    raise RuntimeError(f"submit of {fields.get('dedupe_key')!r} kept conflicting")


def record(desk: Desk, invocation: Mapping) -> dict:
    """Record a response from a principal surface, create-once, on any machine.

    The idempotency key is computed when missing. An identical retry is a no-op; a
    different body under the same key raises :class:`equerry.store.KeyConflict`.
    Returns ``{'key', 'created', 'invocation'}``.
    """
    inv = dict(invocation)
    inv.setdefault("idempotency_key", idempotency_key(
        inv.get("item", ""), inv.get("revision", 0), inv.get("verb", ""),
        inv.get("args"), inv.get("text"), inv.get("until")))
    validate(inv, "VerbInvocation")
    created = desk.responses.add(inv["idempotency_key"], inv)
    return {"key": inv["idempotency_key"], "created": created, "invocation": inv}


def _refusal(item: Mapping | None, inv: Mapping) -> tuple[str, str] | None:
    if item is None:
        return "not_allowed", "no such item"
    if item["state"] in TERMINAL:
        return "terminal_state", item["state"]
    if inv["surface"] not in PRINCIPAL_SURFACES:
        return "not_principal_surface", inv["surface"]
    if inv["by"] not in {"principal", item.get("owner", "principal")}:
        return "not_allowed", f"{inv['by']} does not hold the decision"
    if inv["verb"] not in item.get("allowed_responses", ["accept", "edit", "respond", "ignore", "later"]):
        return "not_allowed", f"{inv['verb']} is not allowed on this item"
    if item["state"] != "input-required":
        return "not_allowed", f"the item is {item['state']}"
    if inv["revision"] != item["revision"]:
        return "stale_revision", f"answered revision {inv['revision']}, the item is at {item['revision']}"
    return None


def _next_state(item: Mapping, verb: str) -> str:
    if verb == "later":
        return item["state"]
    if verb == "ignore":
        return "rejected"
    if verb == "accept" and not item.get("action_request"):
        return "completed"
    return "working"


def _apply_one(desk: Desk, inv: Mapping, log: EventLog, now: str) -> list[dict]:
    key, subject = inv["idempotency_key"], inv["item"]
    for _ in range(MAX_TRIES):
        try:
            item, version = desk.items.get_versioned(subject)
        except KeyError:
            item, version = None, None
        refusal = _refusal(item, inv)
        if refusal:
            reason, detail = refusal
            return [cloudevent("equerry.item.refused", {
                "reason": reason, "verb": inv["verb"], "idempotency_key": key, "by": inv["by"],
                "surface": inv["surface"], "detail": detail}, source=log.source, subject=subject,
                id=f"refused-{key}", time=now)]
        to = _next_state(item, inv["verb"])
        new = {**item, "state": to, "updated": now, "last_response": {
            "type": inv["verb"], "by": inv["by"], "at": inv.get("at", now),
            "surface": inv["surface"], "revision": inv["revision"]}}
        if inv["verb"] == "later" and inv.get("until") and inv["until"] != "on_change":
            new["remind_at"] = inv["until"]
        try:
            desk.items.put(subject, new, if_match=version)
        except WriteConflict:
            continue
        events = [cloudevent("equerry.item.responded", inv, source=log.source, subject=subject,
                             id=f"resp-{key}", time=now)]
        if to != item["state"]:
            events.append(cloudevent("equerry.item.state_changed", {
                "from": item["state"], "to": to, "cause": "verb", "by": inv["by"]},
                source=log.source, subject=subject, id=f"state-{key}", time=now))
        if "remind_at" in new and new.get("remind_at") != item.get("remind_at"):
            events.append(cloudevent("equerry.item.annotated", {
                "field": "remind_at", "value": new["remind_at"], "by": inv["by"]},
                source=log.source, subject=subject, id=f"later-{key}", time=now))
        return events
    raise RuntimeError(f"response {key} kept conflicting on {subject!r}")


def apply(desk: Desk, *, machine: str | None = None, now: str | None = None) -> dict:
    """Apply every recorded response not yet applied, oldest first; on the writer of record.

    Returns ``{'applied': [keys], 'events': [...]}``.
    """
    now = now or utc_now()
    log = _log(desk, machine)
    done = set(desk.watermarks.get(APPLIED, {}).get("applied", []))
    pending = sorted(
        (inv for key in desk.responses if key not in done and (inv := desk.responses[key])),
        key=lambda inv: (inv.get("at", ""), inv["idempotency_key"]),
    )
    applied, events = [], []
    for inv in pending:
        new_events = _apply_one(desk, inv, log, now)
        log.extend(new_events)
        events += new_events
        applied.append(inv["idempotency_key"])
        desk.watermarks[APPLIED] = {"applied": sorted(done | set(applied)), "at": now}
    return {"applied": applied, "events": events}


def respond(desk: Desk, invocation: Mapping, *, machine: str | None = None, now: str | None = None) -> dict:
    """Record a response and apply what is pending: the writer of record's one call.

    Returns ``{'key', 'created', 'events'}``: the events this response caused (none when
    it was already applied).
    """
    rec = record(desk, invocation)
    result = apply(desk, machine=machine, now=now)
    mine = [e for e in result["events"] if e["id"].endswith(rec["key"])]
    return {"key": rec["key"], "created": rec["created"], "events": mine}


__all__ = ["submit", "record", "apply", "respond", "idempotency_key", "PRINCIPAL_SURFACES"]
