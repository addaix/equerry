"""The functions every surface wraps: JSON-ready arguments in, JSON-ready dicts out.

This module is the one list (:data:`TOOLS`) that the CLI (``python -m equerry``) and
any later MCP or HTTP adapter expose; the core knows nothing of them.

>>> import json, os, tempfile
>>> path = os.path.join(tempfile.mkdtemp(), 'item.json')
>>> _ = open(path, 'w').write(json.dumps({'id': 'x'}))
>>> report = validate_file(path, kind='Item')
>>> report['ok'], report['documents']
(False, 1)
"""

from __future__ import annotations

import functools
import os

from typing import Any
import json
from pathlib import Path

from equerry import consent, contract, items, refs, saved_rules, teams, telemetry, verbs
from equerry.store import DFLT_ROOTDIR, mk_desk


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [k for k, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate key in the JSON object")
    return dict(pairs)


def _loads(text: str) -> Any:
    """``json.loads`` that refuses an object with a repeated key (last-wins would hide a mistake), as ``gate.json`` does."""
    return json.loads(text, object_pairs_hook=_no_duplicates)


def _why(exc: Exception) -> str:
    """Why a JSON text was refused, without quoting it: the duplicate-key message is ours, else the error's kind."""
    return str(exc) if str(exc).startswith("duplicate key") else type(exc).__name__


def _documents(path: Path) -> list[Any]:
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".jsonl":
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    return [json.loads(text)]


def validate_file(path: str, *, kind: str = "") -> dict[str, Any]:
    """Validate a ``.json`` document, or every line of a ``.jsonl`` file, against the contract.

    ``kind`` is a definition name (``Item``, ``Event``, ...); by default ``Event`` for
    ``.jsonl`` and ``Item`` otherwise.
    """
    p = Path(path)
    kind = kind or ("Event" if p.suffix == ".jsonl" else "Item")
    docs = _documents(p)
    problems = [
        {"document": i, "errors": errs}
        for i, doc in enumerate(docs)
        if (errs := contract.errors(doc, kind))
    ]
    return {"ok": not problems, "kind": kind, "documents": len(docs), "problems": problems}


def kinds() -> list[str]:
    """The definitions in the contract."""
    return list(contract.kinds())


def _desk_and_gate(rootdir: str):
    """The desk at ``rootdir`` and the gate its ``gate.json`` names (``None``: no file).
    A broken file is a ``ValueError`` naming the fault: nothing is written unrouted."""
    desk = mk_desk(rootdir or None)
    try:
        gate = consent.desk_gate(desk.rootdir)
    except consent.ConsentError as exc:
        raise ValueError(str(exc)) from None
    return desk, gate


def submit(item: dict[str, Any], *, rootdir: str = "", machine: str = "", state: str = "submitted") -> dict[str, Any]:
    """Put an item on the desk at ``rootdir``, or merge it into the open item with its
    ``dedupe_key``; on the desk's writer of record. See :func:`equerry.verbs.submit`.
    Routing is the desk's, never the caller's: the gate is the one its ``gate.json`` names."""
    desk, gate = _desk_and_gate(rootdir)
    out = verbs.submit(desk, item, state=state, machine=machine or None, gate=gate)
    return {"item": out["item"], "created": out["created"], "revised": out["revised"]}


def record(invocation: dict[str, Any], *, rootdir: str = "", machine: str = "") -> dict[str, Any]:
    """Record a principal's response, create-once, on any machine. See :func:`equerry.verbs.record`."""
    out = verbs.record(mk_desk(rootdir or None), invocation, machine=machine or None)
    return {"key": out["key"], "created": out["created"], "refused": out["refused"],
            "expect_ignored": out["expect_ignored"]}


def apply(*, rootdir: str = "", machine: str = "") -> dict[str, Any]:
    """Apply every recorded response not yet applied; on the writer of record."""
    desk, gate = _desk_and_gate(rootdir)
    return verbs.apply(desk, machine=machine or None, gate=gate)


def respond(invocation: dict[str, Any], *, rootdir: str = "", machine: str = "") -> dict[str, Any]:
    """Record a response and apply it at once; on the writer of record."""
    desk, gate = _desk_and_gate(rootdir)
    return verbs.respond(desk, invocation, machine=machine or None, gate=gate)


#: the library commands a reference check may run, comma-separated, when the caller names none
LIBRARIES_ENV = "EQUERRY_LIBRARIES"
_NO_DESK = "no desk at that root"  # reading never creates a desk, and never names the path


def _has_desk(rootdir: str) -> bool:
    return (Path(rootdir or DFLT_ROOTDIR).expanduser() / "items").is_dir()


def list_items(*, rootdir: str = "", include_later: bool = False, limit: int = 0) -> list[dict[str, Any]] | dict[str, Any]:
    """The items waiting for the principal's answer, most pressing first (severity, band, newest claim); those put
    off with ``later`` only with ``include_later``; ``limit`` keeps the first N (0: all).
    No desk at the root: ``{"ok": False, "error": ...}``, not an empty list.
    See :func:`equerry.items.open_items`."""
    if limit < 0:
        raise ValueError(f"limit must be 0 or more, not {limit}")
    if not _has_desk(rootdir):
        return {"ok": False, "error": _NO_DESK}
    return items.open_items(mk_desk(rootdir or None), include_later=include_later, limit=limit or None)


def get_item(item_id: str, *, rootdir: str = "") -> dict[str, Any]:
    """One item by id, whatever its state, as ``{found, item}``: what a client reads back
    before it sends a verb (``item`` is ``None`` when there is no such item)."""
    if not _has_desk(rootdir):
        return {"found": False, "item": None, "error": _NO_DESK}
    try:
        return {"found": True, "item": items.get_item(mk_desk(rootdir or None), item_id)}
    except (KeyError, ValueError) as exc:  # the message names the id, never the desk's path
        return {"found": False, "item": None, "error": str(exc.args[0])}

def decision_stats(*, rootdir: str = "", since: str = "", quick_seconds: float = telemetry.DFLT_QUICK_S) -> dict[str, Any]:
    """How the principal has been answering, from the desk's event log: latency, verbs,
    acceptance and quick answers by action class and surface, and the longest run of
    accepts (``since``: an ISO time in UTC). Read only. See :mod:`equerry.telemetry`."""
    root = Path(rootdir or DFLT_ROOTDIR).expanduser()
    if not (root / "events").is_dir():
        return {"ok": False, "error": "no desk event log at that root"}  # reading never creates a desk
    rows = telemetry.decisions(telemetry.read_log(root))
    return {"ok": True, **telemetry.decision_stats(rows, quick_s=quick_seconds, since=since or None)}


def team_log(log: str, line: dict[str, Any] | str, *, team: str = "", records: str = "") -> dict[str, Any]:
    """Append a validated line (an object, or its JSON text) to a team's ``coverage``, ``growth`` or ``exams`` log. See :func:`equerry.teams.log_line`."""
    if isinstance(line, str):
        try:
            line = _loads(line)
        except (ValueError, RecursionError) as exc:
            return {"ok": False, "problems": [f"line: not JSON ({_why(exc)})"]}
        if not isinstance(line, dict):
            return {"ok": False, "problems": ["line: a JSON object"]}
    return teams.log_line(log, line, team=team, records=records)


def _json_object(text: dict[str, Any] | str, name: str) -> tuple[dict[str, Any], str]:
    """An object, or its JSON text (empty means ``{}``), as ``(object, problem)``."""
    if isinstance(text, str):
        try:
            text = _loads(text) if text.strip() else {}
        except (ValueError, RecursionError) as exc:
            return {}, f"{name}: not JSON ({_why(exc)})"
    if not isinstance(text, dict):
        return {}, f"{name}: a JSON object"
    return text, ""


def _load_table(path: str):
    """The consent table at ``path``, or ``(None, problem)``: a problem names the kind of fault, never a line of the file."""
    try:
        return consent.load_table(path), ""
    except OSError as exc:
        return None, f"table: cannot read ({type(exc).__name__})"
    except UnicodeDecodeError:
        return None, "table: not UTF-8 text"
    except consent.ConsentError as exc:
        return None, f"table: {getattr(exc, 'safe', None) or exc}"


def _consent_inputs(*, args: Any, facts: Any, layers: Any, table: str) -> tuple[dict[str, Any], str]:
    """What the consent verbs pass on, read from objects or JSON text, as ``(keyword arguments, problem)``."""
    parsed = {name: _json_object(value, name) for name, value in (("args", args), ("facts", facts), ("layers", layers))}
    if problem := next((p for _, p in parsed.values() if p), ""):
        return {}, problem
    chosen = None
    if table:
        chosen, problem = _load_table(table)
        if problem:
            return {}, problem
    return {"args": parsed["args"][0], "facts": parsed["facts"][0], "table": chosen,
            "layers": list(parsed["layers"][0].items())}, ""


def consent_decide(action: str, *, args: dict[str, Any] | str = "", facts: dict[str, Any] | str = "",
                   layers: dict[str, Any] | str = "", table: str = "") -> dict[str, Any]:
    """What the consent table says about one action: the same function the desk calls, for skills and hooks.

    ``args`` are the raiser's words, which never decide a class. ``facts`` are what the CALLER
    resolved itself from the forge or its own records (``owner``, ``repo``, ``visibility``, ...): a hook
    must never copy the raiser's request into ``facts``, or the verdict is only as honest as that
    request. ``layers`` are the narrowing layers, ``{"letter:legal": {"reversible": "ask_first"}}``
    (a team's letter, a host's block): they can only tighten. It does not read a desk's ``gate.json``: pass the same table and layers. Each of the three is an object or its
    JSON text. ``table`` is the path of an instance's consent file (empty: the shipped default).

    Gives the class, the setting, where the setting came from, the rule that classified the action and
    its reversibility; routing (``auto`` or ``shown``) needs a representative's risk reading and stays
    with the caller. A refusal is ``{"ok": false, "error": ...}``: check ``ok`` (the exit status
    says nothing), and treat anything but ``ok`` with ``setting`` ``allowed`` as not allowed.
    See :func:`equerry.consent.decide`.
    """
    given, problem = _consent_inputs(args=args, facts=facts, layers=layers, table=table)
    if problem:
        return {"ok": False, "error": problem}
    try:
        verdict = consent.decide(action, **given)
    except consent.ConsentError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "action": str(action), "class": verdict.action_class, "setting": verdict.setting,
            "from": verdict.source, "rule": verdict.classified_by, "reversibility": verdict.reversibility}


