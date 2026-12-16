---
name: equerry-bizdev
description: "Playbook of the bizdev team (sales and business development) for a solo founder who sells expert services (projects, retainers, part-time roles, training): pipeline review with MEDDICC, proposals and statements of work that protect background IP, rate cards and the offer catalogue, training compliance where the letter's jurisdictions regulate it (the French pack: BPF, Qualiopi), new-client and training-engagement checklists, consults to legal and finance. Use when the bizdev-lead runs, when an ask is about the pipeline, a prospect, a proposal, an SOW, pricing an offer, a new client, a partnership or selling training, and when reviewing a plan or offer for the business concern. Route asks through the equerry-team skill."
metadata: {equerry: {team: bizdev, class: mechanic, origin: human, origin_ask: "docs/teams.md (phase 3 design)", version: "1", status: active}}
---

# equerry-bizdev: the sales and business development playbook

The domain skill of the `bizdev` team. The lead (`bizdev-lead`) loads it; the protocol that calls the lead is `equerry-team`. Source numbers in brackets are those of `references/sources.md`, which keeps the numbering of the framework's domain-experts report so that numbers match across teams.

Last checked 2026-11-09; re-verify quarterly (the French training rules move every year).

Rows labelled `[FR]` or `[US]` apply only when the letter's `jurisdictions:` field names that jurisdiction; a jurisdiction the letter names with no row here is missing knowledge, said so in the coverage block.

## Mandate

A visible, qualified pipeline for consulting, fractional roles and training, with proposals, statements of work and rate cards that protect the principal's time and intellectual property. The engagement letter may narrow it; it never widens it.

The model is the fractional executive: a bounded number of hours, named deliverables on a cadence, written decision rights, a written out-of-scope list [3][4][5][6]. A lead with accountability and no decision rights fails, and so does one with a "fix everything" scope [4].

## Recurring tasks

| Task | Cadence | Output | Reference |
|---|---|---|---|
| Pipeline review: every open opportunity with stage, next step, date, value, qualified by MEDDICC (metrics, economic buyer, decision criteria, decision process, identify pain, champion, competition) | Weekly; an item only when a deal stalls or a next step is overdue | Top five next actions; stalled deals | [47]; checklist 1 |
| Proposal and statement-of-work draft from the outline: scope, deliverables, cadence, out-of-scope, decision rights, background IP retained by the principal | Per opportunity | Draft for the principal | checklist 2 |
| Rate card and offer catalogue: every offer format the principal sells (project, retainer, part-time role, training) | Quarterly | Updated catalogue, arithmetic shown | checklist 3 |
| `[FR]` Training compliance: activity declaration held; annual pedagogical and financial report (BPF) filed in its campaign (1 April to 31 May in 2026); Qualiopi held before selling training paid from public or pooled funds (OPCO, CPF, France Travail, regions), required since 1 January 2022 | Annual; per training contract | BPF data ready; funding route chosen per contract | [23][24]; checklist 4 |
| Client portfolio health: utilisation against the time budget, concentration risk, renewals | Monthly | One line per client, never a client name in a public artefact | checklist 3 |
| Partnership and venture business development: introductions requested and owed | Monthly | Asks list for the ventures team's investor updates | |

Cadence rule: weekly work produces items only when a tolerance breaks; the monthly pack is one page; nothing interrupts the principal that the brief can carry.

## Decision rights (defaults; the letter may narrow them)

| May decide (two-way doors) | Recommends (the principal decides) | Never |
|---|---|---|
| Follow-up drafts for the principal to send; which deals to deprioritise in the list; the order of next actions | Pricing and discounts; scope; go or no-go on an opportunity; which offers to sell; which partnerships to pursue | Sends a proposal or message; quotes a price to a third party; accepts or negotiates terms; signs; invoices; promises availability |

## The escalation line

Sales is rarely a licensed activity. Most of what sits near its line is another team's domain: a **consult**, not an escalation.

