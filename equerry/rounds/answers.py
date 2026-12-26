"""What he answered: read back, signed, kept, undone, and what became of it.

A :class:`Rounds` holds the answers of a desk's decision rounds under one folder, in files
written once (an answer is never edited; taking it back is a file of its own). Three rules hold
for every answer:

- **It names a card that was read out**, by the hash of what the card says, recently, and not in
  the same breath (:data:`heard_seconds <equerry.rounds.rule>`): a call that follows the card too
  closely answered nothing he heard.
- **It is signed.** ``verify(text, mark)`` says why a signature does not hold (``""`` when it
  does); it is checked when the answer comes in and again by every reader, so a file another
  process wrote here is an answer to nobody. There is no default: a desk says how it checks.
- **A group, an item with a guard, his own words, or anything but a plain yes or no is read back
  first** and counts only after a clear yes to the read-back. Every reader checks that too, from the
  signed words: a signed "no, wait" is never the yes it was meant to be.

A yes to a group is also a *policy card* (:meth:`Rounds.policies`): the question, the answer, the
items it covered, his words, the day, how to undo it. It is read off the signed answers, never
stored apart, and settles nothing but the items it names.

>>> import tempfile
>>> from datetime import timedelta
>>> from equerry.rounds.cards import build_cards
>>> t = datetime(2026, 1, 10, 9, tzinfo=timezone.utc)
>>> desk = Rounds(tempfile.mkdtemp(), verify=lambda text, mark: "" if mark == "ok" else "not signed")
>>> name = {"id": "x/a#1", "say": "the plant log", "question": "Which colour?", "recommendation": "Green."}
>>> card = build_cards([name], [], desk.rule, now=t).cards[0]
>>> desk.offer(card, now=t)
>>> desk.answer(card["id"], "yes", words="yes", mark="ok", now=t).state   # nobody heard it yet
'refused'
>>> later = t + timedelta(seconds=20)
>>> desk.answer(card["id"], "yes", words="yes", mark="forged", now=later).state
'refused'
>>> got = desk.answer(card["id"], "yes", words="yes", mark="ok", now=later)
>>> got.state, got.said
('given', 'Noted: as recommended for “the plant log”: “Green”.')
>>> sorted(desk.settled(now=later))
['x/a#1']
>>> desk.undo(got.id, words="undo", mark="ok", now=later).state, sorted(desk.settled(now=later))
('undone', [])
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, NamedTuple

from equerry.rounds import say
from equerry.rounds.cards import canonical, card_id, id_of, plain
from equerry.rounds.rule import clear_no, clear_yes, load_rule
from equerry.store import CreateOnceFiles, JsonFiles, KeyConflict

#: What can be answered to a card. ``yes`` to a single decision takes its recommendation;
#: ``own`` is an answer in his own words; ``later`` puts the card off until the next day.
ANSWERS = ("yes", "no", "own", "later")
#: What a worker may report on an item it was handed.
REPORTS = ("started", "done", "declined")
MAX_WORDS = 500
#: How far an answer's stated time may be from the one its signature carries.
SAME_TIME = timedelta(minutes=10)

#: ``(signed text, mark) -> ""`` when the mark holds, else why it does not.
Verify = Callable[[str, str], str]


def request_text(op: str, **fields: Any) -> str:
    """The one text a signature covers: the request's own fields, nothing else.

    >>> request_text("answer", card="c1", answer="yes", but=[3], words="all but the third")
    '{"answer":"yes","but":[3],"card":"c1","op":"answer","words":"all but the third"}'
    """
    return canonical({"op": op, **fields})


class Reply(NamedTuple):
    """What a call came to: ``state`` (refused, read_back, given, undone), the ``id`` to go on
    with, and ``said``, the words for him."""

    state: str
    id: str
    said: str


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _when(text: Any) -> datetime:
    return datetime.fromisoformat(str(text).replace("Z", "+00:00"))


@dataclass(frozen=True)
class Answer:
    """One answer that counts: what was asked, what he said, which items it covers."""

    id: str
    at: datetime
    card: Mapping[str, Any]
    answer: str
    but: tuple[int, ...]
    words: str
    until: datetime | None = None
    undone: bool = False

    @property
    def items(self) -> list[Mapping[str, Any]]:
        """The items the answer covers: the card's, without those he left out."""
        return [i for i in self.card["items"] if i["n"] not in self.but]

    @property
    def is_policy(self) -> bool:
        return self.card["kind"] == "group" and self.answer in ("yes", "no")


