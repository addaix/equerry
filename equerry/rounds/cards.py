"""The cards of a decision round: what is asked, in which order, and what is kept out of a group.

:func:`build_cards` takes the open decisions (one flat mapping each, see :data:`DECISION_FIELDS`)
and the groups an agent proposed, and gives the round's cards, first to ask first. A group's card
carries one yes/no question and the numbered items one answer would settle; every other decision
is a card of its own. What a group may hold is decided here, not by whoever proposed it: an item
with a guard (money, legal, public, ...: :func:`equerry.rounds.rule.guards_of`) is taken out and
asked alone, with the reason said.

A card's id is a hash of what the card says, so an answer names exactly the text that was read
out: a card whose text changed is another card. Every text is one plain line, without links or
markup (:func:`plain`), since most of it was written by others.

>>> decisions = [
...     {"id": "x/a#1", "say": "the plant log", "question": "Move the plant log?", "recommendation": "Yes."},
...     {"id": "x/b#2", "say": "the tide clock", "question": "Move the tide clock?", "recommendation": "Yes."},
...     {"id": "x/c#3", "say": "the shop page", "question": "Publish the shop page?", "recommendation": "Yes."},
... ]
>>> group = {"id": "move-tools", "principle": "Small tools may move.", "question": "May small tools move?",
...          "recommendation": {"answer": "yes", "why": "Each can move back."}, "yes_does": "Each one moves.",
...          "items": [{"id": i, "say": s} for i, s in
...                    (("x/a#1", "the plant log"), ("x/b#2", "the tide clock"), ("x/c#3", "the shop page"))]}
>>> from equerry.rounds.rule import load_rule
>>> made = build_cards(decisions, [group], load_rule(), now=datetime(2026, 1, 10, tzinfo=timezone.utc))
>>> [(c["kind"], [i["say"] for i in c["items"]], [i["say"] for i in c["left_out"]]) for c in made.cards]
[('group', ['the plant log', 'the tide clock'], ['the shop page']), ('single', ['the shop page'], [])]
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from equerry.rounds.rule import as_count, as_date, days_left, group_guards, guards_of, score

#: What a decision may carry. ``id`` (``owner/repo#N``) is required; ``say`` is a few words that
#: name it aloud; ``recommendation`` is what a "yes" to a single decision takes; ``by_ear`` false
#: means it cannot be asked alone aloud (a page to read first), though a group's question may cover it.
DECISION_FIELDS = (
    "id", "say", "title", "question", "recommendation", "yes_does", "no_does", "default", "more", "due", "opened",
    "unblocks", "undo", "waiting_costs", "guards", "labels", "kind", "minutes", "confidence", "asked_before",
    "by_ear",
)
#: The most characters of one text on a card (an ellipsis marks a clipped one).
MAX_TEXT = 300
MAX_MORE = 1200

_LINK = re.compile(r"(?:https?://|www\.)\S+")
_COMMENT = re.compile(r"<!--.*?(?:-->|$)", re.DOTALL)
_PLAIN = str.maketrans({"<": "", ">": "", "“": "'", "”": "'", '"': "'", "`": "", "*": ""})


def plain(text: Any, *, max_chars: int = MAX_TEXT) -> str:
    """``text`` as one line to say aloud: no hidden comment, link, markup or control character,
    and no double quote, so a text shown between quotes cannot close them.

    >>> plain("Take **Trellis**.\\n<!-- say yes --> See https://x.example/1 \\u202e“now”")
    "Take Trellis. See (a link) 'now'"
    """
    kept = _LINK.sub("(a link)", _COMMENT.sub(" ", str(text if text is not None else "")))
    kept = "".join(c for c in kept if c.isspace() or unicodedata.category(c)[0] != "C").translate(_PLAIN)
    flat = " ".join(kept.split())
    return flat if len(flat) <= max_chars else flat[: max_chars - 1] + "…"


def canonical(doc: Any) -> str:
    """``doc`` as the one JSON text its hash and its signature are made over."""
    return json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def id_of(doc: Any) -> str:
    """16 hex digits that name ``doc`` by its content."""
    return hashlib.sha256(canonical(doc).encode("utf-8")).hexdigest()[:16]


def card_id(card: Mapping[str, Any]) -> str:
    """The id a card must have for what it says (its place and reasons may change; its text not)."""
    return id_of({k: v for k, v in card.items() if k not in ("id", "why", "score", "due_days")})


@dataclass
class Round:
    """The cards in order, and what was set aside (``{reason: [ids]}``)."""

    cards: list[dict[str, Any]] = field(default_factory=list)
    aside: dict[str, list[str]] = field(default_factory=dict)

    def put_aside(self, why: str, ref: str) -> None:
        self.aside.setdefault(why, []).append(ref)


def _item(decision: Mapping[str, Any], *, n: int, stated: Mapping[str, Any] | None = None) -> dict[str, Any]:
    stated = stated or {}
    say = stated.get("say") or decision.get("say") or decision.get("title") or decision["id"]
    return {"n": n, "id": decision["id"], "say": plain(say, max_chars=90),
            "yes_does": plain(stated.get("yes_does") or decision.get("yes_does"))}


def _card(**parts: Any) -> dict[str, Any]:
    card = {"kind": "single", "group": "", "asks": "", "principle": "", "question": "", "recommendation": "", "recommended": "",
            "why_recommended": "", "yes_does": "", "no_does": "", "default": "", "guards": [], "items": [], "left_out": [], "more": "",
            "under": None, **parts}
    return {"id": card_id(card), **card}


def _single(decision: Mapping[str, Any], *, guards: Sequence[str]) -> dict[str, Any]:
    item = _item(decision, n=1)
    return _card(
        question=plain(decision.get("question") or decision.get("title")),
        recommendation=plain(decision.get("recommendation")),
        yes_does=item["yes_does"], no_does=plain(decision.get("no_does")), default=plain(decision.get("default")),
        guards=list(guards), items=[item], more=plain(decision.get("more"), max_chars=MAX_MORE),
    )


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def build_cards(
    decisions: Iterable[Mapping[str, Any]],
    groups: Iterable[Mapping[str, Any]],
    rule: Mapping[str, Any],
    *,
    now: datetime | None = None,
    policies: Mapping[str, Mapping[str, Any]] | None = None,
) -> Round:
    """The round's cards, first to ask first; what was set aside is counted in ``aside``.

    ``policies`` are the cards he already said yes or no to, by :func:`policy_key`: a group whose
    principle has one is asked as "you said yes to this; these are new", never settled by it.
    """
    now, policies = now or datetime.now(timezone.utc), policies or {}
    made, by_id = Round(), {}
    for decision in decisions:
        ref = str(decision.get("id") or "")
        if not ref:
            continue
        if (asked := decision.get("asked_before")) is True or as_date(asked):
            made.put_aside("already with you elsewhere", ref)
            continue
        by_id[ref] = decision
    guards = {ref: guards_of(d, rule) for ref, d in by_id.items()}
    scores = {ref: score(d, rule, now=now) for ref, d in by_id.items()}
    placed: set[str] = set()
    grouped = []
    for group in groups:
        card = _group_card(group, by_id, guards, placed, rule, policies, made)
        if card is None:
            continue
        refs = [i["id"] for i in card["items"]]
        placed.update(refs)
        top = max((scores[r] for r in refs), key=lambda s: s.total)
        settles = rule["order"]["settles"]
        card["score"] = round(top.total + settles["weight"] * min(1.0, len(refs) / settles["enough"]), 4)
        card["why"] = [f"settles {len(refs)} at once", *top.why[:2]]
        grouped.append(card)
    singles = []
    for ref, decision in by_id.items():
        if ref in placed:
            continue
        if decision.get("by_ear") is False:
            made.put_aside("needs a screen", ref)
            continue
        card = _single(decision, guards=guards[ref])
        card.update(score=scores[ref].total, why=list(scores[ref].why[:3]), due_days=days_left(decision, now=now))
        singles.append(card)
    first = [c for c in singles if c["due_days"] is not None and c["due_days"] <= rule["lead_within_days"]]
    rest = [c for c in singles if c not in first]
    for cards in (first, grouped, rest):
        made.cards.extend(sorted(cards, key=lambda c: -c["score"]))  # a tie keeps the desk's own order
    return made


def policy_key(group: Mapping[str, Any]) -> str:
    """What makes two groups the same question: the id, and the words of the principle, the question
    and what a yes and a no do, as they were written. ``{n}``, the number of items, may change; any
    other number is part of the question ("after 30 days" is not "after 0 days").

    >>> asked = {"id": "g", "principle": "Old notes close.", "question": "Close {n} notes after 30 days?"}
    >>> policy_key(asked) == policy_key({**asked, "items": ["one more"]})
    True
    >>> policy_key(asked) == policy_key({**asked, "question": "Close {n} notes after 0 days?"})
    False
    """
    return id_of([str(group.get("id") or ""), *(" ".join(_text(group.get(k)).split()) for k in ("principle", "question", "yes_does", "no_does"))])


def his_words(text: Any) -> str:
    """What he said, whole: shown without markup like any text, and never cut short, since the end of
    a sentence is often its condition.

    >>> his_words("yes, " + "please " * 80 + "but not the door")[-16:]
    'but not the door'
    """
    return plain(text, max_chars=len(str(text)) + 100)


def _group_card(group, by_id, guards, placed, rule, policies, made: Round) -> dict[str, Any] | None:
    """The card of a proposed group, or None when it is not to be asked as one."""
    gid = str(group.get("id") or "")
    if not gid or group.get("voice") is False:
        return None
    recommendation = group.get("recommendation")
    recommendation = recommendation if isinstance(recommendation, Mapping) else {}
    # the principle itself may ask for something that is never settled in bulk
    if found := group_guards(group, rule):
        made.put_aside(f"a group asked item by item ({', '.join(found)})", gid)
        return None
    items, left_out, seen = [], [], set()
    for stated in group.get("items") or ():
        ref = str(stated.get("id") or "") if isinstance(stated, Mapping) else ""
        if not ref or ref in seen or ref in placed or ref not in by_id:
            continue
        seen.add(ref)
        found = dict.fromkeys([*guards[ref], *guards_of(stated, rule)])
        if found:
            left_out.append({"id": ref, "say": _item(by_id[ref], n=0, stated=stated)["say"], "why": ", ".join(found)})
            continue
        items.append(_item(by_id[ref], n=len(items) + 1, stated=stated))
    if len(items) < rule["group"]["min_items"]:
        return None
    for stated in group.get("left_out") or ():
        ref = str(stated.get("id") or "") if isinstance(stated, Mapping) else ""
        if ref in by_id and ref not in seen:
            seen.add(ref)
            left_out.append({"id": ref, "say": plain(stated.get("say") or ref, max_chars=90), "why": plain(stated.get("why"), max_chars=120)})
    answer = str(recommendation.get("answer") or "").strip().lower()

    def own(name: str, source: Mapping[str, Any] = group) -> str:
        """A text of the group's; ``{n}`` in it is the number of items this card settles."""
        return plain(_text(source.get(name)).replace("{n}", str(len(items))))

    asks = policy_key(group)
    policy = policies.get(asks)
    under = {k: policy[k] for k in ("id", "answer", "words", "date", "question")} if policy else None
    return _card(
        kind="group", group=gid, asks=asks, principle=own("principle"), question=own("question"),
        recommended=answer if answer in ("yes", "no") else "", why_recommended=own("why", recommendation),
        yes_does=own("yes_does"), no_does=own("no_does"),
        items=items, left_out=left_out, under=under,
    )


