"""Drafting a saved rule: what "always allow this" would say, for the principal to add by hand.

:func:`draft_rule` takes an action the table asks about and gives the narrowest rule that would allow
it, as YAML for the instance's consent file, with what the rule covers and the setting it would give.
It reads and returns; nothing here writes a table. Only the principal adds a rule, by editing the file
(``docs/consent-table.md``): no agent, skill or hook pastes a draft.

A rule matches a class and facts about the target, never the action's name, so it covers every action
of that class on that target. The most specific rule wins, so a new rule can also outrank a stricter
one the principal wrote. A draft is therefore refused rather than shown when it would say more than
the caller resolved:

- no fact names the target, or a fact given cannot be written in a condition or read back from the
  YAML as the same text;
- the publication check was asked about the action and did not pass it (the ``egress`` fact), or
  another fact has almost that name;
- the class of the action is undecided, or is one a rule is too wide for (:data:`NOT_DRAFTED`);
- it would outrank a stricter rule of the table that the matched facts do not rule out.

>>> facts = {"repo": "acme/docs", "owner": "acme", "visibility": "public"}
>>> d = draft_rule("release", facts=facts)
>>> d["rule"]["match"]
"owner == 'acme' and repo == 'acme/docs' and visibility == 'public'"
>>> d["now"]["setting"], d["with_rule"]["setting"], d["on_a_desk"]
('ask_first', 'allowed', {'with_facts': 'ask_first', 'without_facts': 'ask_first'})
>>> draft_rule("set_secret", facts=facts)
Traceback (most recent call last):
...
equerry.consent.ConsentError: secret_or_account_change is off for this action: the principal does it by hand
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Mapping
from dataclasses import replace
from datetime import date, timedelta
from itertools import count
from typing import Any

import yaml

from equerry import consent
from equerry.consent import ConsentError, Table, Verdict, decide, default_table, stricter, table_from_text

#: The facts that name a target: a draft needs at least one.
TARGET_FACTS = ("repo", "recipient", "target")
#: Classes with no draft, each with the reason.
NOT_DRAFTED = {
    "unknown": "no classification rule recognises the action, so a rule would cover every such action",
    "spend": "a rule has no limit on the amount, so it would allow any spending on the target",
    "delete": "a rule would allow every deletion on the target, and a deletion is not undone",
    "grant_permission": "a permission is a standing consent already; each widening is asked",
    "secret_or_account_change": "a rule would cover secrets, billing, membership and authentication together",
}
NO_CHECK = ("this rule does not ask for the publication check (egress): by itself it also allows an action the check stops. Where "
            "the gate resolves egress for this action, draft with egress: pass to ask for a passed check")
NEEDS_CHECK = "this rule allows nothing where the gate does not resolve egress for the action"
WIDER = "{} allows this action without asking for the publication check, also when the check stops it"
#: The ``review_by`` date a draft carries, in days from today. It is a note to the principal: no code
#: ends a rule on that day.
REVIEW_DAYS = 90
BY_HAND = "only the principal adds this rule, by editing the consent file; an agent, a skill or a hook never does"


def draft_rule(action: str, *, facts: Mapping[str, Any] | None = None, table: Table | None = None,
               layers: Iterable[tuple[str, Mapping[str, Any]]] = (), today: date | None = None,
               review_days: int = REVIEW_DAYS) -> dict[str, Any]:
    """The narrowest saved rule that allows ``action`` on the target ``facts`` name.

    ``facts`` are what the caller resolved itself, as for :func:`equerry.consent.decide`, and the rule
    matches every one of them, so it ends when one changes. What the raiser says (``args``) is not
    taken at all. ``table`` is the one the rule is for: only its own stricter rules are seen.

    Gives ``rule`` (its fields), ``yaml`` (an entry for the file's ``rules:`` list), ``covers`` (in
    words), ``now`` and ``with_rule`` (``{setting, from}`` without and with it; when ``with_rule`` is not
    ``allowed``, its ``from`` names the layer or the rule that holds it), ``on_a_desk`` (the setting on
    a desk with its own gate, where the shipped table stays the floor, when its ``forge_targets`` and
    ``egress_targets`` resolve these facts and when it has none; one that resolves some of them falls between the two),
    ``desk_refuses`` (whether a desk that has read this table before
    refuses the file with the rule in it, as looser, until the principal removes its latch),
    ``judged_against`` (the table's name), ``leaves_open`` (what the principal should know about the
    rule and the publication check, in words: whether the rule asks for it, and what else allows the action without it), ``not_ascii`` (the facts with letters beyond ASCII, escaped:
    some look like others, or like nothing) and ``by_hand``.

    Raises :class:`~equerry.consent.ConsentError` when there is no rule to draft.
    """
    table, today, layers = table or default_table(), consent._as_day(today), list(layers)
    facts = {k: v.lower() if isinstance(v, str) else v for k, v in (facts or {}).items() if not _blank(v)}

    def verdict(with_table: Table, given: Mapping[str, Any] | None = facts) -> Verdict:
        return decide(action, table=with_table, facts=given, layers=layers, today=today)

    now = verdict(table)
    cls = now.action_class
    held = {**facts, "egress": "hold"}
    if now.setting == "allowed":
        anyway = verdict(table, held)
        why = "; " + WIDER.format(_names(anyway, table)) if "egress" in facts and anyway.setting == "allowed" else ""
        raise ConsentError(f"the action is allowed already ({now.source}){why}")
    if now.setting == "off":
        raise ConsentError(f"{cls} is off for this action: the principal does it by hand")
    maybe = {c for c, _ in consent.classify(action, consent.namespace(None, facts, table=table), table=table)}
    if len(maybe) > 1:
        raise ConsentError(f"the class of this action is undecided ({', '.join(sorted(maybe))}): resolve the facts that decide it")
    if any(k != "egress" and _spelled_like_egress(k) for k in facts):
        raise ConsentError("a fact is named almost like egress, so the rule would not read as what it matches: name it egress")
    unchecked = "egress" not in facts
    if not unchecked and not (isinstance(facts["egress"], str) and consent._norm(facts["egress"]) == "pass"):
        raise ConsentError("egress, what the publication check said of this action, is not pass, so no rule is drafted from it")
    if cls in NOT_DRAFTED:
        raise ConsentError(f"no draft for {cls}: {NOT_DRAFTED[cls]}")
    if not any(isinstance(facts.get(k), str) for k in TARGET_FACTS):
        raise ConsentError(f"no resolved fact names the target ({', '.join(TARGET_FACTS)}), so a rule would cover all of {cls}")
    if extra := sorted(str(k) for k in set(facts) - table.facts):
        raise ConsentError(f"{len(extra)} of the facts given are not facts of the table, so no rule can match them")
    named = " and ".join(f"{k} == {_literal(k, v)}" for k, v in sorted(facts.items()))

    digest = hashlib.sha256(f"{cls} {named}".encode()).hexdigest()[:8]
    target = next(facts[k] for k in TARGET_FACTS if isinstance(facts.get(k), str))
    base = re.sub(r"[^a-z0-9]+", "-", f"{cls}-{target}").strip("-")[:50].strip("-")
    taken = {r["id"] for r in table.rules}  # an earlier draft of the same rule, revoked since or still held by a layer
    if any(r["id"].startswith(f"{base}-{digest}") and consent._active(r, today) for r in table.rules):
        raise ConsentError(f"the table has this rule already ({now.source} holds the action)")
    note = f"every {cls} action on this target" + (
        ", also one the publication check stops" if unchecked else " that the publication check passes")
    ids = (f"{base}-{digest}{n and f'-{n}' or ''}" for n in count())
    rule = {"id": next(i for i in ids if i not in taken), "class": cls, "match": named, "setting": "allowed", "added": today,
            "review_by": today + timedelta(days=review_days), "note": note}
    text = yaml.safe_dump([rule], sort_keys=False, allow_unicode=True, width=1000)
    whole = f"version: 1\nrules:\n{text}"
    if consent.read_yaml(whole)["rules"] != [rule]:
        raise ConsentError("a fact holds text that does not come back the same from YAML")
    (added,) = table_from_text(whole, source=table.source, base=table).rules
    if over := _outranked(added, table, facts=facts, today=today):
        raise ConsentError(f"the rule would outrank a stricter one of the table ({', '.join(over)}): that one is the principal's to change")
    wider = replace(table, rules=(*table.rules, added))
    after = verdict(wider)
    shipped = verdict(default_table(), None).setting
    leaves_open = [NO_CHECK if unchecked else NEEDS_CHECK]
    if not unchecked:  # without the layers, which may go
        beside = decide(action, table=wider, facts=held, today=today)
        leaves_open += [WIDER.format(_names(beside, table))] if beside.setting == "allowed" else []
    return {
        "rule": {k: v.isoformat() if isinstance(v, date) else v for k, v in rule.items()},
        "yaml": text,
        "covers": f"every {cls} action where {named}, not only {action}",
        "now": {"setting": now.setting, "from": now.source},
        "with_rule": {"setting": after.setting, "from": after.source},
        "on_a_desk": {"with_facts": stricter(after.setting, shipped),
                      "without_facts": stricter(verdict(wider, None).setting, shipped)},
        "desk_refuses": _reach(wider, cls, layers) != _reach(table, cls, layers),
        "judged_against": table.source,
        "leaves_open": leaves_open,
        "not_ascii": {k: ascii(v)[1:-1] for k, v in sorted(facts.items()) if isinstance(v, str) and not v.isascii()},
        "by_hand": BY_HAND,
    }


def _spelled_like_egress(name: Any) -> bool:
    return str(consent._norm(str(name))).removeprefix("args.").strip() == "egress"


def _names(verdict: Verdict, table: Table) -> str:
    """What gave ``verdict``, in words: a rule of ``table``, or the setting of the class."""
    if any(verdict.source == f"{table.source}#{r['id']}" for r in table.rules):
        return f"the rule {verdict.source}"
    return f"the setting of {verdict.action_class} ({verdict.source})"


def _blank(value: Any) -> bool:
    """Whether the gate reads ``value`` as a fact nobody resolved."""
    return value is None or (isinstance(value, str) and not consent._norm(value))


def _literal(name: str, value: Any) -> str:
    """``value`` in the condition language, which has text without escapes and whole numbers."""
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    if not isinstance(value, str):
        raise ConsentError(f"{name} is not text or a whole number, so no rule can match it")
    if not value.isprintable():
        raise ConsentError(f"{name} holds a character that does not show, so the rule would not read as what it matches")
    for quote in "'\"":
        if quote not in value:
            return f"{quote}{value}{quote}"
    raise ConsentError(f"{name} holds both kinds of quotes, which a condition cannot")


def _outranked(added: Mapping[str, Any], table: Table, *, facts: Mapping[str, Any], today: date) -> list[str]:
    """The ids of the stricter rules of the class that ``added`` would win over on some instance: less
    specific than it, and not surely false wherever it matches."""
    ns = consent.namespace(None, facts, table=table)
    return [r["id"] for r in table.rules
            if r["class"] == added["class"] and consent._active(r, today) and stricter(r["setting"], "allowed") != "allowed"
            and r["match"].specificity < added["match"].specificity and r["match"](ns) is not False]


def _reach(table: Table, cls: str, layers: Iterable[tuple[str, Mapping[str, Any]]]) -> str:
    """The loosest setting a desk's gate can give ``cls`` under ``table`` and ``layers``."""
    return consent.loosest(table, floor=default_table(), layers=layers)[cls]