def consent_rule(action: str, *, table: str = "", facts: dict[str, Any] | str = "",
                 layers: dict[str, Any] | str = "") -> dict[str, Any]:
    """Draft the saved rule that would always allow an action on its target, for the principal to add by hand.

    Only the principal adds it, by editing the consent file: an agent, a skill or a hook shows the draft
    and never pastes it. ``table`` is the file the rule is for, because a draft is refused when it would
    outrank a stricter rule in there; ``default`` names the shipped table. Takes ``facts`` and ``layers``
    as ``consent-decide`` does, never the raiser's ``args``, and writes nothing. Gives the ``rule``, its ``yaml`` (an entry for the file's
    ``rules:`` list, in the place of an empty ``[]``), what it ``covers`` (every action of the class on
    that target), the setting ``now`` and ``with_rule``, the two ``on_a_desk`` whose gate keeps the
    shipped table as its floor (with these facts resolved and without), ``desk_refuses`` when such a
    desk would stop at the changed file, the table it was ``judged_against``, ``leaves_open``: what to
    know about the rule and the publication check (without ``egress`` in ``facts`` the rule does not ask
    for it), and ``not_ascii``: facts whose letters may look like others or like nothing, escaped, to
    read before adding the rule.
    ``{"ok": false, "error": ...}`` when there is no rule to draft. See :func:`equerry.saved_rules.draft_rule`.
    """
    if not table:
        return {"ok": False, "error": "table: name the consent file the rule is for, or `default` for the shipped table"}
    given, problem = _consent_inputs(args="", facts=facts, layers=layers, table="" if table == "default" else table)
    if problem:
        return {"ok": False, "error": problem}
    given.pop("args")
    try:
        return {"ok": True, **saved_rules.draft_rule(action, **given)}
    except consent.ConsentError as exc:
        return {"ok": False, "error": str(exc)}


