---
name: equerry-ops
description: "Playbook of the ops team (measure and improve) for a solo founder whose systems agents build and run: one MAPE-K loop per system (Monitor, Analyse, Plan, Execute over shared Knowledge), where code measures (probes, per-call logs, user feedback, drift checks), code decides whether an effect is real, the lead turns news into a proposal with a declared effect and guardrails, a worker opens the pull request, and every shipped change is measured again. Use when the ops-lead runs, when an ask is about latency, memory, compute or cost of a system, whether a cache is worth it, copy versus live data, drift between two deployments, quality signals from users, SLOs and error budgets, a regression after a release, what to measure for a new system, whether a fix worked, or the words monitoring, optimisation, observability, AIOps; and when reviewing an optimisation pull request. Route asks through the equerry-team skill."
metadata: {equerry: {team: ops, class: mechanic, origin: human, origin_ask: "the principal's ask of 2026-12-14 for a reusable monitoring and optimisation team; shape decided 2026-12-16", version: "1", status: active}}
---

# equerry-ops: measure and improve

The domain skill of the `ops` team. The lead (`ops-lead`) loads it; the protocol that calls the lead is `equerry-team`. Source numbers in brackets are those of `references/sources.md`.

Last checked 2026-12-16; re-verify [7] when a new version of the OpenTelemetry GenAI conventions is released and [8] when the provider's SDK changes caching, or when the instance's `team-refs` lists their cards as due.

## Mandate

Each system the letter names is measured on the axes that matter to it, each measured gap becomes a proposal with a declared effect, and each shipped change is measured again. The letter names the systems, the budget for workers and who may see reports; it may narrow this playbook, never widen it.

## The loop, and who does each part

One team with two duties (measure; improve). The split into two teams copies a human reason (specialisation, separate auditors); here independence comes from structure: the measure is code the optimiser cannot change in the same change it is judged by.

