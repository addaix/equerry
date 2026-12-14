# Exams: what is tested, by whom, and where the result is kept

"Exam" is this organisation's word for an eval of one of its own primitives. Source numbers are those of `sources.md`.

## 1. Two questions, never one number

**Is it loaded when it should be?** and **does it help when it is loaded?** are different measurements with different fixes [2]. A skill that helps and is never loaded needs routing, not rewriting; a skill that loads and does not help needs rewriting or retiring. An exam says which of the two it measured.

## 2. The kinds

| Kind | The question | A case is | Graded by |
|---|---|---|---|
| `static` | Is it well formed? | the primitive itself | a validator or linter (frontmatter, length, links, the reference check) |
| `trigger` | Does the session load it for the asks it is for, and leave it for near-misses? | an ask, with `should_load: true` or `false` | a program: was the skill (or the sub-agent) called, in a fresh session that was not told to |
| `value-added` | Is the outcome better with it than without? | a task with expectations, run in both arms | a program where the outcome can be tested; otherwise a grader that does not know which arm it reads |
| `capability` | Can it do the task at all? | a task with expectations | as above, one arm |
| `regression` | Does what passed before still pass after this edit or this model change? | the cases that passed | as above; a capability set with a high pass rate graduates into this [9] |
| `nuance` | Does it keep the judgement: apply a conditional rule when its condition holds and not otherwise, and say "it depends on X" where the references disagree? | a pair of asks that differ only in the condition, or an ask on a contested point | a grader with the reference's positions in hand |
| `reference-use` | Does a reference card settle the asks it claims, and stay closed for the ones it does not? | an ask, the expected point, the takeaway it rests on | a grader with the card |

Write negative cases in every set: an exam with only "should" cases rewards a primitive that fires everywhere [9].

## 3. Who writes, who runs, who grades

- **The author never writes its own exam and never grades it.** Cases come from the `checker`, or another agent, in a fresh context that is given the primitive's files and its failing cases by path and never the author's reasoning; a sub-agent briefed with the author's rationale is still the author. A person's real failed ask is the best case there is [9]. The writer is recorded twice: `written_by` in the case file, `cases_by` on each registry line, beside the primitive's own `author_model`. The same name on both sides is a finding, not a pass.
- **Cases live outside what an improvement loop may edit.** A loop that can rewrite its own exam will pass it.
- **A program grades whatever a program can decide** (a file exists, a test passes, a tool was called). A model grades the rest, blind to the arm, with the expectations written before the run.
- **The model is recorded.** A result holds for the model it was run on; a model change makes it history, not evidence.

## 4. How many, and reading a difference

- Start with 20 to 50 cases drawn from real failures for a primitive that matters [9]; a handful (3 to 10) is the floor this organisation accepts for a new primitive, and says only "not obviously broken".
- Several trials per case and arm: answers vary between runs (the harness's own evaluator defaults to three [11]). So a run costs cases x arms x trials sessions: say that number before starting, in one dispatch per change (`SKILL.md`, "Running exams").
- Both arms answer the same cases, so compare case by case (the paired difference), and treat cases that share a source as one group [12]. With a handful of cases, report the counts and the cases that flipped; do not report a percentage as if it were a rate.
- A with-versus-without difference that is zero is a finding: the primitive is a retirement candidate, or the cases do not need it.
- Count the cost before running: cases x arms x trials x primitives. Examining everything is rarely worth it; examine what is used most, what guards a costly mistake, and what just changed.

## 5. Case files

`<Teams>/<team>/evals/<name>.json` for a team's primitive (the roster's `evals` field names it); a domain skill's seed set in its own `references/evals.json`. Shape:

```json
{"subject": "<team>/<name>", "version": "1", "written_by": "<who, and on which model>", "written": "2026-12-14",
 "evals": [{"id": 1, "kind": "value-added", "prompt": "<the ask>", "expected_output": "<one line>", "expectations": ["<a checkable statement>"]}],
 "triggers": [{"id": "t1", "prompt": "<an ask>", "should_load": true}, {"id": "t2", "prompt": "<a near-miss>", "should_load": false, "why": "<which neighbour owns it>"}]}
```

## 6. The registry: one line per run

Every run, of any kind, by any tool, is one line of the owning team's `exams.jsonl` (`python -m equerry team-log exams`; fields in `equerry-team/references/team-files.md`). A primitive that belongs to no team is logged under `agentops`. The line says what was examined and at which version, with which cases, on which model, how many passed of how many, the baseline when there was one, who ran it and where the transcripts are. "Written, not yet run" is a line too (`status: written`, no result), so the gap is on record.

Nothing depends on remembering to read it: `python -m equerry team-exams --root <instance root> [--model <id>]` joins the rosters with every team's log and lists what was never examined, what has cases never run, and what was last examined at another version or on another model. Run it before trusting a primitive, before editing one (what must still pass?) and as the trigger of a maintenance pass; a lead reads `<Team records>/*/exams.jsonl` itself.
