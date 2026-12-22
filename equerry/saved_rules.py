"""Drafting a saved rule: what "always allow this" would say, for the principal to add by hand.

:func:`draft_rule` takes an action the table asks about and gives the narrowest rule that would allow
it, as YAML for the instance's consent file, with what the rule covers and the setting it would give.
It reads and returns; nothing here writes a table. Only the principal adds a rule, by editing the file
(``docs/consent-table.md``), and a desk with its own gate is never looser than the shipped table.

A rule matches a class and facts about the target, never the action's name, so it covers every action
of that class on that target. That is why a draft needs a fact that names the target, and why some
classes have none (:data:`NOT_DRAFTED`).

>>> facts = {"repo": "acme/docs", "owner": "acme", "visibility": "public"}
>>> d = draft_rule("release", facts=facts)
>>> d["rule"]["match"]
"owner == 'acme' and repo == 'acme/docs' and visibility == 'public'"
>>> d["now"]["setting"], d["with_rule"]["setting"], d["on_a_desk"]
('ask_first', 'allowed', 'ask_first')
>>> draft_rule("set_secret", facts=facts)
Traceback (most recent call last):
...
equerry.consent.ConsentError: secret_or_account_change is off for this action: the principal does it by hand
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import replace
from datetime import date, timedelta
from typing import Any

import yaml

from equerry.consent import ConsentError, Table, Verdict, decide, default_table, stricter, table_from

#: The facts that name a target: a draft matches at least one.
TARGET_FACTS = ("repo", "recipient", "target")
#: The facts a draft matches when they are resolved, so that it ends when one of them changes.
MATCHED_FACTS = ("owner", *TARGET_FACTS, "visibility", "egress", "label")
#: Classes with no draft, each with the reason.
NOT_DRAFTED = {
    "unknown": "no classification rule recognises the action, so a rule would cover every such action",
    "spend": "a rule has no limit on the amount, so it would allow any spending on the target",
    "delete": "a rule would allow every deletion on the target, and a deletion is not undone",
    "grant_permission": "a permission is a standing consent already; each widening is asked",
}
#: A draft asks to be looked at again after this many days.
REVIEW_DAYS = 90


def draft_rule(action: str, args: Mapping[str, Any] | None = None, *, facts: Mapping[str, Any] | None = None,
               table: Table | None = None, layers: Iterable[tuple[str, Mapping[str, Any]]] = (),
               today: date | None = None, review_days: int = REVIEW_DAYS) -> dict[str, Any]:
    """The narrowest saved rule that allows ``action`` on the target ``facts`` name.

    ``facts`` are what the caller resolved itself, as for :func:`equerry.consent.decide`; ``args`` never
    supply one. Gives ``rule`` (its fields), ``yaml`` (an entry for the file's ``rules:`` list),
    ``covers`` (in words), ``now`` and ``with_rule`` (``{setting, from}`` without and with it), and
    ``on_a_desk``: the setting on a desk with its own gate, where the shipped table, judged without
    facts, stays the floor. When ``with_rule`` is not ``allowed``, a layer or a stricter rule holds it.

    Raises :class:`~equerry.consent.ConsentError` when there is no rule to draft.
    """
    table, today, layers = table or default_table(), today or date.today(), list(layers)
    facts = {k: v.lower() if isinstance(v, str) else v for k, v in (facts or {}).items()}

    def verdict(with_table: Table, given: Mapping[str, Any] | None = facts) -> Verdict:
        return decide(action, args, table=with_table, facts=given, layers=layers, today=today)

    now = verdict(table)
    cls = now.action_class
    if now.setting == "allowed":
        raise ConsentError(f"the action is allowed already ({now.source})")
    if now.setting == "off":
        raise ConsentError(f"{cls} is off for this action: the principal does it by hand")
    if cls in NOT_DRAFTED:
        raise ConsentError(f"no draft for {cls}: {NOT_DRAFTED[cls]}")
    matched = {k: facts[k] for k in MATCHED_FACTS if k in table.facts and isinstance(facts.get(k), str) and facts[k]}
    if not set(matched) & set(TARGET_FACTS):
        raise ConsentError(f"no resolved fact names the target ({', '.join(TARGET_FACTS)}), so a rule would cover all of {cls}")
    named = " and ".join(f"{k} == {_quoted(v)}" for k, v in matched.items())
    target = next(matched[k] for k in TARGET_FACTS if k in matched)
    rule = {"id": _new_id(f"{cls}-{target}", {r["id"] for r in table.rules}), "class": cls, "match": named,
            "setting": "allowed", "added": today, "by": "principal", "review_by": today + timedelta(days=review_days),
            "note": f"every {cls} action on this target"}
    added = table_from({"version": 1, "rules": [rule]}, source=table.source, base=table).rules
    after = verdict(replace(table, rules=(*table.rules, *added)))
    return {
        "rule": {k: v.isoformat() if isinstance(v, date) else v for k, v in rule.items()},
        "yaml": yaml.safe_dump([rule], sort_keys=False, allow_unicode=True, width=1000),
        "covers": f"every {cls} action where {named}, not only {action}",
        "now": {"setting": now.setting, "from": now.source},
        "with_rule": {"setting": after.setting, "from": after.source},
        "on_a_desk": stricter(after.setting, verdict(default_table(), None).setting),
    }


def _quoted(text: str) -> str:
    """``text`` as a literal of the condition language, which has no escapes."""
    for quote in "'\"":
        if quote not in text:
            return f"{quote}{text}{quote}"
    raise ConsentError("a fact holds both kinds of quotes, which a condition cannot")


def _new_id(text: str, taken: set[str]) -> str:
    """An id from ``text`` that no rule of the table has."""
    base = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60].strip("-")
    n, found = 1, base
    while found in taken:
        n += 1
        found = f"{base}-{n}"
    return found
