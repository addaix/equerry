"""Submitting items and answering them: the desk's write path.

- :func:`submit` (writer of record) creates an item, or merges a submission into the
  open item with the same ``dedupe_key``, bumping ``revision`` only when something the
  principal would have to decide again changed.
- :func:`record` (any machine) writes a response create-once under its idempotency key.
- :func:`apply` (writer of record) applies recorded responses to their items, or refuses
  them, and logs either as events.
- :func:`respond` is ``record`` then ``apply``, for the writer of record.

Every refusal is an ``equerry.item.refused`` event and changes nothing else. On the
writer of record, ``submit`` and ``apply`` run under one desk lock (``writer.lock``), and
item writes are compare-and-set besides: a change made by a writer that does not take the
lock is re-read and re-checked, never overwritten.

Crash safety: ``apply`` writes the item (compare-and-set), then the response's events
(ids derived from its key, so a replay deduplicates on reading), then the
``applied/<key>`` marker. An item whose ``last_response.key`` is the key was applied: a
replay rebuilds the same events from ``last_response`` and writes them again. ``submit``
writes the ``dedupe/`` entry, then the item, then its events (ids derived from the item
id and revision); a crash between the item and its events loses those events, the one
window left. An expectation is attached the other way round: its ``expect-<key>`` event,
then the item, so the event may be logged for an attachment that a crash or a later answer
prevented (it records what the principal stated; the item says what is attached).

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

from typing import Any
import hashlib
import json
import os
import time
from collections.abc import Callable, Iterator, Mapping
from datetime import datetime, timezone

from dol.atomic import file_lock

from equerry.consent import ACTING_RESPONSES, FROM_DESK, GATE_FIELDS, GATE_FILE, GateArg, ConsentError, Gate, default_responses, desk_gate
from equerry.consent import bound as consent_bound
from equerry.consent import TEAM_LABEL, act_refusal, binding, team_labels
from equerry.consent import routed_data as consent_routed_data
from equerry.consent import actions as consent_actions
from equerry.consent import MAX_OPTION_ACTIONS, handed_action, option_actions, option_id, options_bound, options_named
from equerry.contract import ValidationError, errors, validate
from equerry.events import EventLog, cloudevent, machine_id, utc_now
from equerry.store import CreateOnceFiles, Desk, KeyConflict, WriteConflict, canonical, file_name

PRINCIPAL_SURFACES = frozenset({"tap", "push_action", "voice", "terminal"})
TERMINAL = frozenset({"completed", "failed", "canceled", "rejected"})
#: The states in which an item waits for the principal's answer: the only ones a verb applies to.
AWAITING = frozenset({"input-required"})
UNTIL_CHANGE = "on_change"  # a ``later`` with this ``until`` holds the item until its next revision
DECISION_FIELDS = ("ask", "decision", "action_request", "action_class")
EXPECTATIONS = "expectations"  # create-once, beside responses/: what the principal expects of a decision, by its key
#: Create-once, written by the writer of record: the expectations that can never be attached again (attached, or their
#: response is not, and never again will be, its item's latest decision), so ``apply`` reads only the others.
EXPECTATIONS_SETTLED = "expectations-settled"
#: Create-once, written by the writer of record: the expectations whose item fails the ``Item`` schema, each refused
#: (logged) once; they are tried again on every ``apply``, in case the item is mended.
EXPECTATIONS_REFUSED = "expectations-refused"
UNREADABLE_GRACE_S = 3600  # a response file unreadable for longer than this is refused, not awaited
STORE_FIELDS = ("id", "revision", "state", "created", "updated", "last_response", "attention", "expectation")
PRINCIPAL_FIELDS = ("remind_at",)  # the principal's later sets it; a raiser's value counts on creation and revision
#: Why a dismissal: ``ignore`` with ``args: {reason}``. ``not_for_me`` says the item should never have been
#: put before the principal, which is what the brief's needs-you precision counts (a plain dismissal does not).
IGNORE_REASONS = ("not_for_me",)
ANSWER_FIELDS = ("item", "revision", "verb", "args", "text", "until")  # what the key is made of
SUBMIT_STATES = ("submitted", "input-required")
ASKING_STATES = frozenset({"input-required", "working"})  # a revision asks the principal again
WRITER_LOCK = "writer"
GATE_ACTOR = "gate"  # the actor id on the gate's own events
MAX_TRIES = 5


def idempotency_key(item: str, revision: int, verb: str, args=None, text=None, until=None) -> str:
    """The key a response is recorded under: the same answer to the same revision, the same key."""
    payload = json.dumps([item, revision, verb, args or {}, text or "", until or ""],
                         sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


def _answer(inv: Mapping[str, Any]) -> tuple[Any, ...]:
    return tuple(inv.get(k) or None for k in ANSWER_FIELDS)


def new_item_id() -> str:
    """An id for an item with no natural one: ``itm-`` and 26 hex digits."""
    return "itm-" + os.urandom(13).hex()


def _log(desk: Desk, machine: str | None) -> EventLog:
    return EventLog(desk.rootdir / "events", machine=machine)


def _writer(desk: Desk):
    desk.rootdir.mkdir(parents=True, exist_ok=True)
    return file_lock(desk.rootdir / WRITER_LOCK)


def _open_item(desk: Desk, fields: Mapping[str, Any]):
    """The open item a submission merges into, with its store version, or ``None``."""
    key = fields["dedupe_key"]
    try:
        indexed = desk.dedupe[key]
        named = indexed.get("item") if isinstance(indexed, dict) else None
        damaged = not (isinstance(named, str) and named)
        missing = not damaged and named not in desk.items
    except KeyError:
        named, damaged, missing = None, False, False
    except (ValueError, RecursionError):  # half a surrogate pair is a ValueError
        named, damaged, missing = None, True, False
    if not fields.get("id") and (damaged or missing):
        named = _open_item_of(desk, key, damaged=damaged)
    item_id = fields.get("id") or named
    if not item_id:
        return None
    try:
        item, version = desk.items.get_versioned(item_id)
    except KeyError:
        return None
    except (ValueError, RecursionError):
        item = None
    if not isinstance(item, dict):
        raise ValueError(f"the item {item_id!r} cannot be read: mend or remove its file")
    if item.get("state") in TERMINAL:
        if fields.get("id"):
            raise ValueError(f"item {item_id!r} exists and is {item['state']}: submit a new item without an id")
        return None
    if item.get("dedupe_key") != fields["dedupe_key"]:
        if fields.get("id"):
            raise ValueError(f"item {item_id!r} exists with another dedupe_key")
        return None
    return item, version


def _open_item_of(desk: Desk, key: str, *, damaged: bool) -> str | None:
    """The id of the open item with the ``dedupe_key`` ``key``, looked for in every item that can be read;
    the index names it again. ``ValueError`` when there is none, the index entry is ``damaged`` and an item cannot
    be read: it may be that one. Under the writer's lock."""
    unread = None
    for item_id in desk.items:
        try:
            item, _ = _stored_item(desk, item_id)
        except KeyError:
            continue
        except (ValueError, OSError):
            unread = unread or item_id
            continue
        if item.get("dedupe_key") == key and item.get("state") not in TERMINAL:
            desk.dedupe[key] = {"item": item_id}
            return item_id
    if damaged and unread is not None:
        raise ValueError(f"the index entry of {key!r} is damaged and the item {unread!r} cannot be read, so it may be the "
                         "open one: mend or remove that item's file")
    return None