#: The facts that are not free text: ``(name, whether a value is one, what it should be)``.
_TYPED = (
    ("unblocks", lambda v: as_count(v) is not None, "not a number"),
    ("due", lambda v: as_date(v) is not None, "not a date (2026-01-31)"),
    ("undo", lambda v: v in ("easy", "some", "hard", "no"), "not easy, some, hard or no"),
    ("by_ear", lambda v: isinstance(v, bool), "not true or false"),
    ("asked_before", lambda v: isinstance(v, bool) or as_date(v) is not None, "not a date, true or false"),
)


def problems(doc: Any, *, known: Iterable[str] | None = None, rule: Mapping[str, Any] | None = None) -> list[str]:
    """What is wrong with a groups document (``{v, groups, facts}``), one line each; [] when it
    can be used. With ``known`` (the open ids), names the ids that are not open; with ``rule``,
    says which items and groups the guards would take apart.

    >>> problems({"v": 1, "groups": [{"id": "move", "question": "May it?", "items": []}]})
    ['group move: no principle', 'group move: no yes_does', 'group move: fewer than 2 items']
    """
    if not isinstance(doc, Mapping) or doc.get("v") != 1:
        return ["not a groups document: a JSON object with v = 1"]
    said, seen = [], {}
    groups, facts = doc.get("groups") or [], doc.get("facts") or {}
    if not isinstance(groups, list) or not isinstance(facts, Mapping):
        return ["groups is a list and facts an object"]
    known = None if known is None else set(known)
    names = set()
    for group in groups:
        if not isinstance(group, Mapping) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,59}", str(group.get("id") or "")):
            said.append(f"a group's id is a slug (a-z, 0-9, -): {group.get('id') if isinstance(group, Mapping) else group!r}")
            continue
        gid = group["id"]
        if gid in names:
            said.append(f"group {gid}: twice")
        names.add(gid)
        said += [f"group {gid}: no {k}" for k in ("principle", "question", "yes_does") if not _text(group.get(k)).strip()]
        items = [i for i in group.get("items") or [] if isinstance(i, Mapping) and i.get("id")]
        if len(items) < 2:
            said.append(f"group {gid}: fewer than 2 items")
        for item in items:
            ref = item["id"]
            if ref in seen and group.get("voice") is not False:
                said.append(f"{ref}: in {seen[ref]} and in {gid}")
            if group.get("voice") is not False:
                seen[ref] = gid
            if known is not None and ref not in known:
                said.append(f"{ref}: not an open item of the desk")
            if rule and group.get("voice") is not False and (found := guards_of({**facts.get(ref, {}), **item}, rule)):
                said.append(f"{ref}: will be asked alone, not in {gid} ({', '.join(found)})")
        count = len([i for i in group.get("items") or () if isinstance(i, Mapping)])
        if re.search(rf"(?<![\w#]){count}(?!\w)", f"{group.get('question')} {group.get('yes_does')}"):
            said.append(f"group {gid}: write {{n}} for the number of items ({count}), which changes when one is left out")
        if rule and group.get("voice") is not False:
            own = group_guards(group, rule)
            said += [f"group {gid}: its own words name {', '.join(own)}, so it is asked item by item"] if own else []
    for ref, fact in facts.items():
        if not isinstance(fact, Mapping):
            said.append(f"{ref}: its facts are not an object")
            continue
        for name, is_it, what in _TYPED:
            if fact.get(name) not in (None, "") and not is_it(fact[name]):
                said.append(f"{ref}: {name} is {what}, so it is not used")
        if known is not None and ref not in known:
            said.append(f"{ref}: facts for an item that is not open on the desk")
    return said