def team_roster(root: str = ".", *, team: str = "") -> list[dict[str, Any]]:
    """The register of a repository's team primitives, generated from their frontmatter."""
    return teams.roster(root, team=team)


def _libraries(libraries: str) -> tuple[str, ...]:
    """The library commands a check may run: the argument, else ``$EQUERRY_LIBRARIES``, comma-separated."""
    return tuple(name.strip() for name in (libraries or os.environ.get(LIBRARIES_ENV, "")).split(",") if name.strip())


def team_refs(root: str = ".", *, team: str = "", teams_dir: str = "teams", libraries: str = "") -> dict[str, Any]:
    """A team's reference cards (``<teams_dir>/<team>/references/<slug>.md``), read from their frontmatter and
    checked; writes nothing: ``{ok, cards, legacy, problems, due, notes}``. ``problems`` lists a card whose
    frontmatter breaks the contract (``ReferenceCard``), missing a section, whose original is missing, or a team
    index whose generated rows differ from the cards (then run ``team-refs-index``); ``due`` the cards whose
    recheck date has passed; ``legacy`` the reference files that are not cards (never a problem). ``libraries``:
    the library commands, comma-separated, that an ``original: <library>:<id>`` may be asked of (``<library>
    path <id>``: exit 0 found, 1 not found); empty reads ``$EQUERRY_LIBRARIES``, and a library not named is left
    unchecked (a note). See :mod:`equerry.refs`."""
    resolver = functools.partial(refs.resolve_original, libraries=_libraries(libraries))
    return refs.check(root, team=team, teams_dir=teams_dir, resolver=resolver)


