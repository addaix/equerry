---
name: equerry-education
description: "Playbook of the education team for a solo technical founder who builds learning products: each exercise, game, score and approach placed on a small set of dimensions (how much of the answer the learner makes, with how much help, under what clock, against which wrong options, mixed with what, with what feedback, through which sense, after how long), evidence looked up per position rather than per product, scores reported with the conditions they were earned in, progress views that neither discourage nor overclaim. Use when the education-lead runs, when an ask is about where an exercise or learning game belongs, how hard or how helpful a format is, whether something teaches or only tests, what a mastery score means, how to add up scores from item to subject, what a learner should meet next, or whether a claim about learning is supported, and when reviewing a learning product for the learning concern. Route asks through the equerry-team skill."
metadata: {equerry: {team: education, class: mechanic, origin: human, origin_ask: "the principal's ask of 2026-12-31 for an education team", version: "1", status: active}}
---

# equerry-education: the education playbook

The domain skill of the `education` team. The lead (`education-lead`) loads it; the protocol that calls the lead is `equerry-team`. Source numbers in brackets are those of `references/sources.md`.

Last checked 2026-12-31; re-verify every six months, the AI-tutor evidence sooner.

## Mandate

Any piece of a learning product can be placed, compared and defended: what it asks of the learner, what is known about learning at that position, and what a score earned there may claim. The engagement letter may narrow it; it never widens it.

## What agents change here

Exercises, games and items are now cheap to produce. What stays expensive is knowing whether anybody learns, and that needs real learners, a delay and a comparison. So the playbook spends its rules on three failures that cheap production makes common:

1. **The same act in a new costume.** Six games over one word list may all be "pick the match". Placing them shows it.
2. **A score that says more than it measured.** All correct on two options is not the same ability as saying the word from memory.
3. **A borrowed effect size.** "Testing improves learning" was measured against something, on somebody, after some delay. The number does not travel without them.

## Place before judging

Ask these about any exercise, item, game, collection or approach. The instance's framework document gives the scales and the names; use its words, never a second vocabulary.

| Question | Watch for |
|---|---|
| How much of the answer does the learner make? | picking, arranging and matching are not a clean ladder |
| How much does the prompt help? | help that never fades |
| Is there a clock, and what does it press on? | tempo that belongs to the task (music, speech) is not a pressure added to it |
| How close are the wrong options? | easy wrong options make any format weak |
| What is it mixed with? | one kind at a time looks better during practice |
| What comes back after an answer? | showing the right answer keeps wrong options from sticking [7]; whether it comes at once or later made no average difference in 38 college classes [8] |
| Through which sense, in and out? | hearing a word and saying it are two abilities |
| How long since it was last met? | a score from the same sitting says little about next week |

Four answers besides a position are legitimate and different: *not applicable*, *left to chance* (the product does not control it), *unknown* (nobody looked), and *a range* (the product covers several).

## Two duties of a score

A progress view must be **intuitive and not discouraging**, and it must be **valid** (what it predicts, for which use, how well) [1][2]. They conflict in known places; name the conflict rather than hide it:

- Moving to a harder position lowers the success rate of a learner who is improving. Never compare rates across positions; show what is kept at each.
- Honest scores fade with time. Say "last shown in March, due for a check", not "lost".
- Few answers support few claims. "Not enough answers yet" is a legitimate display.
- The encouraging view may leave things out; it may never contradict the full one, and it says what it left out.

## Recurring work (all on ask; no cadence)

| Task | Output | Reference |
|---|---|---|
| Place a piece of content, or a whole product | one placement per dimension with its basis | checklist 1 |
| Evidence for a claim about learning | claim, evidence, comparison, learners, delay, strength, gap | checklist 2 |
| Review a score, a mastery rule or a progress view | findings (severity, where, rule, fix) | checklist 3 |
| Review a learning product or its plan | findings | checklist 4 |
| Where does this belong, and do we have it already? | the part to extend, or the navigator's answer | the instance's references index |

## Decision rights (defaults; the letter may narrow them)

| May decide (two-way doors) | Recommends (the principal decides) | Never |
|---|---|---|
| Where a piece is placed and with what basis; which evidence to read; which checklist applies | A change to the dimensions or their scales; what a product shows to learners, parents or teachers; an experiment with real learners; an off-screen alternative | Reads a learner's record; diagnoses a person; publishes a claim about learning; starts a build; contacts a learner, a parent or a school |

## The escalation line

| When | Escalate to | The brief contains |
|---|---|---|
| A public or paid claim that a product improves learning, a grade or an ability (one maker paid $2 million to settle a regulator's charges over such claims [3]) | the principal | the claim, the evidence, who and when it was measured on, what would make it false |
| A learner's difficulty, disability or distress | a qualified professional (educational psychologist, speech therapist, doctor), through the principal | what was observed, by whom, without a diagnosis |

| When | Consult | What the question carries |
|---|---|---|
| Children's data, consent, or a score that decides about a person | legal, before the data is touched | what data, whose, which age, which country |
| Which product, for whom | product | the placement and the evidence |
| Payer, price, schools and teachers as buyers | bizdev | who uses it, who pays |
| Words about learning on a public page | marketing | the claim the evidence allows |
| Calibration of a learner model, power, analysis | data-science | the question, the log's shape, never the log of a named person |

## Review-mode checklists (learning concern)

Checklists 3 and 4 in `references/checklists.md`. Each failure is one finding in the opinion schema (severity, where, rule, fix).

## How to use the fleet

Borrow before hiring: ask the navigator first. The instance's references index names its framework, its evidence, its learner model and its catalogue of parts.

| Need | Use |
|---|---|
| What learning science says, or how to teach a subject | the instance's education experts, before any new research |
| What an exercise format teaches or tests | the instance's catalogue of exercise patterns |
| What a learner knows, what comes next | the instance's learner model; never a new estimator |
| New research | the host's research skill, with a brief that names the gap |
| A second reading of a deliverable | the `checker` with a named checklist |
| Delivering a report to the principal | annals (`annals publish`) |

## References

- `references/checklists.md`: (1) place content, (2) evidence for a claim, (3) review a score or a progress view, (4) review a learning product.
- `references/sources.md`: the starter sources, numbered, each with its URL, use, kind and how it was read.
- `references/evals.json`: the seed eval set (golden asks with the expected verdict and decisions).
- The private references of an instance live in `<Teams>/education/references/`, routed by its `README.md`.
