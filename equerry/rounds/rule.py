"""The rule of a decision round, read from data: the order, the guards, what counts as a yes.

The shipped file is ``equerry/data/decision-rounds.yaml``; :func:`load_rule` lays an instance's
own file over it, key by key. Nothing here knows an item's text beyond the words it is asked to
look for, and every score can say which criteria made it (:func:`score`).

>>> rule = load_rule()
>>> now = datetime(2026, 1, 10, tzinfo=timezone.utc)
>>> late = {"id": "a", "due": "2026-01-11", "opened": "2025-12-01"}
>>> fresh = {"id": "b", "opened": "2026-01-10"}
>>> score(late, rule, now=now).total > score(fresh, rule, now=now).total
True
>>> score(late, rule, now=now).why[0]
'due tomorrow'
>>> guards_of({"id": "c", "question": "May the plant log be published?"}, rule)
('public',)
>>> guards_of({"id": "d", "question": "Which colour for the plant log?"}, rule)
()
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date, datetime, timezone  # noqa: F401 -- timezone: the doctest's
from functools import cache
from importlib.resources import files
from pathlib import Path
from typing import Any, NamedTuple

import yaml

#: The words an item states about itself, all searched for guards.
GUARDED_TEXTS = ("say", "title", "question", "recommendation", "yes_does", "no_does", "default", "more", "principle", "why")


def _merge(base: Any, over: Any) -> Any:
    if isinstance(base, Mapping) and isinstance(over, Mapping):
        return {**base, **{k: _merge(base.get(k), v) for k, v in over.items()}}
    return over


def load_rule(path: str | Path | None = None) -> dict[str, Any]:
    """The shipped rule, with the file at ``path`` (when it exists) laid over it key by key."""
    rule = yaml.safe_load(files("equerry").joinpath("data/decision-rounds.yaml").read_text("utf-8"))
    if path is not None and Path(path).expanduser().exists():
        over = yaml.safe_load(Path(path).expanduser().read_text("utf-8")) or {}
        if not isinstance(over, Mapping):
            raise ValueError(f"{path}: a round's rule is a mapping")
        rule = _merge(rule, over)
    return rule


def as_date(value: Any) -> date | None:
    """The day a text (or date) names, else None.

    >>> as_date("2026-01-11T09:00:00Z"), as_date("soon")
    (datetime.date(2026, 1, 11), None)
    """
    if isinstance(value, date):
        return value.date() if isinstance(value, datetime) else value
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def days_left(decision: Mapping[str, Any], *, now: datetime) -> int | None:
    """Days until the decision is due (negative: late), None when it states no date."""
    due = as_date(decision.get("due"))
    return None if due is None else (due - now.date()).days


class Score(NamedTuple):
    """A card's place: the weighted sum, and the reasons that weigh in it, heaviest first."""

    total: float
    why: tuple[str, ...]


def as_count(value: Any) -> int | None:
    """``value`` as a count, or None when it is not one.

    >>> as_count(3), as_count("2"), as_count("many"), as_count(None)
    (3, 2, None, None)
    """
    try:
        return max(0, int(value))
    except (TypeError, ValueError, OverflowError):
        return None


def _due_words(days: int) -> str:
    if days < 0:
        return "its date has passed"
    return {0: "due today", 1: "due tomorrow"}.get(days, f"due in {days} days")


def _level(value: Any, crit: Mapping[str, Any]) -> float:
    return float(crit["levels"].get(str(value), crit["unknown"]))


def score(decision: Mapping[str, Any], rule: Mapping[str, Any], *, now: datetime) -> Score:
    """How early ``decision`` is asked: the rule's criteria, each 0 to 1, times their weights."""
    order, parts = rule["order"], []
    days = days_left(decision, now=now)
    crit = order["deadline"]
    if days is not None:
        parts.append((crit["weight"] * min(1.0, max(0.0, 1 - days / crit["within_days"])), _due_words(days)))
    crit, n = order["unblocks"], as_count(decision.get("unblocks")) or 0
    parts.append((crit["weight"] * min(1.0, n / crit["enough"]), f"{n} thing{'s' * (n != 1)} wait{'s' * (n == 1)} on it"))
    cost = decision.get("waiting_costs")
    crit = order["waiting_costs"]
    parts.append((crit["weight"] * _level(cost, crit), f"waiting costs {cost}" if cost in ("some", "a lot") else ""))
    crit, opened = order["recency"], as_date(decision.get("opened"))
    if opened is not None:
        age = max(0, (now.date() - opened).days)
        parts.append((crit["weight"] * 0.5 ** (age / crit["half_life_days"]), "raised this week" if age <= 7 else ""))
    crit, undo = order["undo"], decision.get("undo")
    parts.append((crit["weight"] * _level(undo, crit),
                  {"hard": "hard to undo", "no": "cannot be undone"}.get(str(undo), "")))
    total = sum(p for p, _ in parts)
    return Score(round(total, 4), tuple(w for p, w in sorted(parts, key=lambda x: -x[0]) if w and p > 0))


