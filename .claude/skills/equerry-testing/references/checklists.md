# Testing checklists

Items marked (rule) can be checked by a command rather than read: the reviewer asks for that command's output and judges only what no rule can answer. Each checklist is something the `checker` sub-agent can verify a deliverable against: every item is a yes or no with the evidence that makes it yes. Numbers in brackets point to `sources.md`. Last checked 2026-12-14.

## 1. Test strategy for a package or an app

- [ ] **Tiers stated**: the parts of the product ranked by use and by harm if broken (core, important, emerging, experimental, or the instance's own ladder), each with the testing it gets.
- [ ] **Current state measured, not guessed**: what runs today, where (locally, CI), how long it takes, what is red or skipped, with the command that showed it.
- [ ] **One layer per risk**: each top-tier risk is assigned to the cheapest layer that would catch it (unit, integration with fakes, end-to-end, visual, properties); end-to-end only for flows a lower layer cannot see [10].
- [ ] **Smoke first**: a build-and-start check of the product runs on every change, in minutes.
- [ ] **Value, not volume**: the plan judges new tests by bugs they would catch (a mutant killed, the old code failing them), with coverage reported as an output [1][2].
- [ ] **Independent evidence**: for top-tier changes, the evidence is mechanical, not the author's word: the new test run on the parent commit (fails there), a mutation run on the changed code, or a test committed and frozen before the code [1][2][3]. A second agent writing tests counts only when separated by permission, and is unproven (no controlled study found as of 2026-12).
- [ ] **CI gate named**: what blocks a merge, what only warns, and how long the gate may take.
- [ ] **First three actions**: the three tests or checks to add first, each with its tier and the command that will run it.

## 2. Review of a diff, a pull request or a suite (testing concern)

1. **Tests changed with the code.** (rule) If a test file changed in the same diff as the code it tests: each changed assertion, removed test, new skip, `xfail`, retry, widened tolerance or updated snapshot has a stated reason. Missing reason: major [3].
2. **Tests fail on the bug.** New tests for a fix fail on the code before the fix; the evidence is a run on the parent commit (or a test committed and frozen before the fix, with that run shown), never the author's statement [2][4].
3. **Risk covered.** The changed behaviour in a top-tier part has a test at the right layer; a new public function has at least one test or doctest.
4. **Assertions mean something.** No test without an assertion on the outcome; no assertion only on a mock having been called when the outcome can be checked; no `assert True`-like checks.
5. **Determinism.** (rule) No sleeps for timing, no order dependence, no network or clock without a fake or a recorded fixture; seeds fixed where randomness is used [11].
6. **Snapshots and golden files.** Every updated snapshot was looked at: the diff of the snapshot is in the change and explained.
7. **Flaky marks.** (rule) A retry or quarantine mark names its issue (the issue is the owner; an agent session does not outlast its turn) and an end date; any mark in the repository whose end date has passed is a finding at every landing (checklist 4).
8. **Run evidence.** The suite was run on the final commit, and the command and result are in the pull request or the ask's work folder.

## 3. End-to-end plan for a web app

- [ ] **Flows**: the top-tier user flows, five or fewer to start, each as steps a user does and the outcome they see.
- [ ] **Selectors by role and label** (accessible names, test ids where needed), not by layout or CSS classes [5].
- [ ] **Waits by condition**, never by fixed time (the runner's auto-waiting and web-first assertions) [5].
- [ ] **Viewports**: a phone and a desktop size for each flow that a phone user reaches.
- [ ] **Data**: each test sets up its own state through the product's API or a fixture, and cleans up; no dependence on test order.
- [ ] **Visual checks**: only where layout is the product; a stated pixel or ratio tolerance; masks for dynamic regions; snapshots reviewed before they are accepted [5].
- [ ] **Failure evidence**: trace, screenshot and video kept on failure, path stated [5].
- [ ] **Agent-written or self-healed tests**: a generated test or a healed selector is a proposed diff that a reviewer accepts, never applied silently [6][9].
- [ ] **Run time**: the plan states the expected duration, what runs before landing and what runs after a deploy; a calendar run only where a scheduled routine exists (consent class `schedule`).

## 4. Flaky-test triage

- [ ] **Reproduced**: the failure rate measured over repeated runs (the command and N), in random order and in isolation [11].
- [ ] **Cause classed**: async wait, order dependence, shared state, time, network, randomness, resource, or the product itself is flaky (a real bug) [11].
- [ ] **Real bug ruled out** before the test is blamed.
- [ ] **Fix or quarantine**: fixed with the cause removed; or quarantined with its issue as owner and an end date, still running and reported but not blocking; checklist 2 item 7 catches it when the date passes [11].
- [ ] **No silent retries**: a retry setting added to make the suite green is itself a finding.

## 5. Features whose output is not fixed (LLM calls, models, signal and audio)

- [ ] **Seam**: the model or service sits behind an argument or interface so tests run with a fake or a recorded fixture; no live call in the default suite [12].
- [ ] **Structure checked exactly**: schemas, types, required fields and invariants of the output are asserted exactly even when the content varies.
- [ ] **Properties**: relations that must hold for any input (round trips, invariants, metamorphic relations such as "a louder input gives a louder output") written as property-based tests [7][8].
- [ ] **Tolerances stated**: numeric outputs compared with a stated tolerance or against a golden file, with the seed fixed.
- [ ] **Sampled checks**: where live behaviour must be tested, a number of samples and a pass threshold stated, run outside the per-change gate, with its cost.
- [ ] **Judge models**: a model grading outputs is itself checked against a small labelled set before its verdicts are trusted.