def reindex(desk: Desk) -> int:
    """Rebuild ``dedupe/`` from the items (after a restore or a hand edit). Returns its size.

    An item that cannot be read stops nothing: an entry that names it, or that cannot be read
    itself while there is such an item, stays as it is."""
    with _writer(desk):
        index, unread = {}, set()
        for item_id in desk.items:
            try:
                item, _ = _stored_item(desk, item_id)
            except KeyError:
                continue
            except (ValueError, OSError):
                unread.add(item_id)
                continue
            if item.get("state") not in TERMINAL and isinstance(item.get("dedupe_key"), str):
                index[item["dedupe_key"]] = item_id
        kept = 0
        for key in list(desk.dedupe):
            if key in index:
                continue
            try:
                named = desk.dedupe[key]
                stays = (named.get("item") in unread) if isinstance(named, dict) else bool(unread)
            except (KeyError, ValueError, OSError, RecursionError, TypeError):
                stays = bool(unread)
            if stays:
                kept += 1
            else:
                del desk.dedupe[key]
        for key, item_id in index.items():
            try:
                desk.dedupe[key] = {"item": item_id}
            except (KeyError, ValueError):  # no file can have that name (a hand edit): it stays out
                kept -= 1
        return len(index) + kept


def submit(
    desk: Desk,
    item: Mapping[str, Any],
    *,
    state: str = "submitted",
    machine: str | None = None,
    now: str | None = None,
    gate: GateArg = FROM_DESK,
) -> dict[str, Any]:
    """Create ``item`` on the desk, or merge it into the open item with its ``dedupe_key``.

    The raiser's fields are kept; the store writes ``id`` (unless given), ``revision``,
    ``state``, ``created`` and ``updated``. ``state`` is ``submitted`` (for the gate) or
    ``input-required`` (an adapter whose source already asks the principal).

    A merge into the open item:
    - changes nothing when nothing differs;
    - updates the other fields (``title``, ``links``...) without a new revision when no
      decision field (``ask``, ``decision``, ``action_request``, ``action_class``) differs;
    - otherwise raises the revision, logs ``equerry.item.revised``, drops the principal's
      ``remind_at`` and ``attention`` (the raiser's ``remind_at`` takes its place, if any),
      and asks again: a ``working`` or ``input-required`` item, or any item submitted
      with ``state='input-required'``, goes (back) to ``input-required``.

    Each submission carries the decision fields whole: one it leaves out is removed (an
    adapter that sends only ``ask`` drops ``action_request``); other fields it leaves out
    are kept.

    ``gate`` (default: the one the desk names in ``gate.json``, see
    :func:`equerry.consent.desk_gate`; ``None``: no routing, as before) routes an item
    with an ``action_request`` when it is created, revised, or its verdict changes: it
    writes ``equerry.item.routed`` before the state change, sets the gate's fields
    (``action_class``, ``reversibility``, ``route``, ``consent``) over any value the raiser
    gave, takes ``allowed_responses`` from this submission (all five when it has none) and
    removes ``accept`` and ``edit`` from an ``off`` item. A ``shown`` item goes to
    ``input-required``. ``consent`` is never taken from a raiser; on an item a gate has
    routed, neither are the other gate fields nor ``allowed_responses`` when no gate runs,
    and ``action_class`` is not one of the raiser's decision fields. A revision without
    the gate keeps the old verdict, which is bound to the old action: the store then
    refuses ``accept`` and ``edit`` until a gate routes the item again.

    Returns ``{'item', 'created', 'revised', 'events'}``.
    """
    check_writer(desk)
    gate = _resolve_gate(desk, gate)
    if state not in SUBMIT_STATES:
        raise ValueError(f"submit takes state {SUBMIT_STATES}, not {state!r}")
    if not item.get("dedupe_key"):
        raise ValueError("an item needs a dedupe_key")
    if len(option_actions(item)) > MAX_OPTION_ACTIONS:
        raise ValueError(f"an item's options name at most {MAX_OPTION_ACTIONS} actions")
    if problem := _options_problem(item):
        raise ValueError(problem)
    now = now or utc_now()
    log = _log(desk, machine)
    fields = {k: v for k, v in item.items() if k not in STORE_FIELDS or k == "id"}
    fields.pop("consent", None)  # only the gate writes it, and the store's refusal reads it
    if gate is not None:
        fields = {k: v for k, v in fields.items() if k not in GATE_FIELDS}
        _warm_facts(gate, fields)
    with _writer(desk):
        for _ in range(MAX_TRIES):
            existing = _open_item(desk, fields)
            try:
                if existing is None:
                    return _create(desk, fields, state, log, now, gate)
                return _merge(desk, fields, state, *existing, log, now, gate)
            except WriteConflict:
                continue
    raise RuntimeError(f"submit of {fields['dedupe_key']!r} kept conflicting")


class NotWriterOfRecord(RuntimeError):
    """A writer-of-record verb was called on a machine the desk does not name as its writer."""


def _warmable(gate: Gate | None) -> bool:
    """Whether the gate's facts remember answers (the desk's do): only then is asking before the lock useful."""
    return gate is not None and callable(gate.facts) and getattr(gate.facts, "warmable", False)


def _warm_facts(gate: Gate, item: Mapping[str, Any], *, args: Any = None) -> None:
    """Resolve the gate's facts once before the writer lock is taken, so a slow forge never holds it
    (a facts function that remembers answers, as the desk's does, serves the verdict inside the lock).
    ``args``: judge the item with these args instead (an edit's), as the verdict inside the lock will."""
    if not _warmable(gate):  # only one that remembers: others are read once
        return
    try:
        if args is not None:
            item = {**item, "action_request": {**item["action_request"], "args": args}}
        for request in consent_actions(item):  # each option's target too, as the verdict reads them
            gate.facts({**item, "action_request": request})
    except Exception:  # the verdict inside the lock asks again and reads a failure as "not resolved"
        pass


def _warm_edits(desk: Desk, gate: Gate | None) -> None:
    """Before ``apply`` takes the writer lock, resolve the facts the gate will need for each pending ``edit``'s
    new args (see :func:`_warm_facts`), so a slow forge never holds the lock there either. Best effort and
    read-only: what cannot be read here is read again, and judged, inside the lock."""
    if not _warmable(gate):
        return
    for key in list(desk.responses):
        try:
            if key in desk.applied:
                continue
            inv = desk.responses[key]
            if (not isinstance(inv, dict) or inv.get("verb") != "edit" or not isinstance(inv.get("args"), Mapping)
                    or _invocation_problems(inv, key)):  # refused, or skipped as still arriving, by _pending
                continue
            item = desk.items[inv["item"]]
            if _unjudged_refusal(item, inv) or _consent_decided(item, inv)[0]:  # refused before the edit is judged
                continue
            _warm_facts(gate, item, args=inv["args"])
        except Exception:  # a file still arriving, a missing item: judged inside the lock as before
            continue


def _warm_attempt(desk: Desk, gate: Gate | None, item_id: str) -> None:
    """Before ``attempt`` takes the writer lock, resolve the facts for the item's action and, when the principal
    edited it, for the edit's args (both are judged inside). Best effort: anything odd is judged inside the lock."""
    if not _warmable(gate):
        return
    try:
        stored = desk.items[item_id]
        _warm_facts(gate, stored)
        last = stored.get("last_response") or {}
        if last.get("type") == "edit":  # the edit's args are judged too (_handed_action)
            answer = desk.responses[last.get("key", "")]
            if isinstance(answer, dict) and answer.get("args"):
                _warm_facts(gate, stored, args=answer["args"])
    except Exception:  # a corrupt item or answer: refused and logged inside the lock, as before
        pass


def _desk_writer(desk: Desk) -> str | None:
    gate = desk_gate(desk.rootdir)
    return gate.writer if gate is not None else None


def check_writer(desk: Desk) -> None:
    """Raise :class:`NotWriterOfRecord` when the desk's ``gate.json`` names a ``writer`` and
    this machine (:func:`equerry.events.machine_id`, from ``$EQUERRY_MACHINE`` or the host
    name: give each machine its own) is not it. The desk folder may be synced; its locks
    protect one machine, so ``submit``, ``apply`` and ``attempt`` run on one."""
    writer, here = _desk_writer(desk), machine_id(None)
    if writer is not None and here != writer:
        raise NotWriterOfRecord(f"this desk's writer of record is {writer}, not {here}")


