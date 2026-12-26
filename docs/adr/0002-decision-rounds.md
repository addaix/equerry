# 0002. Decision rounds: one principle, several decisions, asked aloud

Date: 2026-12-26. Status: accepted.

## Context

A principal with dozens of open decisions answers them faster when one principle settles several, and when the most pressing come first. The research in `docs/research/principal-decision-policies.md` (approach B, policy questions over clusters; approach A, the policy card) describes both. A voice assistant is the natural surface: one question at a time, short answers. It is also the least certain one: speech is misheard, the assistant reads text other people wrote, and the fields of a desk response that say who answered (`by`, `surface`) are written by the caller, so they prove nothing.

## Decision

1. **The order is data.** `equerry/data/decision-rounds.yaml` holds the weights (deadline, what waits on it, what waiting costs, how recent, how hard to undo, how many a group settles). Each card says which criteria put it there. Groups come before single decisions, except a single decision due within a week.
2. **An agent proposes a group; code decides what it may hold.** An item that touches money, law, privacy, security, deletion, publication or something irreversible, and every escalation, is taken out and asked alone. The words that find them are data and generous: a miss puts a serious item in a group, a false hit costs one more question. A group's own words are read the same way, except a few whole phrases that say what does not happen ("nothing is deleted."); an item's text, which anyone may have written, gets no such exception.
3. **An answer names the card that was read out**, by the hash of its text. A card not read out, read too long ago, or read a moment ago (nobody can have heard it) is not answered, nor is one whose item closed or became serious since.
4. **An answer is signed, and the signature is checked by every reader.** `Rounds(verify=...)` has no default. A file written by another process is reported as nobody's answer and never acted on.
5. **A group, a guarded item, his own words and anything but a plain yes or no are read back**, and count only on a clear yes: words that are all yes words or fillers. A list of doubtful words was tried first and cannot hold ("that isn't right", "only the first two"). Readers check this again from the signed words, since a "no, stop" is signed too. Refusing a real yes costs a repeat; taking a doubt for a yes acts in his name.
6. **A policy card is read off the signed answers**, never stored apart: question, answer, items covered, his words, date, how to undo. It settles nothing but its items. A later item that fits is asked "you said yes to this; this one is new". The same principle and question make the same card, never the group's id alone.
7. **What became of an answer is kept per item**, and a declined item is asked again.

## What it does not prove

A signature says that the request came through the holder of the key, not that the principal spoke. Text an assistant reads can still lead it to call the tool; the delay, the read-back and the copied-words check make that harder and are not a proof. Which clients can reach the signer is for the deployment to restrict.

## Rejected

- *Answering through `equerry.verbs`.* A response there is one verb on one item, by a caller who says who they are. A group's answer covers several items and has to be provable.
- *Letting a card settle new items.* It is how a rule grows past its reason; the research calls it the over-general policy.
