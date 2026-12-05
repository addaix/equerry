# An entry-level vocabulary for an agent organisation: synthesis

*2026-12-04 · synthesis of three theme reports · requested for: a principal who talks to their agent organisation by voice, through one front agent, and must be able to say "connect me to my marketing department" and be understood, on day one of an install.*

## Summary and recommendation

1. **Seven everyday words are the whole entry vocabulary:** secretary, team, department, lead, room, meeting, message. Eight more (organisation, playbook, library, specialist, task force, desk, brief, handoff) are disclosed when they come up. The data is [templates/vocabulary.yaml](../../templates/vocabulary.yaml); this page says why. The budget of seven is an estimate: no study gives a learnable glossary size, only working-memory research (about four chunks) and a folk "seven" that its author called rough [1].
2. **One concept, many labels, three registers.** Each concept has one stable id and a preferred label per register (everyday, technical, business), plus alternative labels (what people say) and hidden labels (mishearings, old names). That is the SKOS / ISO 25964 thesaurus shape [1]. The same vocabulary serves a non-technical principal, a developer and a consultant without forcing one word on all three. DDD's advice is to keep one language per context and to make the translation between contexts explicit: the vocabulary file is that translation layer [1].
3. **Team vs department.** A **team** is a standing unit with exactly one lead, one mandate (its engagement letter) and one escalation line: the unit of accountability. A **department** is a named group of teams with no agent and no mandate of its own, a view over its teams. Every team has **one home department** and may **serve** others, which is the matrix's dotted line without its two bosses. Departments are optional. A flat list of teams is fine until the principal needs to say "all of go-to-market" in one phrase [2]. This is the principal's own lean, made precise: a department is usually several teams, and cross-functional work is either a team that serves several departments or a **task force** with an end condition [2]. **Revised (2026-12-05):** the one-home rule is dropped. Membership is stored once, on the team, and a team may be in several departments (polyhierarchy, as SKOS allows several broader concepts [1]); the folder view is one projection of it, filing each team under its first department and saying "also in" the others. The matrix's known cost is two bosses, and a department has no boss, so the rule protected nothing; accountability stays with the team. An **agent** is one word for the definition and for the agent at work: the same agent can be involved in many teams and rooms at once ("clone" was tried for the working copy and retired the same day as confusing). The default view stays the familiar tree; multi-membership stays possible. These words are a view for people: at work, an agent a question is dispatched to gathers what it needs and calls in or releases agents and research as the work moves on.

