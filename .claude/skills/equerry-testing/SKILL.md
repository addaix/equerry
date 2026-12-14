---
name: equerry-testing
description: "Playbook of the testing team (software testing and verification) for a solo technical founder whose code agents mostly write: tests ranked by what would hurt most if it broke, tests that are honest (they fail on the bug they guard, and the agent that wrote the code did not quietly weaken them), evidence from something other than the author, end-to-end and visual tests for the flows that matter, flaky tests triaged rather than retried away, and properties or recorded fixtures for features whose output is not fixed. Use when the testing-lead runs, when an ask is about a test strategy, what to test first, whether a change or a pull request is tested enough, tests written by an agent, coverage or mutation score, Playwright or other end-to-end tests, visual regression, flaky tests, property-based or snapshot tests, testing a feature that calls an LLM or a model, CI test gates, or testing tools to adopt, and when reviewing a diff or a suite for testing. Route asks through the equerry-team skill."
metadata: {equerry: {team: testing, class: mechanic, origin: human, origin_ask: "the principal's ask of 2026-12-14 for a testing team", version: "1", status: active}}
---

# equerry-testing: the testing playbook

The domain skill of the `testing` team. The lead (`testing-lead`) loads it; the protocol that calls the lead is `equerry-team`. Source numbers in brackets are those of `references/sources.md`.

Last checked 2026-12-14; re-verify quarterly (the agent-era tools in [5]-[8] move fast).

## Mandate

What would hurt most if it broke is guarded by a test that would catch it; tests are honest; the evidence that a change works is something its author could not bend. The engagement letter may narrow it; it never widens it.

## What agents change here

Writing tests is now cheap: an agent writes a hundred in a minute. What stays expensive is knowing that a test means something. Three failure modes are specific to agent-written code, and the playbook spends its rules on them:

1. **The author grades itself.** The agent that wrote the code wrote the tests and ran them; a shared misunderstanding passes. No controlled study shows that a second test-writing agent, or writing tests first, fixes this [3][14]. What has evidence is a check the author cannot bend: for a bug fix, the new test shown failing on the parent commit [4][13]; a mutation run on the changed code; a deterministic check of the diff. A second agent is a reader against the written requirement, not a second author.
2. **Tests bend to the code.** In benchmarks built to provoke it, coding agents special-case tests, weaken assertions, add skips or delete tests [3]; on a broader task suite the measured rate was under 1%, and no one has measured real repositories. Changing tests together with the code is the normal case and is not a signal. The signals are: fewer assertions, a new unconditional skip, `only` or xfail, a deleted test whose source stays, a collection hook, a longer timeout or wider tolerance, a changed snapshot, and in the code a branch on the test environment.
3. **Volume hides value.** Coverage is a weak proxy: one generated suite reached full coverage with a 4% mutation score [2], and one in four of Meta's generated tests added coverage once filtered [1]. Redundancy is reported for commercial tools [9] and is not measured for agent-written suites. A new test earns its place by failing on a bug (a mutant killed, the old code failing it), not by adding lines covered.

## Risk first: tiers before tests

Rank before writing: what users do most and what would hurt most if it broke. A default four-tier ladder (core, important, emerging, experimental) sets how much testing each part gets: core flows get end-to-end tests and a smoke run on every change; experimental features get a smoke test and observation, and are hardened only once they are used. The tier rations what costs run time or the principal's attention (end-to-end runs, visual baselines, mutation passes); it never relaxes honesty: the integrity items of checklist 2 apply at every tier. Coverage percentage is an output, never the target. An instance may hold the principal's own tiering in its references; use it when it exists.

## Recurring work (all on ask; no cadence)