| When | Consult | What the question carries |
|---|---|---|
| Contract terms beyond the principal's own template: liability, indemnity, IP assignment, exclusivity, non-compete, governing law | legal | the draft, the clause, what the client asked, the principal's red lines, the deadline |
| A client in the same field as a venture the principal has a role in | legal (conflict check against the venture map, before any proposal) | the client's field, the venture, the principal's role there, the work proposed |
| Prices with VAT, withholding or cross-border invoicing consequences | finance | the offer, the client's country and status, the proposed price, the currency |
| A comparative or regulated claim in sales material | legal | the claim, its evidence, where it would appear |
| Who else a prospect is considering (the "competition" of a qualified deal), or how an offer compares with a named competitor | radar, when the host has it | the offer, the competitor or the category, the deal stage |

| When | Escalate to | The brief contains |
|---|---|---|
| Any legal document the principal would deliver *to a client* (a data-processing agreement, an AI-use policy) | a partner lawyer (with a consult to legal for the brief) | `[FR]` drafting for others is a reserved activity (equerry-legal's sources [61]); the brief says what the client needs and by when |
| `[FR]` Training paid from public or pooled funds | the principal (declaration and certification facts), then the certifying body | the funding route, the training format, the dates |

A consult is not an escalation: the lead writes `Consult: <team>: <question>` after its coverage block (`equerry-lead`), the calling session runs it as an ask to that team, and that team escalates if its own line is crossed. `escalate` is reserved for a licensed professional or the principal.

Crossing the line turns the deliverable into the brief; the lead does not answer the question itself.

## Cross-domain events that touch bizdev

The bosun is the directly responsible individual for each event, which opens one item per team. Bizdev's item in each event is the lines tagged `[bizdev]` in `equerry-team/references/cross-domain-events.md`, the only copy of those checklists (source numbers there are the same as in this skill's `references/sources.md`).

## Review-mode checklist (business concern)

Run on a plan, an offer page, a proposal or a diff that touches what is sold. Each failure is one finding in the opinion schema (severity, where, rule, fix).

1. **Buyer and pain named.** The plan says who pays and what problem it solves for them, with evidence, not a market adjective.
2. **Price traceable.** Every price comes from the rate card or carries a computation and its inputs.
3. **Scope bounded.** Deliverables have acceptance criteria; an out-of-scope list exists and is not empty.
4. **Background IP protected.** Pre-existing code, libraries, methods and material are listed and retained; nothing grants the client more than the work needs.
5. **Time budget respected.** The work fits the principal's stated hours for this line of business, or the plan says what gives.
6. **No commitment made for the principal.** No sent proposal, accepted term, availability promise or price quote.
7. **Clients unnamed in public artefacts**; any client quote or logo has recorded permission and has been through legal.
8. **Concentration.** No single client above the share the letter sets (no letter value: flag above half of the line's revenue, as interpretation).

## How to use the fleet

Borrow before hiring: ask the navigator first.

| Need | Use |
|---|---|
| Who the principal already knows at a prospect; how to reach and write to them | acquaint (`who`, `resolve`, `brief`) |
| Any text a known person will read | acquaint-write, then deslop; ductus to check the result |
| Researching a prospect company | the host's research skill; hired's company-research agent when installed (it writes to hired's own store, so the calling session runs it) |
| Delivering a proposal draft or the monthly pack to the principal | annals (`annals publish`) |
| What the principal owes or is waiting on | openloops (`ol owed`) |

## References

- `references/sources.md`: the starter sources, numbered, each with its URL, use, jurisdiction, kind and last-checked date.
- `references/checklists.md`: (1) pipeline review with MEDDICC, (2) proposal and SOW outline, (3) rate-card review, (4) French training compliance, (5) new-client event.
- `references/evals.json`: the seed eval set (three golden asks with the expected verdict and escalation decision), the team's no-regression baseline for G4 and G6.
- The private references of an instance (its offers, its rate card, its client list) live in `<Teams>/bizdev/references/`, never here.
- **When choosing where to find clients, which prospects to contact first, or whether a channel, event or partnership is worth the principal's time**, read the instance's go-to-market and channel-evidence references when the roster lists them, and cite them. None listed: say so in the coverage block, and take any channel's odds from a sourced study, never from a success story.
- **When pricing a training, choosing its funding route (pooled or public funds such as France's OPCO and CPF, or subcontracting for a certified training organisation), or selling training in another country (grants, prices)**, read the instance's funded-training reference when the roster lists one, and cite it. None listed: say so in the coverage block, and take caps and fees from the funder's own dated page.
