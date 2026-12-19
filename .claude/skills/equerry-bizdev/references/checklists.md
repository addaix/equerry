# Bizdev checklists

Each checklist is something the `checker` sub-agent can verify a deliverable against: every item is a yes or no with the evidence that makes it yes. Numbers in brackets point to `sources.md`. Values marked "default" are the framework's; an engagement letter may set its own. Last checked 2026-11-09.

## 1. Pipeline review with MEDDICC (weekly)

Per open opportunity, one row:

- [ ] **Stage** named from the instance's stage list (default: lead, qualified, proposal, negotiation, won, lost).
- [ ] **Next step** written as an action with an owner and a date; a row with no dated next step is stalled.
- [ ] **Value** stated, with "estimate" when it is one, computed with `python -c` when it is more than one number.
- [ ] **Metrics**: the measurable outcome the buyer wants, in their words, or "unknown" [47].
- [ ] **Economic buyer**: the person who can approve the spend, by role, or "unknown".
- [ ] **Decision criteria**: what they will judge the proposal on.
- [ ] **Decision process**: the steps and dates to a signature, including the paper process (procurement, legal review), which MEDDPICC adds.
- [ ] **Identify pain**: the problem that makes acting now worth it, with the evidence it was said, not assumed.
- [ ] **Champion**: someone inside who sells for the principal when the principal is not in the room, or "none".
- [ ] **Competition**: the alternatives, including doing nothing and doing it in-house.
- [ ] Every "unknown" becomes a question for the next conversation, at most two per deal.

Output: the top five next actions across the pipeline, ranked by value times likelihood (likelihood labelled as interpretation); the stalled deals (default: no dated next step, or the date passed more than 14 days ago); deals the principal should drop, with the reason. An item reaches the principal only when a deal stalls or a decision is theirs.

## 2. Proposal and statement-of-work outline (per opportunity)

A draft for the principal's own use, built from the principal's own template. Contract terms beyond the template go to legal.

- [ ] **Parties** by role; the client's legal entity name only in the private copy.
- [ ] **Context and problem**, in the client's words, with the pain from the pipeline row.
- [ ] **Objectives and success measures**: what will be true at the end, and how both sides will know.
- [ ] **Scope**: each deliverable with its acceptance criterion and owner.
- [ ] **Out of scope**: a written list, never empty (default entries: hands-on production beyond the named deliverables, sustained coding, daily management, anything not listed in scope) [4][6].
- [ ] **Cadence and time budget**: hours per week or month, meeting rhythm, response times, the end date or renewal rule.
- [ ] **Decision rights**: what the principal decides, what the client decides, who on the client side approves.
- [ ] **Assumptions and dependencies**: access, data, people, tools the client provides, and what happens if they do not.
- [ ] **Background IP schedule**: the principal's pre-existing code, libraries, open-source packages, methods, templates and training material, listed; retained by the principal; licensed to the client only as far as the deliverables need.
- [ ] **Foreground IP**: what the client owns or receives at the end, as a recommendation marked for legal review.
- [ ] **Confidentiality** and how client material is stored and returned.
- [ ] **Fees and payment terms** from the rate card, arithmetic shown, currency and VAT treatment marked "to verify with finance".
- [ ] **Change control**: how scope changes are requested, priced and approved.
- [ ] **Term and termination**, marked for legal review.
- [ ] The draft says "draft for the principal" at the top and has been through acquaint-write (when the reader is known) and deslop.

## 3. Rate-card review (quarterly)

- [ ] Every offer listed with its format, unit (hour, day, month, workshop, seat), price, minimum engagement, inclusions and exclusions.
- [ ] Effective rate per offer computed with `python -c`, code shown: price divided by all the hours it really takes (preparation, travel, follow-up), each input labelled measured or estimate.
- [ ] Utilisation over the last quarter against the time budget, per offer, from the instance's records.
- [ ] Concentration: share of revenue per client, the largest flagged when above the letter's threshold.
- [ ] Discount policy written (who may grant what), and every discount granted last quarter checked against it.
- [ ] Comparison with market rates for the same format, each with its source and date, labelled as secondary.
- [ ] Currency, VAT and cross-border points sent to finance as questions, not answered here.
- [ ] Output: the updated catalogue as a recommendation; the principal decides every price.

## 4. French training compliance `[FR]` (annual; per training contract)