def _resolve_gate(desk: Desk, gate: GateArg) -> Gate | None:
    """``FROM_DESK`` (the verbs' default): the gate the desk names, or ``None`` when it names
    none; anything else is the caller's own choice (``None``: no gate)."""
    return desk_gate(desk.rootdir) if gate is FROM_DESK else gate


def _gated(item: Mapping[str, Any], gate: Gate | None, allowed: Any, log: EventLog, now: str,
           *, force: bool = False, before: Mapping[str, Any] | None = None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """``item`` with the gate's fields, and the events routing it: ``routed`` (when ``force``,
    for a new or revised item, or when the gate's output differs from ``before``), then the
    move to ``input-required`` when a ``submitted`` item is shown. ``allowed`` is this
    submission's ``allowed_responses`` (none: all five). No gate: ``item`` as it is, no events.
    No action to route: ``item`` without the gate's fields, no events; if a gate had routed it,
    the answers are this submission's again."""
    if gate is None:
        return dict(item), []
    out = {k: v for k, v in item.items() if k not in GATE_FIELDS}
    gated, verdict = gate.route_item(out, allowed=list(allowed) if allowed is not None else default_responses())
    if gated is None:
        if "consent" in item:  # the gate wrote its answers too, for an action it no longer has
            out.pop("allowed_responses", None)
            out.update({} if allowed is None else {"allowed_responses": list(allowed)})
        return out, []
    out.update(gated)
    prior = item if before is None else before
    watched = (*GATE_FIELDS, "allowed_responses")
    if not force and all(out.get(k) == prior.get(k) for k in watched):
        return out, []
    data = consent_routed_data(verdict, route=out["route"], revision=out["revision"])
    trail = [data, out["allowed_responses"], [prior.get(k) for k in watched]]  # the prior verdict too: a re-route back is a new event
    digest = hashlib.sha256(json.dumps(trail, sort_keys=True, default=str).encode()).hexdigest()[:12]
    events = [cloudevent("equerry.item.routed", data, source=log.source, subject=out["id"],
                         id=f"routed-{out['id']}-{out['revision']}-{digest}", time=now)]
    if out["route"] == "shown" and out["state"] == "submitted":
        events.append(cloudevent("equerry.item.state_changed", {
            "from": "submitted", "to": "input-required", "cause": "gate", "by": GATE_ACTOR, "reason": "shown"},
            source=log.source, subject=out["id"], id=f"shown-{out['id']}-{out['revision']}-{digest}", time=now))
        out["state"] = "input-required"
    return out, events


def _routable(item: Mapping[str, Any]) -> bool:
    request = item.get("action_request")
    return isinstance(request, Mapping) and bool(request.get("action"))


def _known_teams(fields: Mapping[str, Any], gate: Gate | None, *, before: Mapping[str, Any] | None = None) -> None:
    """Refuse a ``team:`` label the desk's gate has no engagement letter for, when it is first given."""
    if gate is None:
        return
    given = set(team_labels(before or {}))
    unknown = [t for t in gate.unknown_teams(fields) if t not in given]
    if unknown:
        raise ConsentError(f"{GATE_FILE}: no engagement letter for team {', '.join(unknown)} (label {TEAM_LABEL}<team>)")


def _sticky_teams(merged: dict[str, Any], current: Mapping[str, Any]) -> dict[str, Any]:
    """``merged`` keeping every ``team:`` label ``current`` had: a team's letter, once it narrowed an item,
    is not shed by a revision that leaves the label off."""
    named = set(team_labels(merged))
    missing = [f"{TEAM_LABEL}{t}" for t in team_labels(current) if t not in named]
    if missing:
        merged["labels"] = list(merged.get("labels") or []) + missing
    return merged


def _create(desk, fields, state, log, now, gate=None):
    _known_teams(fields, gate)
    if gate is not None and _routable(fields):
        state = "submitted"  # the gate moves it on, after routed
    raw = {**fields, "id": fields.get("id") or new_item_id(), "revision": 1,
           "state": state, "created": now, "updated": now}
    validate(raw, "Item")
    new, routing = _gated(raw, gate, fields.get("allowed_responses"), log, now, force=True)
    validate(new, "Item")
    desk.dedupe[new["dedupe_key"]] = {"item": new["id"]}  # first: an entry naming a missing item is a miss
    desk.items.put(new["id"], new, if_none_match=True)
    events = [
        cloudevent("equerry.item.submitted", {"item": raw}, source=log.source, subject=new["id"],
                   id=f"submitted-{new['id']}", time=now),
        cloudevent("equerry.item.state_changed", {"from": None, "to": state, "cause": "submit",
                   "by": new["raised_by"]}, source=log.source, subject=new["id"], id=f"created-{new['id']}", time=now),
        *routing,
    ]
    log.extend(events)
    return {"item": new, "created": True, "revised": False, "events": events}


def _merge(desk, fields, state, current, version, log, now, gate=None):
    keep = STORE_FIELDS + PRINCIPAL_FIELDS
    gated = gate is not None or "consent" in current  # a routed item keeps the gate's fields
    if gated and gate is None:
        keep += (*GATE_FIELDS, "allowed_responses")
    incoming = {k: v for k, v in fields.items() if k not in keep}
    decision_fields = tuple(k for k in DECISION_FIELDS if not (gated and k in GATE_FIELDS))
    allowed = fields.get("allowed_responses")
    revised = [k for k in decision_fields if fields.get(k) != current.get(k)]
    _known_teams(fields, gate, before=current)
    if not revised:
        changed = {k: v for k, v in incoming.items() if current.get(k) != v}
        merged, routing = _gated(_sticky_teams({**current, **changed}, current), gate, allowed, log, now, before=current)
        if merged == current:
            return {"item": current, "created": False, "revised": False, "events": []}
        merged["updated"] = now
        validate(merged, "Item")
        desk.items.put(current["id"], merged, if_match=version)
        log.extend(routing)
        return {"item": merged, "created": False, "revised": False, "events": routing}
    merged = {k: v for k, v in current.items() if k not in ("remind_at", "attention")}
    merged.update(incoming)
    for k in decision_fields:
        if k not in fields:
            merged.pop(k, None)
    if "remind_at" in fields:
        merged["remind_at"] = fields["remind_at"]
    _sticky_teams(merged, current)
    merged.update(revision=current["revision"] + 1, updated=now)
    if state == "input-required" or current["state"] in ASKING_STATES:
        merged["state"] = "input-required"
    validate(merged, "Item")
    raiser_state = merged["state"]  # the state the raiser's revision gives; the gate may move it on
    merged, routing = _gated(merged, gate, allowed, log, now, force=True)
    validate(merged, "Item")
    patch = [{"op": "remove", "path": f"/{k}"} if k not in merged else
             {"op": "replace" if k in current else "add", "path": f"/{k}", "value": merged[k]} for k in revised]
    rev = merged["revision"]
    events = [cloudevent("equerry.item.revised", {"revision": rev, "patch": patch, "by": merged["raised_by"]},
                         source=log.source, subject=current["id"], id=f"revised-{current['id']}-{rev}", time=now)]
    if raiser_state != current["state"]:
        events.append(cloudevent("equerry.item.state_changed", {
            "from": current["state"], "to": raiser_state, "cause": "raiser", "by": merged["raised_by"],
            "reason": "revised"}, source=log.source, subject=current["id"], id=f"reopened-{current['id']}-{rev}",
            time=now))
    events[1:1] = routing  # routed right after revised, before any state change
    desk.items.put(current["id"], merged, if_match=version)
    log.extend(events)
    return {"item": merged, "created": False, "revised": True, "events": events}


def _ignore_problem(inv: Mapping[str, Any]) -> str:
    """What is wrong with a dismissal's ``args`` (only ``{reason: not_for_me}`` or nothing), else ``""``."""
    if inv.get("verb") != "ignore":
        return ""
    args = inv.get("args") or {}
    if not isinstance(args, Mapping) or set(args) - {"reason"} or ("reason" in args and args["reason"] not in IGNORE_REASONS):
        return f"ignore: args is empty or {{reason: one of {', '.join(IGNORE_REASONS)}}}"
    return ""


def _options_problem(fields: Mapping[str, Any]) -> str:
    """What keeps an answer from naming one of an item's options, when any of them names an action: an option
    without an id, or an id two share. Else ``""``."""
    if not option_actions(fields):
        return ""
    ids = [option_id(o) for o in fields["decision"]["options"]]
    if not all(ids):
        return "an option has no id, so no answer can choose it"
    return "two options have the same id, so no answer can choose one" if len(set(ids)) < len(ids) else ""


def _option_named(inv: Mapping[str, Any]) -> Any:
    """What an ``accept`` gives as the option chosen (``args.option``), or ``None``."""
    args = inv.get("args")
    return args.get("option") if inv.get("verb") == "accept" and isinstance(args, Mapping) else None


def _option_problem(inv: Mapping[str, Any], item: Mapping[str, Any] | None = None) -> str:
    """What is wrong with the option an ``accept`` names (``args: {option: <id>}``), else ``""``. Given the
    ``item``: that the option is none of its, or two of them; and where options have actions, that none is named
    though ``args`` says something (a misspelt key would hand over the item's own action instead of the one
    chosen) or though only the options have one."""
    if inv.get("verb") != "accept":
        return ""
    args = inv.get("args") or {}
    option = args.get("option")
    if "option" in args and not (isinstance(option, str) and option):
        return "accept: args.option is the id of the option chosen"
    if item is None:
        return ""
    if option is None:
        if not option_actions(item) or (handed_action(item) is not None and not args):
            return ""
        return ("its options name actions, and args names none of them (args.option)" if args else
                "only its options name actions: accept with the option chosen (args.option), or answer with respond")
    found = len(options_named(item, option))
    return "" if found == 1 else "the item has no such option" if not found else "two of the item's options have that id"


def _expect_problem(inv: Mapping[str, Any], expect: Any) -> str:
    """What is wrong with a response's ``expect`` (only with a decision, never with ``later``), else ``""``."""
    if expect is not None and inv.get("verb") == "later":
        return "expect: an expectation goes with a decision (accept, edit, respond, ignore), not later"
    return ""


def _moment(text: Any) -> datetime | None:
    """A date-time with its offset, ``None`` for anything else."""
    try:
        moment = datetime.fromisoformat(text.upper().replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None
    return moment if moment.tzinfo else None


def _utc(moment: str) -> str:
    """An RFC 3339 date-time in UTC, ``Z``-suffixed: ``2026-11-17T07:00:00+01:00`` is ``2026-11-17T06:00:00Z``
    (to the microsecond: finer fractions are cut). One out of Python's range is a ``ValidationError``."""
    try:
        moment = datetime.fromisoformat(moment.replace("Z", "+00:00")).astimezone(timezone.utc)
    except (ValueError, OverflowError):
        raise ValidationError(f"{moment!r} is not a date-time this desk can store") from None
    return moment.isoformat().replace("+00:00", "Z")


def _expectations(desk: Desk) -> CreateOnceFiles:
    return CreateOnceFiles(desk.rootdir / EXPECTATIONS)


def _record_expectation(desk: Desk, key: str, expectation: Mapping[str, Any]) -> bool:
    """Store a response's expectation beside it; whether it was stored (``False``: another one is there already)."""
    try:
        _expectations(desk).add(key, dict(expectation))  # False: the same one is there already
    except KeyConflict:
        return False
    return True


def _checked(invocation: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """An answer with its key, and its expectation (``None`` without one); a ``ValidationError`` or
    ``ValueError`` when either is not valid."""
    inv = dict(invocation)
    expect = inv.pop("expect", None)
    inv.setdefault("idempotency_key", idempotency_key(*(inv.get(k) for k in ANSWER_FIELDS)))
    validate(inv, "VerbInvocation")
    if not inv.get("item"):
        raise ValueError("a response names its item")
    if expect is not None:  # its own fields only: the item is the response's
        if not isinstance(expect, Mapping) or "item" in expect:
            raise ValidationError("expect is {text, check_at}")
        expect = validate({**expect, "item": inv["item"]}, "ResponseExpectation")
        expect["check_at"] = _utc(expect["check_at"])  # one spelling per moment, so the same one is the same file
    if problem := _ignore_problem(inv) or _option_problem(inv) or _expect_problem(inv, expect):
        raise ValueError(problem)
    return inv, expect


def record(desk: Desk, invocation: Mapping[str, Any], *, machine: str | None = None, now: str | None = None) -> dict[str, Any]:
    """Record a response from a principal surface, create-once, on any machine.

    The idempotency key is computed when missing. The same answer again (whatever its
    ``at`` or surface) is a no-op. A different answer under a key that was supplied is
    refused: an ``equerry.item.refused`` event (``key_conflict``) in this machine's log,
    and nothing recorded. An invocation that is not a ``VerbInvocation`` with an ``item``
    raises :class:`equerry.contract.ValidationError` and records nothing: it is the
    caller's bug, not the principal's answer.

    A decision may carry ``expect: {text, check_at}``: it is stored beside the response
    (``expectations/<key>.json``, create-once), never in it, and attached to the item by
    :func:`apply`. It is not part of the key: the same answer with an expectation it did
    not have adds it once; a different one than the stored one is ignored (``expect_ignored``).

    Returns ``{'key', 'created', 'refused', 'invocation', 'expect_ignored'}``.
    """
    inv, expect = _checked(invocation)
    key = inv["idempotency_key"]

    def done(created: bool) -> dict[str, Any]:
        stored = expect is None or _record_expectation(desk, key, expect)
        return {"key": key, "created": created, "refused": None, "invocation": inv, "expect_ignored": not stored}

    try:
        return done(desk.responses.add(key, inv))
    except KeyConflict:
        try:
            stored = desk.responses[key]
        except ValueError:
            stored = None
        if isinstance(stored, dict) and _answer(stored) == _answer(inv):
            return done(False)
    log = _log(desk, machine)
    log.append(_refused(inv, "key_conflict", "another answer is recorded under this key", log, now or utc_now()))
    return {"key": key, "created": False, "refused": "key_conflict", "invocation": inv, "expect_ignored": expect is not None}


def _refused(inv: Mapping[str, Any], reason: str, detail: str, log: EventLog, now: str) -> dict[str, Any]:
    key = inv.get("idempotency_key", "")
    data = {"reason": reason, "verb": inv.get("verb"), "idempotency_key": key, "by": inv.get("by"),
            "surface": inv.get("surface"), "detail": detail}
    data = {k: v for k, v in data.items() if isinstance(v, str)}
    data.setdefault("by", "unknown")
    return cloudevent("equerry.item.refused", data, source=log.source, subject=_subject(inv, key),
                      id=f"refused-{reason}-{key}", time=now)


def _subject(inv: Mapping[str, Any], key: str) -> str:
    item = inv.get("item")
    return item if isinstance(item, str) and item else f"response:{key}"


def _consent_decided(item: Mapping[str, Any], inv: Mapping[str, Any]) -> tuple[bool, str | None]:
    """The part of :func:`_consent_refusal` decided from the stored verdict alone: ``(decided, refusal)``;
    ``decided`` is false only when the gate must judge an ``edit``'s new args."""
    verdict = item.get("consent")
    if inv["verb"] not in ACTING_RESPONSES or not isinstance(verdict, Mapping):
        return True, None
    if verdict.get("setting") == "off":
        return True, f"{item.get('action_class', 'its class')} is off: no agent performs it"
    if consent_actions(item) and not options_bound(verdict, item):  # an option's action changed without the gate
        return True, "an option's action changed since the gate routed it: its raiser submits it again as a new revision"
    if item.get("action_request") is None:  # resubmitted with an ask only: nothing to perform (#63)
        if not consent_actions(item) or _option_named(inv) is not None:  # a wrong name is refused by _refusal
            return True, None
        return True, "only its options name actions: accept with the option chosen (args.option), or answer with respond"
    if not consent_bound(verdict, item.get("action_request")):
        return True, "the action changed since the gate routed it: its raiser submits it again as a new revision"
    return not (inv["verb"] == "edit" and inv.get("args")), None


def _consent_refusal(item: Mapping[str, Any], inv: Mapping[str, Any], gate: Gate | None) -> str | None:
    """Why the gate's verdict on ``item`` forbids ``accept`` or ``edit``, or ``None``."""
    decided, refusal = _consent_decided(item, inv)
    if decided:
        return refusal
    if gate is None:
        return "edited args are routed again by the gate: apply with the desk's gate"
    edited = {**item, "action_request": {**item["action_request"], "args": inv["args"]}}
    try:
        again = gate.verdict(edited)
    except ConsentError:
        return "the gate cannot decide the edited args"
    if again is not None and again.setting == "off":
        return f"the edited args make it {again.action_class}, which is off"
    return None


def _unjudged_refusal(item: Mapping[str, Any] | None, inv: Mapping[str, Any]) -> tuple[str, str] | None:
    """The refusals made before the gate judges anything (so warming the gate's facts for them is wasted)."""
    if item is None:
        return "not_allowed", "no such item"
    if item["state"] in TERMINAL:
        return "terminal_state", item["state"]
    if inv["surface"] not in PRINCIPAL_SURFACES:
        return "not_principal_surface", inv["surface"]
    if inv["by"] not in {"principal", item.get("owner", "principal")}:
        return "not_allowed", f"{inv['by']} does not hold the decision"
    return None


def _refusal(item: Mapping[str, Any] | None, inv: Mapping[str, Any], gate: Gate | None = None) -> tuple[str, str] | None:
    if early := _unjudged_refusal(item, inv):
        return early
    off = _consent_refusal(item, inv, gate)
    if off:
        return "off_by_consent", off
    if inv["verb"] not in item.get("allowed_responses", ["accept", "edit", "respond", "ignore", "later"]):
        return "not_allowed", f"{inv['verb']} is not allowed on this item"
    if problem := _ignore_problem(inv):  # a file that did not come through record (an older machine's sync)
        return "not_allowed", problem
    if item["state"] not in AWAITING:
        return "not_allowed", f"the item is {item['state']}"
    if inv["revision"] != item["revision"]:
        return "stale_revision", f"answered revision {inv['revision']}, the item is at {item['revision']}"
    if problem := _option_problem(inv, item):
        return "not_allowed", problem
    return None


def _next_state(item: Mapping[str, Any], verb: str, *, option: str | None = None) -> str:
    if verb == "later":
        return item["state"]
    if verb == "ignore":
        return "rejected"
    if verb == "accept" and handed_action(item, option=option) is None:
        return "completed"
    return "working"


def _response_events(inv: Mapping[str, Any], item_id: str, before: str, after: Mapping[str, Any], log: EventLog, now: str) -> list[dict[str, Any]]:
    """The events of an applied response, the same on a replay (ids from the key)."""
    key = inv["idempotency_key"]
    events = [cloudevent("equerry.item.responded", dict(inv), source=log.source, subject=item_id,
                         id=f"resp-{key}", time=now)]
    if after["state"] != before:
        events.append(cloudevent("equerry.item.state_changed", {
            "from": before, "to": after["state"], "cause": "verb", "by": inv["by"]},
            source=log.source, subject=item_id, id=f"state-{key}", time=now))
    if inv["verb"] == "later" and after.get("remind_at") and after["remind_at"] == inv.get("until"):
        events.append(cloudevent("equerry.item.annotated", {
            "field": "remind_at", "value": after["remind_at"], "by": inv["by"]},
            source=log.source, subject=item_id, id=f"later-{key}", time=now))
    return events


#: What applying an answer cannot do without, per field of the item, given its value (``None`` when absent). No more
#: than that: an answer waits for as long as its item fails this, so an odd item that can be answered passes.
_ANSWERABLE: dict[str, Callable[[Any], bool]] = {
    "state": lambda v: isinstance(v, str),
    "revision": lambda v: isinstance(v, int) or (isinstance(v, float) and v.is_integer()),  # as JSON Schema's integer
    "last_response": lambda v: not v or isinstance(v, dict),
    "owner": lambda v: not isinstance(v, (list, dict)),
}


def _stored_item(desk: Desk, item_id: str) -> tuple[dict[str, Any], str]:
    """The item and its version; ``KeyError`` when there is none, ``ValueError`` or ``OSError`` when its file does
    not read as an item (cut short by a sync, not an object, a field that fails :data:`_ANSWERABLE`) or could not
    be written back (half a surrogate pair)."""
    try:
        item, version = desk.items.get_versioned(item_id)
        canonical(item)  # a UnicodeEncodeError is a ValueError
    except RecursionError:
        raise ValueError(f"the item {item_id!r} is nested too deep") from None
    if (not isinstance(item, dict) or not all(ok(item.get(k)) for k, ok in _ANSWERABLE.items())
            or not isinstance(item.get("allowed_responses", []), (list, str, dict))):
        raise ValueError(f"the item {item_id!r} is not an item")
    return item, version


def _apply_one(desk: Desk, inv: Mapping[str, Any], log: EventLog, now: str,
               gate: Gate | None = None) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Apply one response: its events, and what its ``applied/<key>`` mark says besides ``at``: ``refused``,
    or ``after``, the key of the answer it replaced as the item's latest (``None`` when it was the first),
    which ``last_response.after`` keeps for a replay after a crash (an item an older version wrote lacks it).
    The mark is ``None`` when the item's file cannot be read now: the answer waits, and nothing is written."""
    key, subject = inv["idempotency_key"], inv["item"]
    for _ in range(MAX_TRIES):
        try:
            item, version = _stored_item(desk, subject)
        except KeyError:
            item, version = None, None
        except (ValueError, OSError):
            return [], None
        last = (item or {}).get("last_response") or {}
        if last.get("after") == key and key:  # applied before a crash, and another answer since: done
            return [], {}
        if last.get("key") == key:  # applied before a crash: write its events again (they dedupe)
            events = _response_events(inv, subject, last.get("from", item["state"]), item, log, now)
            log.extend(events)
            return events, ({"after": last["after"]} if "after" in last else {})
        refusal = _refusal(item, inv, gate)
        if refusal:
            events = [_refused(inv, *refusal, log, now)]
            log.extend(events)
            return events, {"refused": True}
        option = _option_named(inv)
        new = {**item, "state": _next_state(item, inv["verb"], option=option), "updated": now, "last_response": {
            "type": inv["verb"], "by": inv["by"], "at": inv.get("at", now), "surface": inv["surface"],
            "revision": inv["revision"], "key": key, "from": item["state"], "after": last.get("key"),
            **({} if option is None else {"option": option})}}
        if inv["verb"] == "later" and inv.get("until") == UNTIL_CHANGE:  # in place of an earlier date
            new["last_response"]["until"] = UNTIL_CHANGE
            new.pop("remind_at", None)
        elif inv["verb"] == "later" and inv.get("until"):
            new["remind_at"] = inv["until"]
        if inv["verb"] != "later":  # a new decision: an earlier one's expectation leaves the item (its events stay)
            new.pop("expectation", None)
        try:
            desk.items.put(subject, new, if_match=version)
        except WriteConflict:
            continue
        events = _response_events(inv, subject, item["state"], new, log, now)
        log.extend(events)
        return events, {"after": last.get("key")}
    raise RuntimeError(f"response {key} kept conflicting on {subject!r}")


def _invocation_problems(inv: Mapping[str, Any], key: str) -> list[str]:
    """Why a recorded response file (a JSON object) is not a valid response stored under ``key``; empty if it is."""
    problems = errors(inv, "VerbInvocation")
    if not inv.get("item"):
        problems.append("no item")
    if inv.get("idempotency_key") != key:
        problems.append("its key is not its file name")
    return problems


def _pending(desk: Desk, log: EventLog, now: str, *, grace_s: float = UNREADABLE_GRACE_S):
    """The recorded responses not applied yet, oldest first, the refusals of bad files, and the
    keys of the files that cannot be read now (they wait: nothing says that they are bad).

    A file that does not read as a valid response may still be arriving (a sync copies
    it in pieces): it is skipped until it has been unchanged for ``grace_s`` seconds,
    then refused and marked applied.
    """
    pending, refusals, unread = [], [], []
    for key in desk.responses:
        if key in desk.applied:
            continue
        try:
            inv = desk.responses[key]
        except (KeyError, ValueError, RecursionError):
            inv = None
        except OSError:
            unread.append(key)
            continue
        if not isinstance(inv, dict):
            inv, problems = None, ["not a JSON object"]
        else:
            problems = _invocation_problems(inv, key)
        if not problems:
            pending.append(inv)
            continue
        try:
            age = time.time() - (desk.responses.rootdir / file_name(key)).stat().st_mtime
        except OSError:
            continue
        if age < grace_s:
            continue  # perhaps still arriving
        bad = dict(inv or {}, idempotency_key=key)
        refusals.append(_refused(bad, "not_allowed", "invalid response file: " + "; ".join(problems), log, now))
        log.append(refusals[-1])
        desk.applied.add(key, {"at": now, "refused": True})
    return sorted(pending, key=lambda inv: (inv.get("at", ""), inv["idempotency_key"])), refusals, unread


def apply(desk: Desk, *, machine: str | None = None, now: str | None = None, gate: GateArg = FROM_DESK) -> dict[str, Any]:
    """Apply every recorded response not applied yet, oldest first; on the writer of record.

    ``gate`` routes an ``edit``'s new args on an item a gate routed; without it such an
    edit is refused (``off_by_consent``), never applied unchecked.

    An answer whose item's file cannot be read (a sync still copying it, a damaged file)
    waits for a later ``apply``, with every later answer to that item; the others go on.
    So does an answer whose own file cannot be read.

    Returns ``{'applied': [keys], 'waiting': [keys], 'events': [...]}``.
    """
    check_writer(desk)
    gate = _resolve_gate(desk, gate)
    now = now or utc_now()
    log = _log(desk, machine)
    applied, held = [], set()  # held: the items an answer waits for, so that theirs stay in order
    _warm_edits(desk, gate)
    with _writer(desk):
        pending, events, waiting = _pending(desk, log, now)
        for inv in pending:
            done, mark = ([], None) if inv["item"] in held else _apply_one(desk, inv, log, now, gate)
            if mark is None:
                waiting.append(inv["idempotency_key"])
                held.add(inv["item"])
                continue
            events += done
            desk.applied.add(inv["idempotency_key"], {"at": now, **mark})
            applied.append(inv["idempotency_key"])
        events += _attach_expectations(desk, log, now)
    return {"applied": applied, "waiting": waiting, "events": events}


def _attach_expectations(desk: Desk, log: EventLog, now: str) -> list[dict[str, Any]]:
    """Put each stored expectation on its item while its response is the item's latest decision, once;
    an expectation that arrives after its response (a sync copies folders in any order) is attached then.
    One ``annotated`` event (``field: expectation``, id ``expect-<key>``) per attachment, appended
    before the item is written, so a crash between the two leaves the event, never the item alone.

    An expectation that can never be attached again is marked settled (:data:`EXPECTATIONS_SETTLED`) and
    not read again: so ``apply`` reads only the expectations still waiting, never every one ever written.
    One whose item fails the ``Item`` schema is refused once (``equerry.item.refused``, id
    ``refused-expectation-<key>``, which no other event's id can be, :data:`EXPECTATIONS_REFUSED`) and tried again
    on every ``apply``."""
    events = []
    store = _expectations(desk)
    settled = CreateOnceFiles(desk.rootdir / EXPECTATIONS_SETTLED)
    done = set(settled)  # one listing: a settled key's file is never read
    marks: dict[str, dict[str, Any]] = {}  # the applied marks read, once each

    def settle(key: str, why: str) -> None:
        try:
            settled.add(key, {"settled": why})
        except KeyConflict:
            pass  # settled already, for another reason

    for key in store:
        if key in done:
            continue
        try:
            expect = store[key]
            if errors(expect, "ResponseExpectation"):
                continue  # not one this version reads (another version's, or a hand edit): left alone
        except (KeyError, ValueError, TypeError, OSError):
            continue  # not readable yet
        try:
            item, version = _stored_item(desk, expect["item"])
        except (KeyError, ValueError, TypeError, OSError):
            if _applied(desk, key).get("refused"):
                settle(key, "refused")  # its response was refused: it never reaches an item
            continue  # else its item is not readable yet, or is gone
        last = item.get("last_response") or {}
        current = item.get("expectation")
        if isinstance(current, dict) and current.get("key") == key:
            settle(key, "attached")
            continue
        if last.get("key") != key:
            if why := _superseded(desk, key, last, marks=marks):
                settle(key, why)
            continue  # else its response is not applied yet, or the item file is older than the applied marks
        if last.get("type") == "later":
            settle(key, "later")
            continue
        expectation = {"text": expect["text"], "check_at": expect["check_at"], "key": key,
                       "revision": last.get("revision"), "by": last.get("by"), "at": last.get("at")}
        new = {**item, "expectation": expectation, "updated": now}
        if problems := errors(new, "Item"):
            events += _refuse_expectation(desk, key, expect["item"], last, problems[0], log, now)
            continue
        event = cloudevent("equerry.item.annotated", {"field": "expectation", "value": expectation, "by": last["by"]},
                           source=log.source, subject=expect["item"], id=f"expect-{key}", time=now)
        log.append(event)  # first: a retry after a crash appends the same event again, which readers dedupe
        try:
            desk.items.put(expect["item"], new, if_match=version)
        except WriteConflict:
            continue  # retried on the next apply
        settle(key, "attached")
        events.append(event)
    return events


def _applied(desk: Desk, key: str) -> dict[str, Any]:
    """The ``applied/<key>`` mark, ``{}`` when there is none or it cannot be read."""
    try:
        mark = desk.applied[key]
    except (KeyError, ValueError, OSError):
        return {}
    return mark if isinstance(mark, dict) else {}


def _superseded(desk: Desk, key: str, last: Mapping[str, Any], *, marks: dict | None = None) -> str:
    """Why the response ``key``, which is not its item's latest, can never be (``"refused"`` or ``"superseded"``),
    else ``""``. Superseded: the applied marks lead back from the item's latest answer, each to the one it
    replaced (``after``), to this one; no clock is compared. Else it is not applied yet, or the item file is
    older than the marks (a sync, a restore), or a mark is missing or has no ``after`` (an answer an older
    version applied), and it waits. ``marks`` caches the marks read, across the expectations of one ``apply``."""
    marks = {} if marks is None else marks

    def mark(k: str) -> dict[str, Any]:
        if k not in marks:
            marks[k] = _applied(desk, k)
        return marks[k]

    mine = mark(key)
    if not mine:
        return ""
    if mine.get("refused"):
        return "refused"
    seen, answer = set(), str(last.get("key") or "")
    while answer and answer not in seen:
        seen.add(answer)
        answer = str(mark(answer).get("after") or "")
        if answer == key:
            return "superseded"
    return ""


def _refuse_expectation(desk: Desk, key: str, item_id: str, last: Mapping[str, Any], problem: str,
                        log: EventLog, now: str) -> list[dict[str, Any]]:
    """Log, once per key, that an expectation cannot be attached because its item fails the ``Item`` schema.
    The event goes first: a crash before the mark logs it again on the next ``apply``, which readers dedupe."""
    refused = CreateOnceFiles(desk.rootdir / EXPECTATIONS_REFUSED)
    if key in refused:
        return []
    data = {"reason": "not_allowed", "idempotency_key": key, "by": str(last.get("by") or "unknown"),
            "detail": f"expectation not attached: the item fails the Item schema ({problem})"}
    event = cloudevent("equerry.item.refused", data, source=log.source, subject=item_id,
                       id=f"refused-expectation-{key}", time=now)
    log.append(event)
    try:
        refused.add(key, {"refused": "the item fails the Item schema"})
    except KeyConflict:
        pass  # marked already (a hand edit): the event is logged either way
    return [event]


def _given_at(desk: Desk, key: str) -> datetime | None:
    """When the answer recorded under ``key`` was given: its ``at``, else when it was applied."""
    stored = desk.responses[key]
    at = _moment(stored.get("at")) if isinstance(stored, dict) else None
    return at or _moment(_applied(desk, key).get("at"))


def _said_again(desk: Desk, inv: Mapping[str, Any]) -> dict[str, Any]:
    """``inv`` with the key to record it under. The same answer has the same key, except one the principal gives
    again once it is no longer in effect (another answer took its place, or it was refused): that one is recorded
    as ``<key>-2``, ``<key>-3``. Only its ``at`` tells it from a request that is sent twice, so it must be later
    than that of the answer it repeats and of the item's latest one; while the item cannot be read nothing says
    which that is, so it counts as sent twice. The first one must be recorded, and what is pending applied."""
    key = idempotency_key(*(inv.get(k) for k in ANSWER_FIELDS))
    same, at = {**inv, "idempotency_key": key}, _moment(inv.get("at"))
    if at is None:
        return same
    try:
        last = _stored_item(desk, inv["item"])[0].get("last_response") or {}
    except (KeyError, ValueError, OSError):
        return same
    if str(last.get("key") or "").partition("-")[0] == key:  # it is in effect
        return {**same, "idempotency_key": last["key"]}
    n, repeated = 1, same
    while same["idempotency_key"] in desk.responses:
        try:
            given = _given_at(desk, same["idempotency_key"])
        except (KeyError, ValueError, OSError, RecursionError):
            return same
        if given is None or at <= given or same["idempotency_key"] not in desk.applied:
            return same
        n += 1
        repeated, same = same, {**same, "idempotency_key": f"{key}-{n}"}
    latest = _moment(last.get("at"))
    return repeated if latest is not None and at <= latest else same


def _in_effect(desk: Desk, inv: Mapping[str, Any]) -> bool:
    """Whether ``inv`` is the latest answer to the revision its item is at."""
    try:
        item, _ = _stored_item(desk, inv["item"])
    except (KeyError, ValueError, OSError):
        return False
    return (item.get("last_response") or {}).get("key") == inv["idempotency_key"] and item["revision"] == inv["revision"]


def respond(desk: Desk, invocation: Mapping[str, Any], *, machine: str | None = None, now: str | None = None,
            gate: GateArg = FROM_DESK) -> dict[str, Any]:
    """Record a response and apply what is pending: the writer of record's one call.

    An answer that is no longer in effect, given again at a later ``at``, is applied again.

    Returns ``{'key', 'created', 'refused', 'waiting', 'events', 'expect_ignored', 'in_effect'}``: the events this
    response caused (when it was already applied, only the attachment of an expectation it now carries),
    whether it waits because its item's file cannot be read now (see :func:`apply`), and whether it is now
    the latest answer to the item's current revision (not when it was refused, or sent twice and replaced since).
    """
    check_writer(desk)  # off the writer, nothing is recorded either
    gate = _resolve_gate(desk, gate)  # a broken gate stops it before anything is recorded
    checked, _ = _checked(invocation)
    before, known = [], idempotency_key(*(checked.get(k) for k in ANSWER_FIELDS))
    if checked["idempotency_key"] == known and known in desk.responses:
        before = apply(desk, machine=machine, now=now, gate=gate)["events"]  # first what was recorded before this
        invocation = _said_again(desk, invocation)
    rec = record(desk, invocation, machine=machine, now=now)
    if rec["refused"]:
        return {"key": rec["key"], "created": False, "refused": rec["refused"], "waiting": False, "events": [],
                "expect_ignored": rec["expect_ignored"], "in_effect": False}
    result = apply(desk, machine=machine, now=now, gate=gate)
    mine = [e for e in [*before, *result["events"]] if e["id"].endswith(rec["key"])]
    return {"key": rec["key"], "created": rec["created"], "refused": None, "waiting": rec["key"] in result["waiting"], "events": mine,
            "expect_ignored": rec["expect_ignored"], "in_effect": _in_effect(desk, rec["invocation"])}


OUTCOMES = ("yes", "partly", "no", "unclear")


def record_outcome(desk: Desk, item_id: str, *, text: str, met: str, by: str, machine: str | None = None,
                   now: str | None = None) -> dict[str, Any]:
    """Record what came of a decision against the expectation its response carried; on the writer of record.

    ``met`` is one of :data:`OUTCOMES`. The item keeps its state and revision (an annotation);
    one ``equerry.item.annotated`` event (``field: expectation``, id ``outcome-<the response's key>``)
    carries the whole expectation. An item with no expectation raises ``ValueError``, and so does an
    outcome other than the one already recorded: an outcome is recorded once. The same outcome again
    writes its event again (a crash between the two writes), which readers dedupe. ``by`` names who
    judged it; it may come before ``check_at``.

    Returns ``{'item', 'event'}``.
    """
    check_writer(desk)
    text, by = str(text or "").strip(), str(by or "").strip()
    if met not in OUTCOMES:
        raise ValueError(f"met is one of {', '.join(OUTCOMES)}, not {met!r}")
    if not str(text or "").strip():
        raise ValueError("an outcome says what happened")
    if not str(by or "").strip():
        raise ValueError("an outcome names who judged it")
    now = now or utc_now()
    log = _log(desk, machine)
    with _writer(desk):
        for _ in range(MAX_TRIES):
            try:
                item, version = desk.items.get_versioned(item_id)
            except KeyError:
                raise KeyError(f"no item {item_id!r}") from None
            expectation = item.get("expectation")
            if not isinstance(expectation, Mapping):
                raise ValueError(f"the item {item_id!r} has no expectation to compare with")
            earlier = expectation.get("outcome")
            if earlier and (earlier.get("text"), earlier.get("met"), earlier.get("by")) != (text, met, by):
                raise ValueError(f"the outcome of {item_id!r} is already recorded")
            new = item
            if not earlier:
                expectation = {**expectation, "outcome": {"text": text, "met": met, "by": by, "at": now}}
                new = {**item, "expectation": expectation, "updated": now}
                validate(new, "Item")
                try:
                    desk.items.put(item_id, new, if_match=version)
                except WriteConflict:
                    continue
            event = cloudevent("equerry.item.annotated", {"field": "expectation", "value": expectation, "by": by},
                               source=log.source, subject=item_id, id=f"outcome-{expectation.get('key', item_id)}",
                               time=expectation["outcome"]["at"])
            log.append(event)
            return {"item": new, "event": event}
    raise RuntimeError(f"recording the outcome kept conflicting on {item_id!r}")


__all__ = ["submit", "record", "apply", "respond", "reindex", "idempotency_key", "record_outcome", "OUTCOMES",
           "PRINCIPAL_SURFACES"]


CLAIMS = "claims"  # the desk's create-once folder of handed-out actions: one per item, action and accepting answer
MAX_ACTOR = 200


def _recorded_answer(desk: Desk, item: Mapping[str, Any]) -> dict[str, Any] | None:
    """The principal's response behind ``item``'s ``last_response``, as it was recorded (create-once), or ``None``
    when it cannot be read or is another one."""
    last = item.get("last_response")
    if not isinstance(last, Mapping):
        return None
    try:
        answer = desk.responses[last.get("key") or ""]
    except (KeyError, ValueError, OSError, TypeError):
        return None
    same = isinstance(answer, dict) and all(
        answer.get(k) == v for k, v in (("item", item.get("id")), ("verb", last.get("type")), ("revision", last.get("revision")),
                                        ("idempotency_key", last.get("key"))))
    return answer if same and isinstance(answer.get("args") or {}, Mapping) else None


def _as_answered(item: Mapping[str, Any], answer: Mapping[str, Any]) -> dict[str, Any]:
    """``item`` with the option the recorded ``answer`` chose: the item is a copy, which an older version wrote
    without the option and anyone may have edited since."""
    last = {k: v for k, v in item["last_response"].items() if k != "option"}
    option = _option_named(answer)
    return {**item, "last_response": last if option is None else {**last, "option": option}}


def _handed_action(answer: Mapping[str, Any], item: Mapping[str, Any], gate: Gate | None) -> tuple[dict[str, Any], tuple[str, str] | None]:
    """The action the principal's ``answer`` handed over (the item's, or the chosen option's; an
    edit's args replace the item's) and, for edited args, the verdict on them."""
    if answer["verb"] != "edit":
        return dict(handed_action(item, option=item["last_response"].get("option"))), None
    request = dict(item["action_request"])
    if answer.get("args"):
        request["args"] = answer["args"]
        verdict = (gate or Gate()).verdict({**item, "action_request": request})
        if verdict is not None and verdict.setting == "off":
            return request, ("off_by_consent", f"the edited args make it {verdict.action_class}, which is off")
    return request, None


def _claims_of(desk: Desk, item_id: str) -> Iterator[dict[str, Any]]:
    store = CreateOnceFiles(desk.rootdir / CLAIMS)
    for key in store:
        if not str(key).startswith(f"{item_id}#"):
            continue
        try:
            claim = store[key]
        except (KeyError, ValueError, OSError):
            claim = None
        yield claim if isinstance(claim, dict) else {}


def _claimed(desk: Desk, claim: Mapping[str, Any]) -> bool:
    """Whether the principal's answer behind ``claim`` has handed out an action already, this one or another
    (an item changed by hand since must not make one answer start two things). A claim that cannot be read
    counts: it may be this answer's."""
    return any(not other or other.get("answer") == claim["answer"] for other in _claims_of(desk, claim["item"]))


def _handed_out_before(desk: Desk, claim: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The earlier handouts of the same action and args on this item, for other answers:
    a re-accept (after a reworded resubmit, or to retry) runs again, but never unknowingly."""
    out = [{k: other.get(k) for k in ("at", "by", "revision")} for other in _claims_of(desk, claim["item"])
           if other.get("answer") != claim["answer"]
           and (other.get("action"), other.get("args_sha256")) == (claim["action"], claim["args_sha256"])]
    return sorted(out, key=lambda c: str(c["at"]))


def attempt(desk: Desk, item_id: str, *, by: str, gate: GateArg = FROM_DESK, machine: str | None = None,
            now: str | None = None) -> dict[str, Any]:
    """Claim an item's action before performing it: the one place that hands it out.

    On the desk's writer of record (see :func:`check_writer`), under the writer lock:
    checks :func:`equerry.consent.act_refusal` (``gate``, by default the desk's own, judges
    the item now as well as its stored verdict, an item it never routed and an edit's new
    args; with no desk gate, or ``None``, the shipped table judges: ``attempt`` never runs
    without a table), then claims the action for ``by``, create-once per item, action and
    args and the principal's accepting answer: it goes out once per answer, whoever asks;
    a new accept (after a resubmit, or to retry) can hand it out again. Perform exactly the
    returned ``action``, nothing read from the item afterwards. A no is logged as
    ``equerry.item.refused``.

    Returns ``{'ok', 'reason', 'action', 'option', 'before', 'events'}``: ``action`` is the
    item's own, or that of the option the principal chose, and ``option`` that option's id
    (``None`` when the answer named none); ``before`` lists earlier
    handouts of the same action and args on this item (``at``, ``by``, ``revision``).
    """
    if not isinstance(by, str) or not by.strip() or len(by) > MAX_ACTOR:
        raise ValueError(f"by: the actor id of the session about to act (1 to {MAX_ACTOR} characters)")
    gate = _resolve_gate(desk, gate)
    _warm_attempt(desk, gate, item_id)
    now = now or utc_now()
    log = _log(desk, machine)
    with _writer(desk):
        try:
            item = desk.items[item_id]
        except (KeyError, ValueError, OSError):
            item = None
        action = None
        here = machine_id(None)  # this machine's own id: ``machine`` only names the log
        writer = _desk_writer(desk)
        if writer is None and (desk.rootdir / GATE_FILE).exists():
            refusal = ("not_allowed", "a gated desk hands actions out only on the writer of record it names in gate.json")
        elif writer is not None and here != writer:
            refusal = ("not_allowed", f"actions are handed out on the desk's writer of record ({writer}), not {here}")
        elif not isinstance(item, dict):
            refusal = ("not_allowed", "no such item")
        else:
            answered = _recorded_answer(desk, item)
            item = _as_answered(item, answered) if answered else item
            refusal = act_refusal(item, gate=gate)
            if refusal is None and answered is None:
                refusal = ("not_allowed", "the principal's answer cannot be read")
            if refusal is None and (problem := _option_problem(answered, item)):
                refusal = ("not_allowed", problem)
            if refusal is None and _applied(desk, answered["idempotency_key"]).get("refused"):
                refusal = ("not_allowed", "the principal's answer was refused")
            if refusal is None:
                action, refusal = _handed_action(answered, item, gate)
        if refusal is None:
            bound_to = binding(action)
            answer = item["last_response"].get("key", "")
            key = f"{item['id']}#" + hashlib.sha256(json.dumps([bound_to, answer], sort_keys=True).encode("utf-8")).hexdigest()[:32]
            claim = {"item": item["id"], "revision": item["revision"], "answer": answer, "by": by, "machine": here,
                     "at": now, **bound_to}
            broken = any(not other for other in _claims_of(desk, claim["item"]))
            try:
                created = not _claimed(desk, claim) and CreateOnceFiles(desk.rootdir / CLAIMS).add(key, claim)
            except (KeyConflict, OSError, ValueError):  # a conflict, or something odd at the claim's path: never twice
                created = False
            if not created:  # whoever asks: this action, for this answer of the principal's, went out once
                refusal = ("not_allowed", f"a claim of this item in {CLAIMS}/ cannot be read, so it may have been handed out: check what it "
                           "started, then mend or remove that file" if broken else
                           "this action was already handed out for the principal's answer")
        if refusal is None:
            return {"ok": True, "reason": "", "action": action, "option": item["last_response"].get("option"), "before": _handed_out_before(desk, claim), "events": []}
    reason, detail = refusal
    known = isinstance(item, dict)
    subject = item_id if known else "attempt:" + hashlib.sha256(str(item_id).encode("utf-8")).hexdigest()[:16]
    revision = item.get("revision") if known else 0
    digest = hashlib.sha256(json.dumps([reason, detail, by, now]).encode("utf-8")).hexdigest()[:12]
    event = cloudevent("equerry.item.refused", {"reason": reason, "by": by, "detail": detail},
                       source=log.source, subject=subject, id=f"refused-act-{subject}-{revision}-{digest}", time=now)
    log.append(event)
    return {"ok": False, "reason": detail, "action": None, "option": None, "before": [], "events": [event]}