class Rounds:
    """The answers of a desk's decision rounds, under ``rootdir``.

    ``verify`` checks a signature (see the module) on every answer kept here, however old.
    ``accept`` checks the one coming in now, where a desk may ask for more, such as a recent
    signature; it is ``verify`` when not given. ``when(mark)`` is the time a signature itself
    carries, where it does: an answer whose stated time is not that one is not his. ``rule`` is
    :func:`load_rule`'s.
    """

    def __init__(self, rootdir: str | Path, *, verify: Verify, accept: Verify | None = None,
                 when: Callable[[str], datetime] | None = None, rule: Mapping[str, Any] | None = None):
        root = Path(rootdir).expanduser()
        self.rootdir, self.verify, self.accept, self.when, self.rule = root, verify, accept or verify, when, rule or load_rule()
        self._offers, self._shown = CreateOnceFiles(root / "offers"), JsonFiles(root / "shown")
        self._drafts, self._answers = CreateOnceFiles(root / "drafts"), CreateOnceFiles(root / "answers")
        self._undone, self._fates = CreateOnceFiles(root / "undone"), JsonFiles(root / "fates")

    # ------------------------------------------------------------------- what was read out

    def offer(self, card: Mapping[str, Any], *, now: datetime) -> None:
        """Keep ``card`` as read out at ``now``: only an offered card can be answered."""
        self._offers[card["id"]] = {k: v for k, v in card.items() if k not in ("why", "score", "due_days")}
        self._shown[card["id"]] = {"at": _iso(now)}

    def offered(self, card: str) -> dict[str, Any] | None:
        """The card as it was read out, or None when there is none or its file was changed."""
        kept = self._get(self._offers, card)
        return kept if isinstance(kept, Mapping) and kept.get("id") == card == card_id(kept) else None

    @staticmethod
    def _get(store: Mapping, key: str) -> Any:
        try:
            return store[key]
        except (KeyError, ValueError):
            return None

    def _heard(self, key: str, *, now: datetime, lasts_minutes: float) -> str:
        """Why ``key`` (a card or a read-back) cannot be answered at ``now``, or ''."""
        shown = self._get(self._shown, key)
        if not shown:
            return "it was not read out"
        age = now - _when(shown["at"])
        if age < timedelta(seconds=self.rule["answers"]["heard_seconds"]):
            return "too soon: he cannot have heard it yet. Read it to him, wait for his answer, then call again"
        if age > timedelta(minutes=lasts_minutes):
            return "it was read out too long ago: read it to him again first"
        return ""

    # ------------------------------------------------------------------- answering

    def answer(
        self, card: str, answer: str, *, words: str, mark: str, but: Sequence[int] = (), now: datetime,
        still: Mapping[str, Sequence[str]] | None = None,
    ) -> Reply:
        """Take ``answer`` to the card read out as ``card``; ``words`` are his, as he said them,
        and ``but`` the numbers of the items he left out. Given at once, or a read-back to confirm.
        ``still`` is what is open now, each item with its guards: an answer to one that closed, or
        became serious, since the card was read out is refused (None: not checked)."""
        but = tuple(sorted(set(but)))
        text = request_text("answer", card=card, answer=answer, but=list(but), words=words)
        if why := self.accept(text, mark):
            return _refused(f"not taken as his answer: {why}")
        kept = self.offered(card)
        if kept is None:
            return _refused("no card with that id was read out")
        if why := self._heard(card, now=now, lasts_minutes=self.rule["answers"]["offer_lasts_minutes"]):
            return _refused(why)
        if why := self._wrong(kept, answer, but, words):
            return _refused(why)
        if why := _changed(kept, but, still):
            return _refused(why)
        settled = self.settled(now=now)
        if done := [i for i in kept["items"] if i["n"] not in but and i["id"] in settled]:
            return _refused(say.already(done, settled))
        doc = {"card": kept, "answer": answer, "but": list(but), "words": words, "at": _iso(now),
               "signed": [{"text": text, "mark": mark}]}
        if self._needs_read_back(kept, answer, words):
            draft = id_of(doc["signed"])
            self._put(self._drafts, draft, doc)
            self._shown[draft] = {"at": _iso(now)}
            return Reply("read_back", draft, say.read_back(kept, answer, but, words, self.rule))
        return self._give(id_of(doc["signed"]), doc)

    def _wrong(self, card: Mapping[str, Any], answer: str, but: tuple[int, ...], words: str) -> str:
        if answer not in ANSWERS:
            return f"an answer is one of {', '.join(ANSWERS)}"
        if not words.strip():
            return "his own words are needed, as he said them"
        if len(words) > MAX_WORDS:
            return f"his words are at most {MAX_WORDS} characters"
        numbers = {i["n"] for i in card["items"]}
        if but and card["kind"] != "group":
            return "only a group has items to leave out"
        if unknown := sorted(set(but) - numbers):
            return f"there is no number {unknown[0]}: it has {say.numbered(card['items'])}. Ask him which one he means"
        if but and set(but) == numbers:
            return "that leaves nothing: ask him whether he means no"
        return ""

    def _needs_read_back(self, card: Mapping[str, Any], answer: str, words: str) -> bool:
        if answer == "later":
            return False
        plainly = {"yes": clear_yes, "no": clear_no}.get(answer)
        return bool(card["kind"] == "group" or card["guards"] or plainly is None or not plainly(words, self.rule)
                    or (answer == "yes" and not card["recommendation"]))

    def confirm(
        self, draft: str, *, words: str, mark: str, now: datetime, still: Mapping[str, Sequence[str]] | None = None
    ) -> Reply:
        """Count the answer read back as ``draft``, on ``words`` that are a clear yes to it
        (``still``: as in :meth:`answer`)."""
        text = request_text("confirm", draft=draft, words=words)
        if why := self.accept(text, mark):
            return _refused(f"not taken as his answer: {why}")
        doc = self._get(self._drafts, draft)
        if not doc or id_of(doc.get("signed")) != draft:
            return _refused("nothing was read back under that id")
        if why := self._heard(draft, now=now, lasts_minutes=self.rule["answers"]["read_back_lasts_minutes"]):
            return _refused(why)
        if not clear_yes(words, self.rule):
            return _refused("that is not a clear yes, so nothing is recorded: ask him again, yes or no")
        if why := _changed(doc["card"], doc["but"], still):
            return _refused(why)
        settled = self.settled(now=now)
        if done := [i for i in doc["card"]["items"] if i["n"] not in doc["but"] and i["id"] in settled]:
            return _refused(say.already(done, settled))
        return self._give(draft, {**doc, "at": _iso(now), "signed": [*doc["signed"], {"text": text, "mark": mark}]})

    def _put(self, store: CreateOnceFiles, key: str, doc: Mapping[str, Any]) -> None:
        try:
            store[key] = doc
        except KeyConflict:  # the same signed request again (a retry): the first one stands
            pass

    def _give(self, key: str, doc: dict[str, Any]) -> Reply:
        self._put(self._answers, key, doc)
        given = self.get(key)
        if given is None or given.undone:
            return _refused("that answer was taken back: read the card to him again")
        return Reply("given", key, say.given(given))

    def undo(self, answer: str, *, words: str, mark: str, now: datetime) -> Reply:
        """Take back the answer ``answer``; what was already done with it is the caller's to undo."""
        text = request_text("undo", answer=answer, words=words)
        if why := self.accept(text, mark):
            return _refused(f"not taken as his word: {why}")
        given = self.get(answer)
        if given is None:
            return _refused("there is no answer with that id")
        self._put(self._undone, answer, {"at": _iso(now), "words": words, "signed": [{"text": text, "mark": mark}]})
        given = self.get(answer)
        if given is None or not given.undone:  # another file stands where this one goes
            return _refused("the undo could not be kept, so that answer STILL STANDS: say so, and have it looked at")
        return Reply("undone", answer, say.undone(given))

    # ------------------------------------------------------------------- reading

    def get(self, key: str) -> Answer | None:
        """The answer ``key`` when every signature on it holds and says the same thing."""
        doc = self._get(self._answers, key)
        return None if doc is None or self.why_not(key) else self._read(key, doc)

    def why_not(self, key: str) -> str:
        """Why the file ``key`` is not an answer of his, or ''."""
        doc = self._get(self._answers, key)
        try:
            card, signed = doc["card"], doc["signed"]
            texts = [request_text("answer", card=card["id"], answer=doc["answer"], but=doc["but"], words=doc["words"])]
            if card_id(card) != card["id"]:
                return "the card was changed after it was read out"
            if len(signed) > 1 or self._needs_read_back(card, doc["answer"], doc["words"]):
                if len(signed) != 2:
                    return "it was read back and never confirmed"
                yes = _field(signed[1]["text"], "words")
                texts.append(request_text("confirm", draft=key, words=yes))
                if not clear_yes(yes, self.rule):
                    return "it was read back and he did not say yes"
            if id_of(signed[:1]) != key or [s["text"] for s in signed] != texts:
                return "its signature is for another answer"
            if why := next(filter(None, (self.verify(s["text"], s["mark"]) for s in signed)), ""):
                return why
            if self.when and abs(self.when(signed[-1]["mark"]) - _when(doc["at"])) > SAME_TIME:
                return "its time was changed"
            self._read(key, doc)
            return ""
        except (KeyError, TypeError, IndexError, ValueError, AttributeError):
            return "it cannot be read"

    def _read(self, key: str, doc: Mapping[str, Any]) -> Answer:
        back = self._get(self._undone, key)
        try:
            undone = any(s["text"] == request_text("undo", answer=key, words=back["words"]) and not self.verify(s["text"], s["mark"])
                         for s in back["signed"])
        except (KeyError, TypeError, AttributeError):  # no such file, or one nobody signed
            undone = False
        at = _when(doc["at"])
        return Answer(id=key, at=at, card=doc["card"], answer=doc["answer"], but=tuple(doc["but"]),
                      words=doc["words"], until=_next_day(at) if doc["answer"] == "later" else None, undone=undone)

    def answers(self) -> list[Answer]:
        """Every answer that counts, newest first, those taken back included (``undone``)."""
        got = (self.get(key) for key in self._answers)
        return sorted(filter(None, got), key=lambda a: a.at, reverse=True)

    def not_his(self) -> dict[str, str]:
        """The files here that are no answer of his, each with why: shown, never acted on."""
        return {key: why for key in self._answers if (why := self.why_not(key))}

    def settled(self, *, now: datetime) -> dict[str, Answer]:
        """The items not to ask now: answered (and not taken back or returned), or put off."""
        found: dict[str, Answer] = {}
        for given in self.answers():
            if given.undone or (given.until and given.until <= now):
                continue
            reports = self.fate(given.id)
            for item in given.items:
                if reports.get(item["id"], {}).get("state") != "declined":
                    found.setdefault(item["id"], given)
        return found

    def policies(self) -> dict[str, dict[str, Any]]:
        """The policy cards, by what they ask (:func:`~equerry.rounds.cards.policy_key`): the newest answer to a
        question, with every item a standing answer of the same kind to it covered."""
        cards: dict[str, dict[str, Any]] = {}
        for given in self.answers():
            if given.undone or not given.is_policy:
                continue
            card = given.card
            name = card["asks"]
            scope = [{"id": i["id"], "say": i["say"], "answer": given.answer} for i in given.items]
            if name in cards:  # an older answer to the same question: its items, when it was the same answer
                if cards[name]["answer"] == given.answer:
                    have = {s["id"] for s in cards[name]["scope"]}
                    cards[name]["scope"] += [s for s in scope if s["id"] not in have]
                continue
            cards[name] = {
                "id": given.id, "group": card["group"], "principle": card["principle"], "question": card["question"],
                "answer": given.answer, "words": given.words, "date": _iso(given.at)[:10], "scope": scope,
                "left_out": [i["say"] for i in card["items"] if i["n"] in given.but] + [i["say"] for i in card["left_out"]],
                "undo": f"undo the answer {given.id}",
            }
        return cards

    # ------------------------------------------------------------------- what became of it

    def fate(self, answer: str) -> dict[str, dict[str, Any]]:
        """What became of each item of an answer: ``{item id: {state, note, at, ...}}``."""
        kept = self._get(self._fates, answer)
        return {k: dict(v) for k, v in kept.items() if isinstance(v, Mapping)} if isinstance(kept, Mapping) else {}

    def note_fate(self, answer: str, item: str, *, now: datetime, **facts: Any) -> None:
        """Add ``facts`` (``state``, ``note``, ``recorded``, ``handed_to``) to an item's fate."""
        fates = self.fate(answer)
        text = {k: plain(v) if isinstance(v, str) else v for k, v in facts.items()}
        fates[item] = {**fates.get(item, {}), **text, "at": _iso(now)}
        self._fates[answer] = fates

    def report(self, answer: str, item: str, state: str, *, note: str = "", now: datetime) -> str:
        """A worker's word on an item it was handed: '' when kept, else why not. A report is told
        to him as a worker's words; it never changes an answer."""
        given = self.get(answer)
        if state not in REPORTS:
            return f"a report is one of {', '.join(REPORTS)}"
        if given is None or given.undone:
            return "no standing answer has that id"
        if item not in {i["id"] for i in given.items}:
            return f"{item} is not covered by that answer: do nothing on it"
        if not self.fate(answer).get(item, {}).get("handed_to"):
            return "nobody was given that answer yet: it is handed over once he can no longer say undo"
        if state == "declined" and not note.strip():
            return "a declined item says why, in one sentence he can answer"
        self.note_fate(answer, item, state=state, note=note, now=now)
        return ""

    def due(self, *, now: datetime) -> list[Answer]:
        """The answers to act on now: past the undo window, not taken back, not put off."""
        wait = timedelta(minutes=self.rule["answers"]["undo_minutes"])
        return [a for a in reversed(self.answers()) if not a.undone and a.answer != "later" and now - a.at >= wait]

    def with_rule(self, rule: Mapping[str, Any]) -> Rounds:
        """The same answers under another rule (a test, a trial)."""
        return Rounds(self.rootdir, verify=self.verify, accept=self.accept, when=self.when, rule=rule)


def _next_day(at: datetime) -> datetime:
    """Until when "later" lasts: early the next day."""
    return (at + timedelta(days=1)).replace(hour=4, minute=0, second=0)


def _changed(card: Mapping[str, Any], but: Sequence[int], still: Mapping[str, Sequence[str]] | None) -> str:
    """Why the card is no longer the question he heard, or ''."""
    for item in card["items"] if still is not None else ():
        if item["n"] in but:
            continue
        if item["id"] not in still:
            return f"“{item['say']}” is no longer open to decide: start the round again"
        if new := [g for g in still[item["id"]] if g not in card["guards"]]:
            return f"“{item['say']}” changed since it was read out (it is now about {', '.join(new)}): start the round again"
    return ""


def _field(text: str, name: str) -> Any:
    import json

    return json.loads(text).get(name)


def _refused(why: str) -> Reply:
    return Reply("refused", "", f"Not recorded: {why}.")


__all__ = ["ANSWERS", "REPORTS", "Answer", "Reply", "Rounds", "Verify", "request_text"]
