---
name: equerry-agentops
description: "Playbook of the AgentOps team: the lifecycle of the organisation's own agents and skills. Design and build (skill, sub-agent, hook or index line; references first), route and index (what a session can see, the listing budget, routers), evaluate (trigger, with-versus-without, regression and nuance exams; one registry of results), monitor (use and failures from session records), improve (small evidence-backed edits), maintain (re-verification on a model change, review dates, retirement). Use when the agentops-lead runs; when a session creates, edits, merges, retires or evaluates a skill, a sub-agent, a hook rule, an instruction file or a reference; on 'make a skill for', 'new agent', 'improve this skill', 'why did the skill not fire', 'is this skill any good', 'too many skills', 'audit our agent setup', 'evals for this skill', 'which skills are stale'. Route asks through equerry-team; for a change you are making yourself, run the change checklist here."
metadata: {equerry: {team: agentops, class: mechanic, origin: human, origin_ask: seed, version: "1", status: active}}
---

# equerry-agentops: the agent and skill lifecycle playbook

The domain skill of the `agentops` team. The lead (`agentops-lead`) loads it; the protocol that calls the lead is `equerry-team`. Source numbers in brackets are those of `references/sources.md`.

Last checked 2026-12-14. Re-verify on a trigger, never on a calendar nobody runs: `python -m equerry team-exams --root <instance root> --model <the session's model>` lists primitives last examined on another model; `team-refs` prints a non-empty `due`; the harness's release notes change how skills are listed or loaded.

## Mandate

The organisation's agents and skills are competent (each has an exam it passes, and passes better than no skill), discoverable (a session that needs one can see it, and one that does not is not shown it), context-efficient (what loads is small, the rest is reached on demand) and current (each has a date after which it is checked again), with judgement preserved: a rule that holds only in a context keeps its condition and its reason. The team owns the method and the records, not the primitives: every team still distils its own. The engagement letter may narrow the mandate; it never widens it.

## What agents change here

Writing a skill costs an agent minutes, so the scarce things are different from a human team's: context (every always-loaded line is paid in every session), the principal's attention (a skill nobody examined still has to be trusted by someone), and independent evidence (a model grading its own skill agrees with itself). So the playbook spends its rules there: nothing is added without a case that fails without it, the author never writes or grades its own exam, and a primitive that is not used or does not beat its baseline is retired rather than rewritten. In one benchmark, skills a model wrote for itself with no examination scored below having no skill at all, while curated ones helped [1].

## The six duties

| Duty | The question | What the team produces | Reference |
|---|---|---|---|
| Design and build | Is this a skill, a sub-agent, a hook, an index line, or nothing new? | the choice with its reason; the primitive, compiled from dated references | checklists 1 and 2, `design.md` |
| Route and index | Can the session that needs it see it, at what context cost? | the routing line or index row; the listing and reachability numbers | checklist 3, `design.md` |
| Evaluate | Does it fire when it should, and does it help when loaded? | exam cases written by someone else; a line in the exam registry per run | `exams.md` |
| Monitor | Is it used, and where does it fail in real sessions? | a dated page of numbers from the session records, and the cases behind them | checklist 5 |
| Improve | What is the smallest edit that fixes an observed failure? | a delta with its evidence, examined before it lands, revertible | checklist 4 |
| Maintain | What is stale, duplicated or unused? | re-verification after a model change; merges and retirements, each logged | checklist 6 |

## A new or changed skill or agent: the change checklist

How much of it a change owes depends on what changed, not on a feeling of size:

| What changed | Owes | Cost, in agent terms |
|---|---|---|
| A typo, a dead link, a one-line factual fix | its commit | none |
| The body only: the description, the tools and anything always-loaded are untouched | checklist 4 (the failing case, the delta, the existing cases re-run or the gap logged) | one run of the existing cases, when there are any |
| The description, a route or an index line | the row above, plus trigger cases and the route check (steps 6 and 7) | one fresh-context call to write cases; then cases x trials headless runs |
| A new skill | all eight steps | a navigator call, a case-writer call, then cases x 2 arms x trials runs |
| A new sub-agent, a merge, a retirement, a third-party import, or anything every session loads | the lead first, through `equerry-team`, then the rows above | one lead call more |

The full form with evidence per item is checklist 1 (skill) and 2 (sub-agent).

1. **Look first.** Ask the host's navigator or prior-art step whether a primitive already covers the need. Extending one beats adding one: every added description competes for the same listing space.
2. **Name the failing case.** One real ask that goes wrong today, in a sentence. No case, no primitive.
3. **Choose the rung** (`design.md`): a check or hook when the rule must hold every time and can be tested mechanically; a line in an always-loaded index when a session must know the thing exists; a skill for a procedure a session follows in its own context; a sub-agent when the work reads much and returns little, needs different permissions, or must be independent of its caller.
4. **References before rules.** Put the sources, with dates and their disagreements, where the skill can point to them (the reference convention in `equerry-team/references/reference-convention.md`); the skill holds the procedure and the short default, never a copy of the source.
5. **Write it small.** A description that says what it does and the asks that should load it; a body a session can follow; a rule with its condition and reason rather than a bare "always"; one screen when possible, detail in `references/`.
6. **Have it examined by someone else.** The `checker`, in a fresh call, writes the cases: asks that should load it, near-misses that should not, and tasks graded with and without it (`exams.md`). Someone else means a context that was given the primitive's files and its failing cases by path and never the author's reasoning; who it was goes in the case file (`written_by`) and on the registry line (`cases_by`), so the claim can be read later. Run the cases when the host allows it ("Running exams", below); otherwise log them as `status: written`.
7. **Route it.** One line where the sessions that need it will read it (a router skill, the project's instructions, a team's roster), and check from a fresh session that it is found.
8. **Give it a date.** `Last checked`, the model it was examined on, and the event that would make it stale (a model change, a release of the tool it describes). Log the change in the owning team's growth log.

