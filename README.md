# equerry

An organisation layer for a fleet of coding agents, for one principal who cannot read everything.

An equerry is the officer who manages a sovereign's day. This one manages yours when your work is done by many autonomous agents: it knows who is doing what, predicts which of their recommendations you would object to, has managers review the work by concern, briefs you on a cadence with only what needs you, takes "remind me of X" and decides when and how, and lets you act from a phone. Voice is a layer on top of it, not its core.

**Status (2026-12-10): the desk works as a library and a command line; the visual and voice surfaces are designs.** In code: the desk contract (one JSON Schema, validation, generated Python and Zod types; [ADR 0001](docs/adr/0001-the-desk-contract-is-a-public-package.md)), its store and event log, the verbs (`submit`, `record`, `apply`, `respond`, `attempt`), the consent table and gate with a per-desk `gate.json` ([docs/consent-table.md](docs/consent-table.md)), ranked item reads, decision statistics, the teams' logs and rosters, and `equerry kit` for installing and updating what equerry ships ([docs/kit.md](docs/kit.md)). The desk's verbs and reads are also commands of `python -m equerry`, with the `cli` extra: `pip install "equerry[cli] @ git+https://github.com/addaix/equerry"` (`kit`, `ask`, `projects`, `client`, `walls` and `catalogue` need no extra). `equerry.ask` asks the principal for a secret or a yes in a page on their own computer instead of the terminal, so neither passes through an agent ([docs/projects.md](docs/projects.md#the-terminal-is-the-exception)). `equerry.rounds` runs a decision round: the open decisions one at a time, most pressing first by a weighted rule kept as data, several at once when one principle settles them, each answer signed, read back when it matters, and kept with what became of it ([ADR 0002](docs/adr/0002-decision-rounds.md)). A working first version of the "representative" (the principal's preference model and the reviewer that uses it) is built on sibling tools. The rest is design and research under `docs/`. The name was checked free on PyPI, npm, crates.io and GitHub on 2026-11-09 and is reserved for this project.

## What it is made of

| Role | What it does | Shape |
|---|---|---|
| Bosun (chief of staff) | the one agent the principal talks to; relays the fleet's state and open loops and passes the principal's orders to the crew; never does the work itself | an agent with read tools and a proposal channel |
| Representative | rates a recommendation's disagreement risk against the principal's recorded positions, with the reason | a reader over a sourced record; a verdict schema |
| Managers by concern | design, architecture, privacy, business, people, marketing: each reviews with a checklist, fresh context, read-only | one strong model, N checklists; opinions in one schema |
| Meta-judge | collapses findings into exception items, under a daily cap | a brief |
| Desk | the items that need the principal, with recommendation and predicted objection | a store with one schema, rendered on a phone |
| Brief | "what needs me", on a cadence (per weekday, local time), from sessions, GitHub, chat, mail | ingest → rank → compose → render → deliver → feedback |
| Reminders | intent + trigger policy + channel policy + escalation; timing inferred when not given | a store and a scheduler |
| Memory | every verdict and override logged; the record learns from corrections, not from re-mining | an append-only log and a reviewed consolidation |
| Gate | act without the principal only when the action is reversible by rule AND the representative says low risk | one rule |

**The bosun.** On a ship the bosun passes the captain's orders to the crew and reports back; here it is the agent the principal talks to, by text or voice, for two things: what the fleet is doing (sessions, open loops, what needs them) and carrying their orders to the sessions that do the work. It dispatches; it never does the work itself. Older documents and some identifiers (the `equerry-secretary` skill, `raised_by: secretary`) still say *secretary*; both words mean this role.

The design is in [docs/architecture.md](docs/architecture.md). The research that led to it is in [docs/research/](docs/research/README.md).

The desk's one record (the item, its states, verbs and event log) is specified in [docs/item.md](docs/item.md) with its JSON Schema in [equerry/schemas/](equerry/schemas/) (`python -m equerry validate-file <path>` checks a document); what agents may do without asking is the [consent table](docs/consent-table.md), with the default as data in [templates/consent.yaml](templates/consent.yaml).

## Teams

Domain work (legal, finance, people, bizdev, marketing, product, engineering, ventures, data science) is done by **teams**: one generalist lead per domain (a sub-agent with its domain skill preloaded, read-only tools and the checker behind it), working under a written engagement letter, judging coverage from artefacts before acting, and growing its skills only from checked work, decided by the calling session with no approval step (the teams are agents: no growth budget, nothing to sign; only the consent table's `ask_first` classes wait for the principal). The design is in [docs/teams.md](docs/teams.md). Everything is agent skills and sub-agent files under `.claude/`; there is no code.

| Kind | Name | What it does |
|---|---|---|
| Skill | `equerry-team` | the calling session's protocol: frame, assess, act, verify, distil; the letter, roster, log and check formats; templates |
| Skill | `equerry-lead` | the lead's side, preloaded by every lead: what it reads, what it returns per verdict, the reply shape, how it proposes a primitive as text |
| Skill | `equerry-council` | several leads on one question, the contradictor always, disagreements kept |
| Skill | `equerry-team-review` | optional, when the brief shows a team struggling or on request: recurring gaps, unused or harmful primitives, false-coverage rate, pruning |
| Skill | `equerry-secretary` | the front desk, on demand: a ranked, capped brief of what needs the principal; "remind me of X" as a desk item; routing an ask to a team |
| Skill | `equerry-project` | open, list, create or park a project by name: resolves it in the principal's registry (`projects/`), opens its own repo; see [docs/projects.md](docs/projects.md) |
| Skills | `equerry-<team>` | each domain's playbook: recurring tasks, escalation line, checklists, dated sources |
| Agents | `<team>-lead` | one lead per team; default tools Read, Grep, Glob, WebSearch and WebFetch: no shell, no write tool, so the calling session runs every command and writes every file (it may give a lead more for one ask) |
| Agents | `contradictor`, `checker`, `navigator` | shared staff: find what does not hold; verify against a checklist; know which tools already exist |

A host turns teams on with a `## equerry` block in its `CLAUDE.md`: six lines (where letters, logs, the dossier, venture pages, the navigator and the desk live) plus optional `Fleet map:` and `Catalogue:` lines for the navigator (the second names tools the host could install: [docs/catalogue.md](docs/catalogue.md)); the bosun adds `Brief sources:` and `Briefs:`. See `docs/teams.md`, "Seams". The leads are registered agents when the session starts in the host directory, whose `.claude/agents/` links to this repository's; from anywhere else the calling session inlines them (`equerry-team`). For a principal who is not a developer (fewer teams, named in an intake interview; a gate on growth; chat first), see [docs/teams.md](docs/teams.md#a-principal-who-is-not-a-developer).

## Relation to its siblings

equerry is glue, not a new framework. It composes tools that exist: [crowsnest](https://github.com/thorwhalen/crowsnest) (watch the live sessions), [openloops](https://github.com/thorwhalen/openloops) (obligations between you and your agents), [astern](https://github.com/thorwhalen/astern) (mine past sessions), [acquaint](https://github.com/thorwhalen/acquaint) (records of people, including the principal's own record that the representative reads), [annals](https://github.com/thorwhalen/annals) (where agents publish for a phone), [correspond](https://github.com/thorwhalen/correspond) (one facade over GitHub, mail, Slack, WhatsApp and push channels). Where a capability is missing, it is built in the sibling that owns that kind of thing, and equerry wires it.

A private companion book exists in addaix/intention-and-attention (private).

## Installing what equerry ships: `equerry kit`

`equerry.kit` installs the shipped skill, hook, hook entries and `CLAUDE.md` block so that they can be updated, checked and undone on the machine they are on: tool-owned files live in numbered generations behind one `current` link, shared regions follow a conffile rule (your edits are kept, never overwritten), and an update is verified, tried in a throwaway home, health-checked and rolled back on its own. It needs only the standard library and `dol.atomic`. See [docs/kit.md](docs/kit.md).

## Licence

MIT.