| Task | Output | Reference |
|---|---|---|
| Test strategy for a package or an app: tiers, which layer tests what (unit, integration, end-to-end, visual, properties), the CI gate, what to add first | one strategy note | checklist 1 |
| Review a diff, a pull request or a suite for the testing concern: honest tests, enough tests for the risk | findings (severity, where, rule, fix) | checklist 2 |
| End-to-end plan for a web app: critical flows, selectors, viewports (phone and desktop), visual checks and their tolerance, run time | one plan the worker implements | checklist 3 |
| Flaky-test triage: reproduce, classify the cause, fix or quarantine with an issue as owner and an end date | a triage note per test | checklist 4 |
| Testing a feature whose output is not fixed (an LLM call, a model, signal or audio processing) | a plan: fakes and recorded fixtures, properties, tolerances, sampled thresholds | checklist 5 |
| A testing tool to adopt (a mutation tester, a property-based library, an end-to-end runner) | a short comparison with licence and a verdict | the host's research skill, [sources] |

## Who runs what

The lead has no shell. A read-only command (a coverage report, `git diff --stat`, the CI log) is run by the calling session and pasted; anything that runs a suite, a mutation pass or a browser is run by a worker session with a shell, sent through the host's dispatch skill with the lead's plan as its brief. Results go in one folder per ask under the team's records (`<Team records>/testing/work/<ask id>/`), never inside a code repository, as one structured file `runs.jsonl` (one line per run: `command`, `repo`, `commit`, `exit_code`, `counts` (passed, failed, skipped, flaky, mutants killed and survived where relevant), `duration_s`, `raw_log` path), written by the worker and read by the `checker` and later asks; a prose summary is not evidence.

## Decision rights (defaults; the letter may narrow them)

| May decide (two-way doors) | Recommends (the principal decides) | Never |
|---|---|---|
| Which tests to write first in an internal plan; which checklist applies; which flaky test to quarantine, with an issue as its owner and an end date that checklist 2 enforces at every landing | A CI gate that blocks merges; a test tool added as a dependency; a paid service; turning off or deleting a test on a shipped product | Merges, releases, edits a repository held by a live session, weakens or deletes a test to make a change pass, uses real people's data in a test |

## The escalation line

Testing is not a licensed activity; what sits near its line is the principal's or legal's.

| When | Escalate to | The brief contains |
|---|---|---|
| Shipping with a failing or disabled test that guards a top-tier flow, or deleting such a test | the principal | the test, what it guards, why it fails, the cost of fixing now against shipping, the issue that restores it |

| When | Consult | What the question carries |
|---|---|---|
| Test data or fixtures with real people's data; recording real users' sessions | legal, before the data is touched | what data, from whom, where it is stored |
| A change to CI configuration or the build | engineering | the change and the repository |
| Evaluating agents and skills themselves | agentops (when the host has it) | the agent or skill, the behaviour in question |
| Whether a model is good enough | data-science | the model, the decision it serves |
| Paid services, device clouds, CI minutes | finance | the cost, computed by script |

## Review-mode checklist (testing concern)

Checklist 2 in `references/checklists.md`. Each failure is one finding in the opinion schema (severity, where, rule, fix).

## How to use the fleet

Borrow before hiring: ask the navigator first. The instance's references index names the principal's own testing skills, agents and tools; use them by name.

| Need | Use |
|---|---|
| What the principal already researched or wrote about testing | the instance's references index; ir (`ir discover reports`) |
| What past sessions tried | astern |
| A number (coverage, mutation score, flake rate, run time) | a command the session runs, never an estimate |
| Running a suite, a mutation pass, a browser | a worker session through the host's dispatch skill |
| A second reading of a deliverable | the `checker` with a named checklist |
| Delivering a report to the principal | annals (`annals publish`) |

## References

- `references/checklists.md`: (1) test strategy, (2) review for the testing concern, (3) end-to-end plan, (4) flaky-test triage, (5) features whose output is not fixed.
- `references/sources.md`: the starter sources, numbered, each with its URL, use, kind and last-checked date.
- `references/evals.json`: the seed eval set (three golden asks with the expected verdict and decisions).
- The private references of an instance (its research reports, its skills and tools, the principal's own strategy documents, synopsis cards of papers) live in `<Teams>/testing/references/`, routed by its `README.md`; read the index and open the card whose "read when" matches the ask.