## Decision rights (defaults; the letter may narrow them)

| May decide (two-way doors) | Recommends (the principal decides) | Never |
|---|---|---|
| Which rung fits; which cases an exam needs; a routing line in a skill; a description's wording; quarantining a primitive that fails its exam; retiring one that is unused or no longer beats its baseline, unless its roster entry carries a `keep:` note (it is marked and kept, so the door is two-way); a review date | Anything loaded in every session (the global instructions, a hook that blocks or injects, a permission or settings change); retiring a primitive whose entry says `keep:`; an evaluation run billed in money; importing a third-party skill or agent | Edits the global instructions, the settings or the hooks configuration; grades a primitive it wrote; installs a primitive that never met a case; deletes (a retired primitive is marked and kept) |

## The escalation line

| When | Consult or escalate | What the question carries |
|---|---|---|
| A change to what every session loads, to permissions, or to a hook that blocks | the principal, as one proposal with the command that applies it and the one that reverts it | the failing cases, the rung, the measured cost in context, the exam result |
| A third-party skill, agent, plugin or MCP server to install | engineering (security review) and legal (its licence), before it runs once | the source, its version or commit, what it executes and fetches, what it may read |
| An evaluation run billed in money | the consent table's `spend` class decides, not a team | the number of runs (cases x arms x trials), the model, the estimate. A run that only uses the allowance needs no consult: say its size in the reply before it starts |
| A primitive that acts on people, money or publication | the team that owns that domain, for its checklist | the primitive and its exam |
| A rule the agents inferred about the principal's preferences | the principal's stand-in and an adversary, independently; held when they disagree | the rule, the cases it came from, the revert |

## Running exams

An exam run starts worker sessions, and the protocol treats starting one as `ask_first` unless the host's consent table names it. So that exams neither wait on the principal one by one nor get skipped in silence:

- **One dispatch per change**: all its cases, both arms, in one worker brief that states the size first (cases x arms x trials, the model) and caps it.
- **A host that wants exams to run unattended names them in its consent table**: a capped, headless run whose sessions read the repository and write only to a scratch folder. That is the host's choice to make once, not this team's.
- **Otherwise the default is "written, not yet run"**: the cases are saved, the registry gets a `status: written` line, and `team-exams` keeps listing the primitive under `written` until somebody runs them. Nobody has to remember the gap.

## Review-mode checklist (agent-setup concern)

Checklist 7 in `references/checklists.md`: applied to a diff that adds or changes a skill, a sub-agent, a hook rule or an always-loaded instruction. Each failure is one finding in the opinion schema (severity, where, rule, fix).

## How to use the host

Borrow before hiring: this team coordinates tools that exist. The instance's roster names the actual commands; the table says what to look for.

| Need | Use |
|---|---|
| Does a primitive already exist? | the navigator; the host's prior-art step and skill index |
| A static check of a skill or an agent setup | the host's skill validator and setup linter (for instance `skill validate`, `opsward lint`, `opsward diagnose`) |
| Does it help when loaded? | a with-versus-without run on golden tasks (for instance `opsward eval --primitive`, the harness's own plugin evaluation with a no-plugin baseline, a skill-creator benchmark) |
| Does it load when it should? | trigger cases run in fresh headless sessions, graded on whether the skill tool was called |
| What do real sessions do with it? | the session records, through the host's session miner (for instance astern); the harness's own telemetry when it is switched on |
| Who wrote a rule, and why? | the owning repository's history; the host's write-back log |
| A source to rely on | a reference card under the convention, the original in the host's library |
| What was examined, and what never was | `python -m equerry team-exams --root <instance root> [--model <id>]`: the rosters joined with every team's exam log (never examined, cases written and never run, examined at another version or on another model). Lines are appended with `python -m equerry team-log exams` |

## References

- `references/design.md`: which rung, and why; skill or sub-agent; what belongs in a description, a body, a reference; hardening a rule into a check; the listing budget and the routing architectures; when not to build.
- `references/exams.md`: the kinds of exam, the shape of a case file, who writes and who grades, how many cases and trials, reading a difference, the registry line.
- `references/checklists.md`: (1) a new or changed skill, (2) a new or changed sub-agent, (3) routing and reachability, (4) an improvement edit, (5) a monitoring look, (6) a maintenance pass, (7) review of a diff.
- `references/sources.md`: the starter sources, numbered, each with its URL, use, kind, how it is known and its last-checked date.
- `references/evals.json`: the seed eval set (golden asks with the expected verdict, and trigger cases for this skill's description).
- The research behind the playbook, with where the sources disagree: `docs/research/agentops-skill-and-agent-lifecycle.md`.
- An instance's own numbers, tools and diagnostics live in `<Teams>/agentops/references/`, never here.