def team_refs_index(root: str = ".", *, team: str = "", teams_dir: str = "teams") -> dict[str, Any]:
    """Rewrite the generated region of a team's ``references/README.md`` from its cards (``team`` empty: every
    team that has cards or already has the region). Only that region changes; a file whose markers are duplicated or unpaired is refused
    and left alone. Returns ``{"ok": bool, "indexes": [{ok, path, changed | problem}]}``."""
    names = [team] if team else refs.indexed_teams(root, teams_dir=teams_dir)
    written = [refs.write_index(root, team=name, teams_dir=teams_dir) for name in names]
    return {"ok": all(one["ok"] for one in written), "indexes": written}


def team_exams(root: str = ".", *, team: str = "", teams_dir: str = "teams", records: str = "", model: str = "") -> dict[str, Any]:
    """Where each rostered primitive stands in the exam registry: its last result of each kind, and the ids with
    no cases yet, never examined, with cases written and never run, examined only at another version, or
    (``model`` given) never on that model; also the logged subjects no roster names, and unreadable rosters.
    Reads the rosters under ``<root>/<teams_dir>`` and the exam logs under ``records``; writes nothing.
    See :func:`equerry.teams.exam_standing`."""
    return teams.exam_standing(root, team=team, teams_dir=teams_dir, records=records, model=model)


def gate_check(*, rootdir: str = "") -> dict[str, Any]:
    """The desk's gate as this machine reads it, for a person checking why items are held: whether there is one,
    its writer of record, the teams with a letter, each team whose letter cannot be read with the reason (their
    items are judged off), and the layers this machine's latch keeps from earlier gates. Reading the gate latches
    it, as every verb does. A gate that cannot be used: ``{"ok": False, "error": ...}``, naming the fault."""
    if not _has_desk(rootdir):
        return {"ok": False, "error": _NO_DESK}
    try:
        _, gate = _desk_and_gate(rootdir)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    if gate is None:
        return {"ok": True, "gate": False}
    return {"ok": True, "gate": True, "writer": gate.writer, "teams": sorted(gate.letters or {}),
            "unreadable": dict(gate.unreadable), "held_layers": [name for name, _ in gate.held_layers]}


def attempt(item_id: str, *, by: str, rootdir: str = "", machine: str = "") -> dict[str, Any]:
    """Claim an item's action before performing it: ``{ok, reason, action, before}``
    (and ``option``, the id of the option the principal chose, when one was named; ``before``: earlier handouts of the same action on this item, to check before acting again). Perform
    exactly ``action`` and only on ``ok``; the command exits nonzero on a refusal, which
    is logged on the desk. See :func:`equerry.verbs.attempt`."""
    desk, gate = _desk_and_gate(rootdir)  # the desk's gate judges unrouted items and edits
    out = verbs.attempt(desk, item_id, by=by, gate=gate, machine=machine or None)
    named = {} if out["option"] is None else {"option": out["option"]}
    return {"ok": out["ok"], "reason": out["reason"], "action": out["action"], **named, "before": out["before"]}

def record_outcome(item_id: str, *, text: str, met: str, by: str, rootdir: str = "", machine: str = "") -> dict[str, Any]:
    """Record what came of a decision against its expectation (``met``: yes, partly, no or unclear), once;
    on the writer of record. ``{ok: False, error}`` (exit 3) when there is no such item, no expectation, or
    another outcome already. See :func:`equerry.verbs.record_outcome`."""
    if not _has_desk(rootdir):
        return {"ok": False, "error": _NO_DESK}
    try:
        out = verbs.record_outcome(mk_desk(rootdir or None), item_id, text=text, met=met, by=by, machine=machine or None)
    except (KeyError, ValueError, contract.ValidationError, verbs.NotWriterOfRecord, RuntimeError) as exc:
        return {"ok": False, "error": str(exc.args[0])}  # the message names the item, never the desk's path
    return {"ok": True, "item": out["item"]["id"], "expectation": out["item"]["expectation"]}


def expectations_due(*, rootdir: str = "") -> list[dict[str, Any]] | dict[str, Any]:
    """The decisions whose expectation is due and has no outcome yet, the longest due first.
    See :func:`equerry.items.expectations_due`."""
    if not _has_desk(rootdir):
        return {"ok": False, "error": _NO_DESK}
    return items.expectations_due(mk_desk(rootdir or None))


TOOLS = [validate_file, kinds, list_items, get_item, submit, record, apply, respond, attempt, record_outcome,
         expectations_due, decision_stats, team_log, team_roster, team_refs, team_refs_index, team_exams, consent_decide,
         consent_rule, gate_check]
