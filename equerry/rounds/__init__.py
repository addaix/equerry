"""Decision rounds: the principal's open decisions, asked one card at a time, groups first.

A round is meant to be spoken (a voice assistant reads a card, the principal answers), and works
typed as well. It has four parts:

- :mod:`~equerry.rounds.rule`: the order, the guards and what counts as a yes, read from
  ``equerry/data/decision-rounds.yaml``;
- :mod:`~equerry.rounds.cards`: the open decisions and the proposed groups, made into cards;
- :mod:`~equerry.rounds.answers`: his answers, signed, read back, undone, and what became of
  them; a yes or no to a group is a policy card;
- :mod:`~equerry.rounds.say`: the words.

This package reads no tracker and starts no work: a desk gives it the decisions, says how a
signature is checked, records each answer where it was asked and hands it to a worker. The
design is in ``docs/adr/0002-decision-rounds.md``.
"""

from equerry.rounds.answers import ANSWERS, REPORTS, Answer, Reply, Rounds, request_text
from equerry.rounds.cards import Round, build_cards, his_words, plain, problems
from equerry.rounds.rule import clear_yes, guards_of, load_rule, score

__all__ = [
    "ANSWERS", "REPORTS", "Answer", "Reply", "Round", "Rounds", "build_cards", "clear_yes", "guards_of",
    "his_words", "load_rule", "plain", "problems", "request_text", "score",
]
