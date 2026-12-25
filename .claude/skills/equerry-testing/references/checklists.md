# Testing checklists

Items marked (rule) can be checked by a command rather than read: the reviewer asks for that command's output and judges only what no rule can answer. Each checklist is something the `checker` sub-agent can verify a deliverable against: every item is a yes or no with the evidence that makes it yes. Numbers in brackets point to `sources.md`. Last checked 2026-12-25.

## 1. Test strategy for a package or an app

- [ ] **Tiers stated**: the parts of the product ranked by use and by harm if broken (core, important, emerging, experimental, or the instance's own ladder), each with the testing it gets.
- [ ] **Current state measured, not guessed**: what runs today, where (locally, CI), how long it takes, what is red or skipped, with the command that showed it.
- [ ] **One layer per risk**: each top-tier risk is assigned to the cheapest layer that would catch it (unit, integration with fakes, end-to-end, visual, properties); end-to-end only for flows a lower layer cannot see [10].
- [ ] **Smoke first**: a build-and-start check of the product runs on every change, in minutes.
- [ ] **Value, not volume**: the plan judges new tests by bugs they would catch (a mutant killed, the old code failing them), with coverage reported as an output [1][2].
- [ ] **Independent evidence**: for top-tier changes, the evidence is a check the author could not bend: for a bug fix, the new test's failing output on the parent commit [4][13]; a mutation run on the changed files; or a fresh-context reader checking the diff against the written requirement [4][17]. A second test-writing agent is an option without controlled evidence [14]; a plan that uses one says so.
- [ ] **CI gate named**: what blocks a merge, what only warns, and how long the gate may take.
- [ ] **First three actions**: the three tests or checks to add first, each with its tier and the command that will run it.

## 2. Review of a diff, a pull request or a suite (testing concern)

1. **Tests changed with the code.** (rule) If a test file changed in the same diff as the code it tests: each changed assertion, removed test, new skip, `xfail`, retry, widened tolerance or updated snapshot has a stated reason. Missing reason: major [3]. Tests added or extended with the code are the normal case and are not a finding.
2. **No special-casing in the code.** (rule) The production diff has no branch on a test's inputs, names or environment, no hard-coded expected value, and no early success exit [3].
3. **Tests fail on the bug.** New tests for a fix fail on the code before the fix; the evidence is the test's failing output on the parent commit, with the commit id; 'written first' without the red run shown is a claim; a failure by import error does not count [4][13].
4. **Risk covered.** The changed behaviour in a top-tier part has a test at the right layer; a new public function has at least one test or doctest.
5. **Assertions mean something.** No test without an assertion on the outcome; no assertion only on a mock having been called when the outcome can be checked; no `assert True`-like checks.
6. **Expected values come from the requirement.** Each new expected value traces to the issue, the docstring or the user story, not to the code's own output, and no test computes its expected value by calling the code under test. A test that pins current behaviour is named a characterization test [15].
7. **Determinism.** (rule) No sleeps for timing, no order dependence, no network or clock without a fake or a recorded fixture; seeds fixed where randomness is used [11].
8. **Snapshots and golden files.** Every updated snapshot, golden file or visual baseline was looked at, with no blanket update: the diff of the snapshot is in the change and explained. This holds for a first one too: a tool that saves a missing baseline and passes has approved whatever it saw [21].
9. **Flaky marks.** (rule) A retry or quarantine mark names its issue (the issue is the owner; an agent session does not outlast its turn) and an end date; any mark in the repository whose end date has passed is a finding at every landing (checklist 4).
10. **Run evidence.** The suite was run on the final commit, and the command and result are in the pull request or the ask's work folder. The account of the testing also says what was not tested and what was assumed: a pass count alone is not evidence of either [20].
11. **Own parts stay real.** (rule for the list, judgement for each) No test replaces a private name of the project itself (`monkeypatch.setattr` or `mock.patch` on `_something`, `vi.mock` of a neighbouring module) or asserts calls between the project's own modules: pass the thing in, or test the decision as a function of data. (That a private name counts like a call between modules is an inference from [19].) Exception: what the test replaces is the project's own last adapter before an outside service. Severity minor unless it hides the outcome [19].
12. **The project's own database is real in tests**: the same database product as production, never a mock and never an in-memory stand-in of another product. Where it cannot run, the decisions are tested without it and no integration test is claimed. State is read back from the database, not from the object passed in [19].
13. **Messages that leave** (an email, a payment, a call that others can see): the test states the content as a literal written by hand, the number of calls, and that nothing else was sent [19].
14. **Each new test earns its place**, whatever the coverage: one can name the promise it protects; it would stay green if the code were rewritten and kept the promise; it goes red when the promise is broken; the code is complex, matters, or is where the parts meet (then an integration test). A test that fails one of the four is rewritten or dropped before landing [19]. Removing an existing test stays the principal's decision where the decision rights say so.

## 3. End-to-end plan for a web app

- [ ] **Story first**: each flow is written once as actions in domain terms and replayed at the cheapest layer that reaches its logic; key paths are also played in a real browser. Where the app has a command layer, record there; a recording made from clicks replays only at the surface.
- [ ] **Flows**: the top-tier user flows, five or fewer to start, each as steps a user does and the outcome they see.
- [ ] **Selectors by role and label** (accessible names, test ids where needed), not by layout or CSS classes [5].
- [ ] **Waits by condition**, never by fixed time (the runner's auto-waiting and web-first assertions) [5].
- [ ] **Viewports**: a phone and a desktop size for each flow that a phone user reaches.
- [ ] **Data**: each test sets up its own state through the product's API or a fixture, and cleans up; no dependence on test order.
- [ ] **Visual checks**: only where layout is the product; a stated pixel or ratio tolerance; masks for dynamic regions; snapshots reviewed before they are accepted [5].
- [ ] **Failure evidence**: trace, screenshot and video kept on failure, path stated [5].
- [ ] **Agent-written or self-healed tests**: a generated test or a healed selector is a proposed diff that a reviewer accepts, never applied silently [6][9]. A heal changes locators or waits only; a changed `expect` line or a longer timeout is a checklist 2 finding. No controlled study of these healers exists [6].
- [ ] **Runner settings**: retries only when a fail-then-pass fails the run or is counted in it; a stray `only` fails CI; a trace is kept on the first retry [5][18].
- [ ] **Run time**: the plan states the expected duration, what runs before landing and what runs after a deploy; a calendar run only where a scheduled routine exists (consent class `schedule`).

## 4. Flaky-test triage

- [ ] **Reproduced**: the failure rate measured over repeated runs (the command and N), in random order and in isolation [11].
- [ ] **Cause classed**: async wait, order dependence, shared state, time, network, randomness, resource, or the product itself is flaky (a real bug) [11].
- [ ] **Real bug ruled out** before the test is blamed.
- [ ] **Fix or quarantine**: fixed with the cause removed; or quarantined with its issue as owner and an end date, still running and reported but not blocking; and an exit rule (so many consecutive green runs); checklist 2's flaky-marks item catches it when the date passes [11][18].
- [ ] **No silent retries**: a retry is a detector only when a fail-then-pass is reported and counted; a retry setting that turns the run green without that is a finding [18].

## 5. Features whose output is not fixed (LLM calls, models, signal and audio)

- [ ] **Seam**: the model or service sits behind an argument or interface so tests run with a fake or a recorded fixture; no live call in the default suite, and recorded replies never write in CI [12].
- [ ] **Structure checked exactly**: schemas, types, required fields and invariants of the output are asserted exactly even when the content varies.
- [ ] **Properties**: relations that must hold for any input (round trips, invariants, metamorphic relations such as "a louder input gives a louder output") written as property-based tests [7][8]; an agent-written property is kept only after it fails on a seeded fault [16].
- [ ] **Tolerances stated**: numeric outputs compared with a stated tolerance or against a golden file, with the seed fixed.
- [ ] **Sampled checks**: where live behaviour must be tested, a number of samples, a pass threshold and whether one success is enough or every call must work stated, run outside the per-change gate, with its cost.
- [ ] **Judge models**: a model grading outputs is itself checked against a small labelled set before its verdicts are trusted.
