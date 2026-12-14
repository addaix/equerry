# AgentOps checklists

Each checklist is something the `checker` sub-agent can verify a deliverable against: every item is a yes or no with the evidence that makes it yes. The lead runs them read-only and reports failing items; it never fixes. Numbers in brackets point to `sources.md`.

## 1. A new or changed skill

- [ ] **Looked first**: the navigator's (or the prior-art step's) answer is recorded, and it is `gap` or `partial`; for `partial`, why extending the neighbour was not enough.
- [ ] **A failing case exists**: one real ask that goes wrong without the skill, written down before the skill.
- [ ] **The rung is argued**: why a skill and not a check, a hook line, an index line or a sub-agent (`design.md` §1).
- [ ] **Description**: says what it does and which asks load it, in the asker's words; names the neighbour it is not for when one exists; the first sentence stands alone; within the length the specification and the harness allow [16][4].
- [ ] **Body**: a session can act after one screen; detail is in `references/`, one level deep; no copy of a source.
- [ ] **Rules keep their judgement**: every "always", "never", "must" has its condition and reason, or is backed by a check; emphasis only where a breach is costly [7][8].
- [ ] **References**: each source it rests on is dated and reachable (a reference card, or a numbered source with a last-checked date); where sources disagree, both positions and their contexts are recorded.
- [ ] **Static check passes**: the host's validator and linter, with their output.
- [ ] **Exam written by someone else**: trigger cases (should and should not) and at least three outcome cases, in the case-file shape (`exams.md` §5), whose `written_by` names a writer other than the primitive's author: a fresh context given the files and the failing cases by path, not the author's reasoning.
- [ ] **Exam run, or the gap logged**: a registry line per run; when the host cannot run a kind, a line with `status: written` and the reason.
- [ ] **Routed**: one line in something the sessions that need it already read; found from a fresh session (the check is recorded).
- [ ] **Dated**: `Last checked`, the model it was examined on, what would make it stale.
- [ ] **Logged**: a growth line in the owning team's log; for a change, the version bumped.

## 2. A new or changed sub-agent

Checklist 1, and:

- [ ] **Why a sub-agent**: large output and a small conclusion, different permissions, or independence (`design.md` §1); otherwise it should be a skill.
- [ ] **Tools are the least it needs**: no write tool for a reviewer; shell only as named command patterns.
- [ ] **The method is in a skill it preloads**, not duplicated in its body; its body says what it reads first, what it returns and what it never does.
- [ ] **The return is small and shaped**: a length limit and a format the caller can act on without rereading the sources.
- [ ] **Its description says when to call it and when not**: including the cheaper alternative (answer inline when the answer is one file away).
- [ ] **Model fits the work**: judgement on the stronger model, gathering and mechanical work on the cheaper one; the choice is written in the definition.
- [ ] **It was reviewed as an agent design** by a reviewer that looks for limits copied from how people work and for the limits agents do have (no memory between calls, context, cost of parallel workers).

## 3. Routing and reachability (a setup, or one skill)