- [ ] The activity declaration number (numéro de déclaration d'activité) exists, or the principal has decided training is sold without one and therefore without public funding.
- [ ] BPF: the annual pedagogical and financial report is filed in its campaign; in 2026 the campaign ran from 1 April to 31 May [23]. The next year's dates confirmed each spring from Centre Inffo or the administration (to verify each year).
- [ ] BPF data captured as each training is delivered, not reconstructed in May: trainees, hours, revenue by funding source (the exact fields to verify against the year's form).
- [ ] Qualiopi: held before any training is invoiced, as the training organisation, with public or pooled funding (OPCO, CPF, France Travail, regions); required since 1 January 2022 [24]. A subcontractor of a certified organisation does not need it for OPCO-funded work; for CPF it does, unless it is on the micro-social regime under the micro ceiling (Code du travail R6333-6-3, which also waives the certifier's habilitation). Without either, the funding route is the client's own budget.
- [ ] Per contract: the funding route chosen and written; the training agreement sent to legal for review.
- [ ] The AI Act's AI-literacy duty on client organisations noted as a selling point and an obligation, with legal's source (equerry-legal's sources [37]).

## 5. New-client event (one item per team; the bosun is the DRI)

- [ ] Conflict check requested from legal against the venture map before the proposal goes out.
- [ ] Proposal and SOW pass checklist 2, background IP listed, out-of-scope written.
- [ ] Rate taken from the card; any deviation is a recommendation with its reason.
- [ ] Finance item opened: tax forms, invoicing, VAT, payment terms.
- [ ] People item opened when a subcontractor will work on it: classification, IP assignment, papers.
- [ ] The client recorded in the instance's private client list; never named in a public artefact.
- [ ] Time budget updated: the hours this client takes, and what they come out of.

## 6. Negotiation preparation (per engagement the principal negotiates)

The team prepares; the principal negotiates (decision rights: the team never negotiates, concedes or quotes). A deliverable passes when each item is present in the preparation note.

- [ ] **Walk-away, target, alternatives as numbers.** The principal's reservation price, aspiration and best alternative to an agreement are written as numbers; the client's alternatives (in-house with its own staff and tools, a tool vendor, another firm, doing nothing) are listed with an estimated cost each, labelled as estimates [80][81].
- [ ] **Value before price.** The note lists at least three value questions for the client (cost of the status quo, cost of delay, alternatives already tried) to ask before any figure [81].
- [ ] **First offer as options.** The opening is three packages of equal value to the principal, each varying two or three issues (phasing, payment terms, scope, upside, training, reference rights), with the rationale stated for each [80][82].
- [ ] **More than price on the table.** At least four issues besides price are named [82].
- [ ] **Upside as a contingent term.** Any upside has a trigger both sides can measure and that the principal can influence; none rests on an unmeasurable promise [83].
- [ ] **Concession plan.** Each planned concession is labelled, costed and tied to a named return; steps decrease; a discount request is answered with a trade, not a lower rate [82].
- [ ] **The client relationship.** The note names how the client came (referred by someone, inbound, public tender) and who decides (a founder, a family, a board, a procurement office), and adjusts: a referrer has no role in the price and no referrer discount is planned [84]; the price is discussed with the decision maker, by voice or in person before any email bargaining [85]; where owners weigh control (a founder-led or family-owned firm), upside that dilutes their ownership is not in the first offer unless they raised it [86].
- [ ] **Consults named.** Contract terms → legal; price, tax and VAT → finance; a joint company or equity → ventures and legal.
- [ ] **Country layer.** General information from the cited sources, not advice: a lawyer in that country confirms before any contract. The client's country is named and the note says what the contract must carry there; untagged items hold in any country. `[FR]` the written offer states payment terms (30 days by default), late penalties and the €40 recovery indemnity; commenting on a client's contract with a third party is reserved legal consultation [92]. `[US]` no statutory B2B payment term: interest, collection costs and attorney fees exist only if written; code ownership needs a signed assignment, since commissioned software is rarely a work made for hire; comments on a client's contract risk unauthorised practice of law and are not privileged [93][94]. `[UK]` statutory late-payment interest and fixed compensation apply unless replaced by a substantial remedy; a contractor keeps copyright without a signed written assignment; legal advice is not reserved but a non-lawyer is held to a competent lawyer's standard and is not privileged; an agreement to negotiate binds nobody, so an option on future work needs a price mechanism [95][96][97].

## 7. Estimating unseen work (before any figure for work nobody has measured)

Run when a client asks for the duration or the cost of work whose size has not been measured (a migration, a data consolidation, a rebuild).

- [ ] **No single figure for the whole programme**, not even "for planning only": it becomes the anchor and the price [80][87].
- [ ] **A firm first step**: a fixed-price, time-boxed diagnostic whose outputs the client keeps (inventory, rule map, a test or verification plan, one measured slice, a risk register, a range for the rest and a fixed price for the next step) [87].
- [ ] **A range for the rest**, with the assumptions that move it named, and percentiles (P50, P80) only after a measured pilot; any cap set from the upper percentile [87][88].
- [ ] **Fat tails said plainly**: no flat contingency percentage presented as covering the risk; phasing with exit points instead [88].
- [ ] **Exit points**: each phase ends with a deliverable that stands on its own and a written go or no-go [88].
- [ ] **Agent work sized in spend and review hours**, calibrated on the client's own material; no speed-up figure presented as measured unless it was measured there; never in person-days of developer time [89][90].
- [ ] **Two clocks separated**: the client's calendar (its reviewers, testers, releases) apart from the billed effort and machine spend; the client hours each phase needs are listed.
- [ ] **Structure by uncertainty**: fixed price only for well-specified units (diagnostic, frozen pilot, waves priced from measured data); capped time-and-materials or target cost where scope is open [91].
- [ ] `[FR]` **Forfait or régie marked**: which deliverables carry an obligation of result and which of means, marked for legal review; the contract itself is a lawyer's.
- [ ] `[US]` `[UK]` **No forfait or régie doctrine**: acceptance criteria, warranties and any price-adjustment clause carry the risk, since higher cost does not excuse performance (a summary for a lawyer in that country to confirm); `[UK]` the engagement's shape (control, substitution, deliverables) also sets its IR35 status, decided by a medium or large client [97].