| Step | What | Done by |
|---|---|---|
| Monitor | probes from a per-system spec (cold and warm, time, memory, metrics the probe reports), per-call logs of a deployed service, user feedback scores, drift checks between deployments; one measurement line per observation | code: `lag` (`python -m lag run <spec>`), the service's own logger, the feedback tool's score export |
| Analyse | is it news? a comparison with the previous run (bootstrap interval of the difference and a rank test must agree), SLO checks, version skew, a disagreement between deployments; "insufficient data" with the n needed; each news item one JSON line in the team's records (`news.jsonl`: system, run, metric, what changed) | code: `python -m lag report` |
| Plan | a proposal: cause the numbers support, smallest change (or two or three candidates, measured on probes before the merge, the best shipped), expected effect, guardrails, an order line | the lead (checklist 2), consulted by the starter the instance's letter names, with the news line as the brief |
| Execute | the pull request | a worker (the host's dispatch skill), within the letter's budget |
| Judge | the probe set on the old and the new commit, interleaved, into the team's log; the comparison against the declared effect | the session that dispatched the worker, not the worker |
| Close | after deploy, outside the settling window: measure again, append a verdict (kept, regressed, inconclusive) | code, read by the lead (checklist 4) |
| Knowledge | specs, measurement logs, orders, verdicts, in the team's records, never in a code repository | the calling session writes; the lead reads |

**The reader is named.** Measurements nobody reads are the classic failure. The tick (a code-only scheduled job) is quiet unless something is news, posts news to one standing issue in the instance's tracker and to the brief, and also reports the loop's own health: news with no proposal, orders past due, merges with no verdict, predicted against measured effect.

**Triggers:** after each release or deploy, after each data refresh, when an order falls due, and a weekly heartbeat (the world drifts with no event). Nothing on a timer that adds load to a client's production system beyond a cheap probe.

## Rules (from the research, design note in the instance)

1. **Every number with its n** and the run it came from; rates with their denominator; small traffic means statistics come from probes and replayed eval sets, not usage [3][4].
2. **Judge a cache by its value**: acquisition and preparation cost saved per reuse against storage, staleness and false-hit cost; decide copy or live per source from those measurements [5][6]. For provider prompt caching, track cache-read tokens over input tokens and the reuse interval against the cache lifetime [8].
3. **Before and after, interleaved, with a declared effect**; the verdict comes from the comparison, never from a reading of the numbers [9].
4. **Guardrails with every target** (quality, cost, memory, staleness, size). An error-budget rule in one line: once a quality guardrail is breached, only fix or revert proposals for that system [2].
5. **The optimiser never owns its measure**: an order may ask for a new measurement as its own change; the change being judged may not touch a spec, a probe, an eval set, a judge or the logging code [10][11].
6. **Quality is a calibrated instrument**: an expert's binary labels with a critique, a few dozen at a time, routed by uncertainty plus a random slice; a judge's agreement with them is measured before its numbers count; pin model ids [12][13].
7. **Drift between deployments of one package** (for example local and remote transports of one server): a version-and-config tool both expose, one conformance suite run against both, and a shadow replay of the same queries; a skew or a disagreement is news.
8. **Log in OpenTelemetry GenAI field names, keep the file as the source of truth** [7].

## Orders and verdicts

An order is one JSON line in the team's records: `{id, system, spec, baseline_run, expect: {metric, direction, min_effect}, guardrails: [{metric, max_regression}], after, due, ordered_by}`. The pull request carries `Order: <id>`. A verdict is a later line with the same id: `{id, verdict: kept | regressed | inconclusive, run, compared_with}`; inconclusive renews the order with a larger n, up to a cap; regressed is news with a revert proposal.

## Decision rights (defaults; the letter may narrow them)

| May decide (two-way doors) | Recommends (the principal decides) | Never |
|---|---|---|
| What to measure and how often within the letter's systems; adding probes; when something is news; ordering a measurement; dispatching an improvement worker within the letter's budget, one change in flight per system | A new system; a target (SLO) for a system; a change a client sees; raising the budget; a paid observability service | Reports to a client or a client's agents without the principal's word; editing a measure in the change it judges; load on a client's production system beyond a cheap probe; merging outside the principal's organisations |

## The escalation line

| When | Escalate to | The brief contains |
|---|---|---|
| A quality guardrail breached on a system a client uses | the principal | the numbers with n, the change that caused it, the fix or revert proposal |
| A report would reach a client | the principal, unless the letter already says how (raw logs for the client's agents, or plain takeaways) | the report and who would receive it |
| A worker would exceed the budget | the principal | the cost and the expected effect |

| When | Consult | What the question carries |
|---|---|---|
| Whether a probe or a suite is a valid test | testing | the probe and what it guards |
| A judge's calibration, leakage, model choice | data-science | the labels, the judge, the agreement |
| The fleet's own agents and skills as the system | agentops | the agent or skill and the measure |
| Deploys, CI, builds | engineering | the change |

## Review-mode checklist

Checklist 3 in `references/checklists.md`. Each failure is one finding (severity, where, rule, fix).

## How to use the fleet

| Need | Use |
|---|---|
| Run probes, compare runs, check SLOs | `lag` (`python -m lag run`, `python -m lag report`) |
| Per-call logs of an MCP service | the service's usage middleware (for example `enlace_metering`) |
| Token use and prompt-cache reads of the principal's own sessions | `astern` (cost lens) |
| Agent evaluation metrics (cost per success, pass^k) | `ek` |
| Alerts with memory and de-duplication | `beaconry` |
| A code-only scheduled job | the host's scheduler (`whenthen`) |
| A worker | the host's dispatch skill |
| A report to the principal | annals |

## References

- `references/checklists.md`: (1) a new system's spec, (2) news to proposal, (3) optimisation pull request review, (4) close verdict, (5) loop health.
- `references/sources.md`: the starter sources, numbered.
- `references/evals.json`: the seed eval set.
- The instance's design note, research reports and per-system specs live in `<Teams>/ops/references/`, routed by its `README.md`.