- [ ] **The numbers are measured, not guessed**: how many skills and agents a session lists, how many with a description, the listing's size against its budget [4], from a real session's listing.
- [ ] **Every primitive has a path** from something always seen (an instruction file, a listed description, an agent's preloaded skills, a roster) to its name; those with none are listed.
- [ ] **Project-only primitives are scoped to their project.**
- [ ] **The always-loaded index is generated** from the primitives, short, and names where to look, not what each thing does.
- [ ] **Tiers follow use**: which descriptions are listed is decided from invocation counts over a stated window, with the date of the last review.
- [ ] **Near-duplicates are named**: pairs whose descriptions would load for the same ask, each with a decision (merge, or a line in each saying which asks it leaves to the other).

## 4. An improvement edit (a write-back, a sharpened rule, a new line)

- [ ] **Evidence**: the observed failure, from a session record, a correction or an exam, cited; not a hunch.
- [ ] **The origin is named**: the primitive that taught the wrong thing or did not teach the right one; the edit is made there, once.
- [ ] **It is a delta**: one rule or one row added, changed or removed, with its reason. A file rewritten whole is a finding in itself, whatever the new text says [13]: report it, and ask for the delta and its evidence.
- [ ] **Replace before append**: the file was searched for the subject; an existing line was sharpened, or its being ignored moved it up a rung.
- [ ] **Observation and promotion are separate steps**: who observed is not the only one who decided; a rule the agents inferred about the principal's preferences went through the principal's stand-in and an adversary, and is held when they disagree.
- [ ] **What must still pass was run**: the primitive's regression cases, or the gap logged in the registry.
- [ ] **Revertible**: the commit, and the command that reverts it, are in the log.
- [ ] **Nothing private in a public primitive**: the incident and the principal's reasons stay in the private rationale.

## 5. A monitoring look

Trigger: an ask, or a line of the host's brief (a correction given twice, a skill reported as not found, a rising share of skills never used). It has no calendar of its own; a host that wants it weekly schedules the command that produces the numbers.

- [ ] **Window and sources stated**: which session records, which dates, how many sessions.
- [ ] **Use**: invocations per skill and per sub-agent; never used in the window; used but never by name (a routing success); listed with a description and never used (a listing cost with no return).
- [ ] **Failure signals, with their reliability**: tool errors and rejected tool calls (objective; filter the expected ones); corrections by the principal (reliable when stated); re-asks and abandonment (noisy: a lead to read, not a count to act on).
- [ ] **A sample was read** before any conclusion [22]: by a reader sub-agent on excerpts, never by the principal; up to about 30 sessions, stopping earlier once ten in a row add no new kind of failure; the failure kinds named, with one excerpt each.
- [ ] **Each number has what would game it** next to it (a ratio that improves while its guard worsens has not improved).
- [ ] **One change proposed**, at the highest rung that fits, with how it will be measured next time; nothing changed by the look itself.
- [ ] **Metadata only**: session, tool, path, skill name; no prompt or file content leaves the records.

## 6. A maintenance pass

Trigger (any one; none is a calendar): `team-exams --model <current model>` lists a primitive under `other_model`, `never`, `written` or `old_version`; `team-refs` prints a non-empty `due` or `problems`; the team's growth log has gained about ten lines since the last pass.

- [ ] **Model change**: when the model the organisation runs on changed, the registry's lines on the old model are treated as history; the most-used and most-guarding primitives are re-examined first; emphasis written for the old model is reviewed [7].
- [ ] **Review dates**: primitives and reference cards past their date are listed, each with a decision (re-verified, edited, retired).
- [ ] **Never examined**: active primitives with no registry line, or with cases never run (`team-exams`: `never`, `written`), are listed, most-used first.
- [ ] **Unused**: active primitives not used in the window are listed; each is kept with a reason, demoted to name-only, merged or retired.
- [ ] **No longer needed**: a primitive whose with-versus-without difference is zero or negative on the current model is retired or quarantined [10].
- [ ] **Third-party primitives**: each has a source, a pinned version and a review; an unpinned or unreviewed one is quarantined [17][18].
- [ ] **Retire, do not delete**: status changed, a growth line written, the files kept by version control.
- [ ] **Capacity**: the count of active primitives, and of always-loaded lines, against the last pass; growth is explained.

## 7. Review of a diff (agent-setup concern)

Findings only, in the opinion schema (severity, where, rule, fix).

- [ ] A new skill or sub-agent with no failing case, no exam, or no route: major.
- [ ] A new always-loaded line, or a hook that blocks or injects, without the principal's decision: blocker.
- [ ] A rule with no condition or reason, or emphasis without a costly breach behind it: minor; major when the rule is unconditional and plainly context-dependent.
- [ ] A source copied into a skill body instead of referenced; a reference with no date or no original: minor.
- [ ] A primitive that grew by regeneration (most of the file changed for one lesson): major.
- [ ] A sub-agent with tools beyond its job, or a method duplicated between an agent body and a skill: major.
- [ ] A description that overlaps a neighbour's without saying which asks each takes: minor.
- [ ] A third-party primitive added without source, version and review: blocker.
- [ ] Private material (an incident, a person, a client, a local path) in a public primitive: blocker.