@cache
def _pattern(words: tuple[str, ...]) -> re.Pattern | None:
    if not words:
        return None
    alts = []
    for word in words:
        stem = word.rstrip("*").casefold()
        text = re.escape(stem).replace(r"\ ", r"\s+")
        # a currency sign stands against its figure, on either side of it
        alts.append(text if not stem[:1].isalnum() else rf"(?<!\w){text}" + ("" if word.endswith("*") else r"(?!\w)"))
    return re.compile("|".join(alts))


def _texts(decision: Mapping[str, Any]) -> str:
    said = " \n ".join(str(decision.get(name) or "") for name in GUARDED_TEXTS).casefold()
    return said.replace("’", "'")


def guards_of(decision: Mapping[str, Any], rule: Mapping[str, Any]) -> tuple[str, ...]:
    """Why ``decision`` is asked alone: its own ``guards``, and those the rule finds by label,
    kind, how it can be undone, or a word in its text; () when nothing says so."""
    stated = decision.get("guards")
    # a name this rule does not have is still a guard, but its text is never passed on
    found = [str(g) if str(g) in rule["guards"] else "flagged" for g in stated if g] if isinstance(stated, (list, tuple)) else (["escalation"] if stated else [])
    labels, text = set(map(str, decision.get("labels") or ())), _texts(decision)
    for name, spec in rule["guards"].items():
        words = _pattern(tuple(map(str, spec.get("words") or ())))
        if (labels & set(spec.get("labels") or ())
                or str(decision.get("kind")) in (spec.get("kinds") or ())
                or str(decision.get("undo")) in (spec.get("undo") or ())
                or (words and words.search(text))):
            found.append(name)
    return tuple(dict.fromkeys(found))


def group_guards(group: Mapping[str, Any], rule: Mapping[str, Any]) -> tuple[str, ...]:
    """Why a group is not one question: what its own principle, question and effects ask for.

    Its reason ("each can be undone") is no effect, and neither is a sentence's end that says what
    does not happen, in one of the rule's ``denials``. Each item is judged apart, by :func:`guards_of`.

    >>> rule = load_rule()
    >>> group_guards({"principle": "Finished work is closed.", "yes_does": "It is closed. Nothing is deleted."}, rule)
    ()
    >>> group_guards({"principle": "Finished work is closed.", "yes_does": "Nothing is kept, the old copies are deleted."}, rule)
    ('deletion',)
    """
    denials = "|".join(r"\s+".join(map(re.escape, d.split())) for d in rule["group"]["denials"])
    said = {k: str(group.get(k) or "") for k in ("principle", "question", "yes_does", "no_does")}
    if denials:
        said = {k: re.sub(rf"\b(?:{denials})\s*(?=[.;!]|$)", " ", text, flags=re.IGNORECASE) for k, text in said.items()}
    return guards_of({**said, "guards": group.get("guards")}, rule)


def words_of(text: str) -> list[str]:
    """The words of a text, case and punctuation dropped (an apostrophe stays).

    >>> words_of("Yes — don’t wait!")
    ['yes', "don't", 'wait']
    """
    return re.findall(r"[^\W_]+(?:'[^\W_]+)?", str(text or "").casefold().replace("’", "'"))


def _made_of(said: str, phrases: Any, answers: Mapping[str, Any]) -> bool:
    """Whether every word of ``said`` belongs to one of ``phrases`` or to a filler, at least one to a
    phrase, and he had finished speaking."""
    words, holds, fillers = words_of(said), False, answers["fillers"]
    if "?" in said or not words or words[-1] in map(str, answers["unfinished"]):
        return False
    known = sorted(((words_of(p), True) for p in map(str, phrases)), key=lambda x: -len(x[0]))
    known += sorted(((words_of(p), False) for p in map(str, fillers)), key=lambda x: -len(x[0]))
    while words:
        for phrase, counts in known:
            if words[: len(phrase)] == phrase:
                words, holds = words[len(phrase):], holds or counts
                break
        else:
            return False
    return holds


def clear_yes(words: str, rule: Mapping[str, Any]) -> bool:
    """Whether ``words`` are a yes and nothing else.

    >>> rule = load_rule()
    >>> [clear_yes(w, rule) for w in ("Yes.", "yeah, go ahead", "yes to all of them", "that's right", "right")]
    [True, True, True, True, True]
    >>> [clear_yes(w, rule) for w in ("yes, but not the shop", "that isn't right", "is that right?", "that's it", "right, so")]
    [False, False, False, False, False]
    """
    return _made_of(words, rule["answers"]["clear_yes"], rule["answers"])


def clear_no(words: str, rule: Mapping[str, Any]) -> bool:
    """Whether ``words`` are a no and nothing else.

    >>> [clear_no(w, load_rule()) for w in ("No.", "no thanks", "no wait", "yes go ahead")]
    [True, True, False, False]
    """
    return _made_of(words, rule["answers"]["clear_no"], rule["answers"])
