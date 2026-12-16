# Ops checklists

Numbered items so a checker scores the same items every round. Sources in brackets are those of `sources.md`.

## 1. A new system's measurement spec

1. The system, its owner (who holds the code) and what the team may and may not touch are named.
2. Each probe says what it stands for in real use (a user's turn, a data refresh, a build), and runs the way the system runs (a fresh process per command if that is how it is used).
3. Cold and warm are separated (warm-up repeats marked) where caches exist.
4. Each probe has a timeout and a memory limit; heavy probes run at most two at a time.
5. Probes read no client personal data unless the letter allows it, and add no more than a cheap probe's load to a client's production system.
6. Metrics a probe reports carry their unit and, for rates and means, their n.
7. Objectives (SLOs) are proposed with their statistic (p95, median, max) and bound, marked provisional until the principal agrees.
8. The spec and its log live in the team's records or a private repository, never a public one.
9. A baseline run exists before any proposal.

## 2. News to proposal

1. The news is quoted from the report with its n and run ids, not paraphrased.
2. The cause named is one the numbers support; what they do not show is said.
3. The change is the smallest that would move the metric.
4. The expected effect is declared: metric, direction, minimum effect.
5. Guardrails are named (quality, cost, memory, size, staleness) with their allowed regression.
6. The change does not touch a spec, a probe, an eval set, a judge or the logging code [10][11].
7. The order line is valid JSON with every field of the playbook's order shape.
8. Only one change is in flight for the system.
9. The worker brief stays within the letter's budget and names the owner's repository and rules.

## 3. Optimisation pull request review

1. Scope: `git diff --name-only` shows no spec, probe, eval set, judge or logging file (rule 5); if one is touched, it is a blocker unless the PR is itself the order's measurement change.
2. The PR body carries `Order: <id>`.
3. The probe set was run on the old and the new commit, interleaved, by the session that dispatched the worker (not the worker), and the comparison is in the PR (`lag report` output), with run ids found in the team's measurement log.
4. The declared effect is met with an interval excluding zero and the rank test agreeing [9].
5. Every guardrail held.
6. Equivalence of outputs is shown where the change must not change results (identical matches, identical answers on the eval set).
7. No cache was added without its invalidation rule and a measure of staleness or false hits [5].

## 4. Close verdict

1. The deploy that shipped the change is identified (version or commit), and the settling window is excluded.
2. The re-measure uses the same spec version as the baseline.
3. Verdict: kept (effect met, guardrails held), regressed (a guardrail breached or the effect reversed), or inconclusive (too few values: renew the order with the n needed).
4. The predicted and measured effects are both recorded, so the lead's calibration can be read later.

## 5. Loop health (weekly)

1. News older than the letter's window with no proposal.
2. Orders past due.
3. Merges carrying `Order:` with no verdict.
4. Probes failing or timing out repeatedly.
5. Predicted against measured effect over the last orders.
6. Worker spend against the budget.