**How much structure for the agents themselves (2026-12-05; preprints, known from search summaries, not read in full).** The evidence is mixed and nothing tested holacracy's own rules. Flat LLM teams beat hierarchical ones on several reasoning benchmarks, with the gap depending on the task [4]. A company-style hierarchy with governance and compliance layers beat other structures where tasks need stable skill assignment and layered verification [5]. In a 25,000-task study, a protocol with minimal fixed structure and wide role autonomy beat both a central coordinator and full autonomy [6]. In a paired report-writing experiment, a hierarchy made no difference on the checkable part, did harm on open-ended parts and used about half again as many tokens [7]. Reading: no absolute hierarchy; use the structure that serves the task, with a lead that assembles and releases resources rather than a fixed tree.
4. **The front agent is one role with three labels:** everyday *secretary*, business *chief of staff*, technical *front agent*. An instance may put its own name first. The two reports disagree on the generic default. One prefers "chief of staff" because "secretary" reads as clerical in current US usage [2]. The other prefers "secretary" because a job title is what the commercial products converged on, and "chief of staff" overstates what a dispatcher does [3]. **Recommendation: "secretary" as the everyday label.** It is the plainer word and the one the principal already uses. "Chief of staff" stays for business readers.
5. **A room is a working session.** "Room" is the everyday label for a long-running session you can enter, leave and come back to, where a team's lead and tools load. A team's or department's standing room is named `<unit>-office`. A **meeting** is an ask put to teams in a room (a council when several teams meet), not a place. One report prefers plain "session" [3]. "Room" wins in the everyday register because the principal already says it; "session" is the technical label and stays alongside.
6. **Words to avoid:** *channel* (Claude Code, Copilot Studio and chat apps each use it differently), *agent team* and *teammate* (Claude Code's experimental agent teams, a different mechanism that a lead spawned by name would become if that flag were on), *employee* (vendor register; collides with a people team), *workflow* (already means predefined code paths) [3].
7. **Resolve by canonical id, echo, ask back only on a tie.** Store synonyms against the id and act on the id, as Alexa, Dialogflow and Rasa do. Act on an exact hit and say what it resolved to. A single clear fuzzy match is treated the same way. Ask one A-or-B question only when two candidates are close, and give a short list when nothing matches. (The method report cited guidance that frequent clarifying questions frustrate users; the reference check could not find it at the source, so the rule rests on the voice platforms' design alone [1].) In the front agent the language model does most of this; code is needed only to join the facts (which team, which lead, which room) in one call.
8. **Grow it from misses, not from taste.** Two people choose the same word for the same thing less than 20 percent of the time, which argues for many aliases on few concepts [1]. Add a concept only when a logged request failed to resolve. Retire a word by demoting it to a hidden label with a note, so old requests still resolve [1].

## What already existed (in-house)

- [communicating-with-the-principal.md](communicating-with-the-principal.md): a per-reader lexicon and overlay model (which terms a reader knows). This synthesis supplies the vocabulary that lexicon would track.
- [domain-experts-for-a-solo-technical-founder.md](domain-experts-for-a-solo-technical-founder.md): teams modelled on fractional executives; the eight domains.
- [agent-organisation-architecture.md](agent-organisation-architecture.md), [prior-art-ai-secretaries.md](prior-art-ai-secretaries.md), [self-growing-agent-organisations.md](self-growing-agent-organisations.md): A2A, MCP, "AI company" systems, the secretary market.
- [../teams.md](../teams.md): the team model and its Terminology table (team, lead, letter, council...). The vocabulary file is now the source for the principal-facing words; the Terminology table keeps the framework's internal words.

## The three theme reports

| Report | Question | Main finding |
|---|---|---|
| [org-vocabulary-method.md](org-vocabulary-method.md) | How to design and keep a small controlled vocabulary | A SKOS-shaped thesaurus with registers; DDD bounded contexts; voice-assistant synonym resolution; grow from misses |
| [org-vocabulary-org-design.md](org-vocabulary-org-design.md) | Team vs department, the front-office roles, meeting words | Department is a grouping of teams; team is a bounded unit with one goal; one home department plus "serves"; chief of staff vs secretary |
| [org-vocabulary-agent-systems.md](org-vocabulary-agent-systems.md) | What multi-agent frameworks and "AI workforce" products call things | No shared word for the unit; "agent" is overloaded; role, team and message converge; avoid channel |

## Who reads the vocabulary: user profiles and their registers

| Profile | Register | What they need first |
|---|---|---|
| The principal who built it (technical founder) | everyday, slipping into technical | the seven words, and the technical label shown once so they can read the logs |
| A non-technical principal (a small-business owner given an install) | everyday only | teams named in their own words at intake; "room" and "meeting" explained by doing, not by a glossary |
| A consultant or agency that deploys installs for clients | business | function, division, chief of staff, working session; the mapping to the technical words for support |
| A developer or contributor building on the framework | technical | sub-agent, skill, session, connector; the scope notes that say what each everyday word is not |
| A collaborator or a client's staff member who works with one team | everyday and business | only their team's words; never the principal's other teams |
| A board member or investor reading a venture page | business | company, function, head of; no agent words at all |

## Conflicts between the reports, and how they were settled

| Point | Reports | Settled as |
|---|---|---|
| Is "department" worth a layer at all? | yes, optional [2]; no layer by default [3] | optional: the instance declares departments when one phrase must name several teams |
| Front agent's everyday label | chief of staff [2]; secretary [3] | secretary everyday, chief of staff business, own name per instance |
| Room, office or session | room for a persistent workspace, avoid office [2]; session [3] | room everyday, session technical, office only as the naming rule `<unit>-office` |
| Knowledge base | library, house rules, notes [3] | library everyday, knowledge base business, references technical |

## Open questions

- Card sort and tree test with real non-technical principals before the entry tier is frozen (none run; synthetic first) [1].
- Whether "secretary" or "chief of staff" lands better with a non-US principal (no survey found) [2].
- The bound on a team's size for agents (the lead's context and number of skills), which has no source yet [2].

## REFERENCES

1. [A small controlled vocabulary for talking to an agent organisation: method (theme report, 2026-12-04)](org-vocabulary-method.md)
2. [Organisation-design vocabulary: team, department, and the words around them (theme report, 2026-12-04)](org-vocabulary-org-design.md)
3. [What multi-agent systems and "AI workforce" products call their organisational units (theme report, 2026-12-04)](org-vocabulary-agent-systems.md)
4. [Muralidharan, Kwak, An. Can Lessons From Human Teams Be Applied to Multi-Agent Systems? The Role of Structure, Diversity, and Interaction Dynamics. arXiv 2510.07488](https://arxiv.org/abs/2510.07488)
5. [OrgAgent: hierarchical organisation for LLM multi-agent systems. arXiv 2604.01020](https://arxiv.org/abs/2604.01020)
6. [Drop the Hierarchy and Roles: How Self-Organizing LLM Agents Outperform Designed Structures. arXiv 2603.28990](https://arxiv.org/abs/2603.28990)
7. [Loop-Back Authority in LLM Agent Teams: A Paired Experiment on Flat and Hierarchical Coordination. arXiv 2609.14767](https://arxiv.org/abs/2609.14767)
