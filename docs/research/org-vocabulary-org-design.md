# Organisation-design vocabulary: team, department, and the words around them

Research theme 2 for equerry. Companion to [domain-experts-for-a-solo-technical-founder.md](domain-experts-for-a-solo-technical-founder.md) (which domains, fractional executives) and [prior-art-ai-secretaries.md](prior-art-ai-secretaries.md) (existing assistants, standard AI terms); neither is repeated here. Date of research: 2026-12-04.

## Summary and recommendation

**Main finding.** The management literature gives no single authoritative line between "team" and "department", but the sources agree on the axis that matters: a **department is a grouping of activities by a common basis** (usually function) inside a larger organisation [1][2][3], while a **team is a bounded group of people working to a shared goal as a unit** [5] (the definition is on the Team Topologies TIM page [5], not on the key-concepts page [4]). A team can be inside a department or can cross departments [6][7]. Dictionary senses, textbook senses and Team Topologies all fit "department contains teams, some teams cross departments", which is the principal's lean. The hard part is the cross-cutting case, and the literature's own answer is the matrix (two reporting lines) with its known cost: ambiguity of who is accountable [8][9].

**Recommendation (my synthesis; sources support the parts, the combination is a proposal).**

1. **Team** = a standing unit with exactly one lead agent, a mandate (the engagement letter), its own skills and references, and one escalation line. It is the unit of accountability: one team, one lead, one accountable party per deliverable, as in the one-Accountable rule that "some theories of project management" hold for RACI [9] and Apple's directly responsible individual practice (the Stanford clip cited in [10] does not explain it; the Bitesize page does, and describes one person accountable for a project's outcome) [10].
2. **Department** = a named grouping of teams that share a function or purpose and, where useful, a policy (a shared escalation line, a shared budget, a shared reviewer). A department has no mandate of its own and no agent of its own; it is a view over teams. Because nobody in a department is accountable except the team leads, there is nothing to staff and nothing to drift.
3. **Containment rule** (superseded 2026-12-05: a team may be in several departments, and the tree is one view of that membership; see the synthesis, point 3). Every team has exactly one **home department** (a tree, so the chart can always be drawn and accountability is unambiguous). A team may also **serve** other departments (a dotted line, the matrix move [8]). If a team has no natural home, home it in a department named for its purpose, not invent a "cross-functional" department. A department is optional: with eight single-lead teams a flat list is legitimate, and departments appear only when someone needs to say "all of go-to-market" in one phrase.
4. **Cross-functional teams** are teams whose work needs several functions [6]. In equerry they should be either (a) a standing team with its own lead and its home in a purpose department, or (b) a **task force**: temporary, chartered with an end condition, reports to whoever created it and "usually does not make final decisions" [11]. "Tiger team" is the same shape with an emphasis on specialists attacking one problem [12]. Do not use "squad", "pod", "cell" or "tribe": their meanings are not stable across sources (see section 2).
5. **Council / committee** = a convened body that deliberates and reports to a parent; standing or ad hoc [13]. This matches equerry's existing council (leads plus the contradictor). The **board** is the human governance tier above the chart, i.e. the principal.
6. **Front agent.** Name the role **chief of staff** in business register: it works on the organisation, not only on the executive's diary, and acts as a buffer between the chief executive and the direct reports [14][15]. Keep **secretary** as a plain-language alias in the UI if the principal likes it, but note it reads as clerical in current US usage [16][17] and senior only in fixed titles (company secretary, Secretary of State) [17][18]. A nickname an instance gives its front agent has no business-register source, so treat it as an instance label and keep the public role name standard.
7. **Sessions.** "Meeting" for a convened, time-boxed session with a purpose and an output (a council, a one-off consult). "Room" for a persistent workspace attached to a team or task force that you can enter and leave; a "war room" is by definition a temporary room for one goal or crisis [19]. Avoid "office" for sessions: it reads as someone's workplace or the executive office [15]. These session choices are my reasoning about everyday expectation; I found no survey of what non-technical users expect (section 4).

**How small teams fit.** A one-lead team is a normal team. Team Topologies sizes a team at 5 to 9 people [5] but that is a human cognitive-load bound; for agents the equivalent bound is the lead's context and the number of skills, which I could not source and treat as an open design question.

## 1. The vocabulary, everyday versus management

| Term | Everyday sense | Management sense | Source |
|---|---|---|---|
| Department | "a specialized division of a large organization" (also a French territorial unit, and a "sphere of knowledge") | The grouping itself produced by departmentalization, by function, product, geography, customer or process | [2][3] |
| Division | Not fetched from a dictionary (see limits) | "A collection of functions which produce a product"; self-contained units by product, region or customer, each may run its own departments | [1] |
| Function | Not fetched | The activity grouped in a functional structure: production, marketing, HR, accounting | [1] |
| Business unit (SBU) | n/a | A profit centre for one product and market; may be a unit in a larger corporation; "division" is loosely used for SBUs or groups of them | [20] |
| Team | Not fetched from a dictionary (403) | "A group of people with different functional expertise working toward a common goal" (cross-functional); the smallest delivery unit, a stable group of 5 to 9 working as a unit | [6][5] |
| Circle (holacracy) | n/a | "A container for organizing Roles and Policies around a common Purpose"; circles nest inside roles inside circles | [21] |
| Squad, tribe, chapter, guild (Spotify) | n/a | Squad: autonomous cross-functional team; tribe: "departments made up of several squads"; chapter: same-specialism engineers across squads; guild named but unexplained in the source I read | [22] |
| Pod, cell, office | I did not source these | Not defined in any source I opened; "squad" and "pod" are used loosely by practitioners, which is a reason not to adopt them | not verified |

**Which contains which.** In the structure literature: organisation, then divisions (or SBUs), then departments (the unit of grouping), then workgroups and individuals [1][2]. A department "provides coordination" created by specialisation [3]. Teams "that cross over traditional departmental lines" complement departments [3]; the matrix gives staff "more than one supervisor" [8].

**Functional, divisional, matrix.** Functional: grouped by activity. Divisional: self-contained units each with their own functions. Matrix: groups by function and product at once, with dual reporting, a solid and a dotted line [1][8]. Mintzberg's five parts (strategic apex, middle line, operating core, technostructure, support staff) and five configurations (simple structure, machine bureaucracy, professional bureaucracy, divisionalized form, adhocracy) come from the 1980 synthesis [23]. The simple structure (strategic apex, direct supervision, one strong leader) is the closest published match to one person running a company; adhocracy (specialists sit in functional units but work in small project teams, with liaison devices) is the closest match to equerry's teams plus task forces [23][24].

Galbraith's Star Model (strategy, structure, processes, rewards, people must align) was reachable only through a secondary quote on matrix management, which attributes to him that structures do not fail but management fails at implementing them [8]. I did not open Galbraith's own text, so the five-point list is from memory and unverified here.

## 2. Cross-functional teams and the named models

**Cross-functional team.** Different functional expertise, one goal; benefits are creativity and less time gathering information; the problems are leadership across disciplines and "coopetition" between functions [6]. That is the case the principal worries about.

**Team Topologies.** Four team types: stream-aligned ("aligned to a flow of work"), enabling, complicated-subsystem, platform. Three interaction modes: collaboration, X-as-a-service, facilitation [4][25]. The site does not define "team" on that page; the 5 to 9, stable definition is on its interaction-modelling page as reported by a search summary [5]. Fowler notes that the model is a simplification and ties it to Conway's law [25]. Mapping to equerry (my reading): the principal's product and engineering are stream-aligned; legal and finance are closer to enabling or complicated-subsystem (specialist expertise others lean on); and the interaction modes are a ready vocabulary for how one team uses another (consult = facilitation, a standing dependency = X-as-a-service, a joint task force = collaboration, which TT says should be temporary [25]).

**Spotify.** The 2012 whitepaper and 2014 video described squads, tribes, chapters and guilds [22]. The published critique quotes a co-author and former staff saying it was never run as described: "Even at the time we wrote it, we weren't doing it. It was part ambition, part approximation" (agile coach, 2011-2017) and "only ever aspirational" (Jeremiah Lee) [22]. Consequence for naming: do not borrow Spotify's words as if they were an operating standard. The one useful content is structural: the chapter is a functional dotted line across cross-functional squads, i.e. a matrix.

**Holacracy.** Roles, not jobs; circles nest; one person may fill several roles [21][26]. Relevant to agents because an agent can hold many roles, which suggests modelling roles separately from agents. Criticisms: Zappos attrition after the 2015 switch (14% or 18%, sources disagree), coordination on larger initiatives "time-consuming and divisive" at Medium, added bureaucracy [26]. Treat it as a source of the role/circle idea, not as a model to adopt.

**Temporary and deliberative bodies.**
- Task force: "a temporary group created to deal with a specific issue", reports to its creator, usually does not decide, disbanded when done; "working groups are sometimes called task forces" [11].
- Tiger team: "a team of specialists assembled to work on a specific goal"; term from a 1964 paper [12].
- Committee: a body subordinate to a parent, reports back; standing (permanent, continuing policy area) or ad hoc/special/working (ceases at final report) [13]. The source does not define council or board.
- Adhocracy: temporary structures formed to solve a problem and dissolved [24].

## 3. The front office

| Role | What it is | Source |
|---|---|---|
| Secretary | From Latin secernere, set apart, confidential; a trusted handler of business for a powerful person; today clerical, and the title "is not used as often today as in decades past" | [17][16] |
| Administrative / executive assistant | "Works directly with a senior executive"; minutes, schedules, access control; "an influential and trusted aide"; the US Bureau of Labor Statistics groups it with secretaries as "routine clerical and organizational tasks", with executive secretaries providing "high-level support for an office and for top executives" | [16][27] |
| Personal assistant | May cover private as well as professional matters | [16] |
| Chief of staff | "Provides a buffer between a chief executive and that executive's direct-reporting team" (Wikipedia, civilian sense); "looks to make connections, assess root causes, spotlight quality data and insights, frame decisions" (BCG) | [14][15] |
| Office of the CEO | A formal executive office; only 15% of surveyed companies had one | [15] |
| Company secretary | A senior governance role; "Despite the name, the role is not clerical or secretarial" | [18] |

**Chief of staff versus EA.** The only convergent statement I could source is from secondary and consultancy material: the chief of staff works on the organisation and what comes next, the EA on the executive's time and what is now, and the roles blur [15][28]. The BCG survey (large companies, details of sample not verified) found nearly all had one or two full-time EAs for the CEO and about two-thirds also a chief of staff, typically a vice president or higher [15]. I did not retrieve Ciampa's Harvard Business Review article on the chief of staff; a search returned only a secondary summary of it [28]. So the CoS/EA distinction rests on consultancy sources, not a textbook.

**Is "secretary" dated?** Evidence points both ways by context. Clerical sense: the title is being replaced by "administrative assistant" or "administrative professional" and Secretary's Day became Administrative Professionals Week partly to move away from "secretary" meaning a woman or an unskilled worker [16][17]. Senior sense: Secretary of State, company secretary, Secretary-General; the role "is not clerical" [17][18]. I found no survey measuring how people read the word; the claim that it reads as dated is supported by the renaming history, not by a reader survey. For equerry, where the front agent dispatches and briefs rather than types, "chief of staff" is the accurate standard term and "secretary" the ambiguous one.

## 4. Meeting vocabulary

- **War room**: military command centre (Churchill's Cabinet War Rooms); business sense is a team focused on the strategy and tactics for one goal or crisis, convened temporarily; a large corporation may have several [19].
- **Stand-up**: short team meeting, attendees standing, usually 5 to 15 minutes; "a communication opportunity among team members and not a status update to management" [29]. The source does not mention "huddle", so I cannot confirm that it is a synonym.
- **Council, board meeting, committee**: see [13]; the board is the governance body above management, council not sourced.
- **Office hours** and **offsite**: not sourced. The page fetched for "office hours" covered only business hours (9 to 5) [30]. The academic sense (a lecturer's scheduled availability) is my understanding, unverified here.
- **Room**: no definition sourced beyond "war room".

What a non-technical user expects from "go to the marketing room" versus "call a meeting with marketing": no source found; no search was run for user studies of these phrases. My reading: "go to the room" implies a place that already exists, persists, and holds context, where you walk in and find the people and their work; "call a meeting" implies convening people for a purpose and time, with an end. That maps to persistent session versus one-off session. "Huddle" and "stand-up" imply short and internal to a team, so they suit a team's own daily check rather than the principal's call.

## 5. Terminology and things not asked

- **RACI and DRI.** RACI: Responsible, Accountable, Consulted, Informed; "some" project-management theories hold that each task has exactly one accountable party; variants DACI, RASCI [9]. DRI: a single person personally responsible for a project or task, popularised at Apple; the origin is not confirmed in the sources I found, and the Fortune 2011 piece was only seen through a summary [10]. Use: the engagement letter should name one accountable lead per deliverable; the "consulted" column is where a cross-functional team's other teams appear.
- **Org chart as data.** schema.org already has the relations: `department` (a department is also an Organization with its own properties), `subOrganization` and `parentOrganization`, `member` and `memberOf` (an Organization or Person may belong to organizations, with no stated limit to one) [31]. HR-XML, the predecessor of HR Open Standards, defines an OrganizationChart with OrganizationUnit as XML Schema; I found no JSON Schema version from HR Open Standards itself [32]. Design implication: model team and department as one `Organization` kind with `parent` (the single home) and `serves` (many), rather than two unrelated types; this is my proposal using schema.org's shape, and it keeps the tree plus the matrix in one structure.
- **Conway's law** is the reason the structure matters for software the agents produce: the organisation shapes the architecture [25].
- **Cognitive load** is Team Topologies' sizing principle (summary source only) [5]; for agents the analogue is lead context and skill count (unsourced, open question).
- **Roles versus agents** (holacracy): keep the role (mandate, accountabilities) separate from the agent filling it, so one agent can hold several roles and a role can be refilled [21][26].
- **Governance tier.** Prior art already uses "board" for the human tier [prior-art-ai-secretaries.md]; keep it, and say that the board does not appear in the chart as a team.

## Limits of this report

- Merriam-Webster, Cambridge, Oxford Learner's and Britannica dictionary pages returned HTTP 403 ("The server returned HTTP 403 Forbidden"); everyday definitions come from Vocabulary.com [2] and a search summary of the others. Dictionary definitions of team, squad, pod, cell, huddle, office were not obtained.
- Galbraith's Star Model: a fetch of the Wikipedia page returned 404; only a secondary quote [8].
- Ciampa's HBR chief-of-staff article was not retrieved [28].
- Not searched, with budget remaining: surveys of how "secretary" or "chief of staff" is read; user research on "room" versus "meeting"; Spotify's own 2012 whitepaper (cited only via the critique); academic sources for "office hours"/"offsite"; Mintzberg's primary text (only the 1980 abstract via search); Gas Town and Paperclip vocabulary was in the prior-art report and not revisited. About 8 of about 25 searches were used; about 35 page fetches.
- Wikipedia is used for structure definitions because the textbook sources were not reachable; treat those as secondary.
- All examples are generic; nothing here derives from private records.

## REFERENCES

1. [Organizational structure, Wikipedia](https://en.wikipedia.org/wiki/Organizational_structure)
2. [department, Vocabulary.com](https://www.vocabulary.com/dictionary/department)
3. [Departmentalization, Wikipedia](https://en.wikipedia.org/wiki/Departmentalization)
4. [Key concepts, Team Topologies](https://teamtopologies.com/key-concepts)
5. [Team Interaction Modeling with Team Topologies](https://teamtopologies.com/tim) (read through a search summary; "5 to 9" definition)
6. [Cross-functional team, Wikipedia](https://en.wikipedia.org/wiki/Cross-functional_team)
7. [Departmentalization, Wikipedia](https://en.wikipedia.org/wiki/Departmentalization) (teams crossing departmental lines; same page as [3])
8. [Matrix management, Wikipedia](https://en.wikipedia.org/wiki/Matrix_management)
9. [Responsibility assignment matrix (RACI), Wikipedia](https://en.wikipedia.org/wiki/Responsibility_assignment_matrix)
10. [Directly responsible individuals, Stanford ecorner clip, via search](https://stvp.stanford.edu/clips/directly-responsible-individuals) and [the DRI explained, Bitesize Learning](https://www.bitesizelearning.co.uk/resources/directly-responsible-individual-dri-apple) (search summaries only)
11. [Task force, Wikipedia](https://en.wikipedia.org/wiki/Task_force)
12. [Tiger team, Wikipedia](https://en.wikipedia.org/wiki/Tiger_team)
13. [Committee, Wikipedia](https://en.wikipedia.org/wiki/Committee)
14. [Chief of staff, Wikipedia](https://en.wikipedia.org/wiki/Chief_of_staff)
15. [The heart of CEO effectiveness, BCG, 2020](https://www.bcg.com/publications/2020/heart-ceo-effectiveness)
16. [Executive assistant, Wikipedia](https://en.wikipedia.org/wiki/Executive_assistant)
17. [Secretary, Wikipedia](https://en.wikipedia.org/wiki/Secretary)
18. [Company secretary, Wikipedia](https://en.wikipedia.org/wiki/Company_secretary)
19. [War room, Wikipedia](https://en.wikipedia.org/wiki/War_room)
20. [Business unit, Wikipedia](https://en.wikipedia.org/wiki/Business_unit)
21. [Holacracy Constitution, HolacracyOne](https://www.holacracy.org/constitution/)
22. [Spotify's Failed #SquadGoals, Jeremiah Lee](https://jeremiahlee.com/posts/failed-squad-goals/)
23. [Mintzberg, Structure in 5's: a synthesis of the research on organization design, Management Science 26(3), 1980 (abstract)](https://ideas.repec.org/a/inm/ormnsc/v26y1980i3p322-341.html), via search summary
24. [Adhocracy, Wikipedia](https://en.wikipedia.org/wiki/Adhocracy)
25. [Team Topologies, Martin Fowler](https://martinfowler.com/bliki/TeamTopologies.html)
26. [Holacracy, Wikipedia](https://en.wikipedia.org/wiki/Holacracy)
27. [Secretaries and administrative assistants, US Bureau of Labor Statistics](https://www.bls.gov/ooh/office-and-administrative-support/secretaries-and-administrative-assistants.htm)
28. Chief of staff versus executive assistant: search summary of consultancy and blog sources, including [Executive Assistant vs Chief of Staff, ClickUp](https://clickup.com/blog/executive-assistant-vs-chief-of-staff/); Ciampa's HBR article not retrieved
29. [Stand-up meeting, Wikipedia](https://en.wikipedia.org/wiki/Stand-up_meeting)
30. [Business hours / office hours, Wikipedia](https://en.wikipedia.org/wiki/Office_hours)
31. [Organization, schema.org](https://schema.org/Organization)
32. [OrganizationChart.xsd, HR-XML 3.1 (Liquid Technologies)](https://schemas.liquid-technologies.com/HR-XML/3.1/organizationchart_xsd.html), via search listing only

## Reference check (2026-12-04)

Each summary-cited reference was opened by URL and compared with the sentence citing it. No searches were run.

[1] ok (division as "a collection of functions which produce a product"; functional structure examples)
[2] ok (first sense matches; France is only an example of the territorial sense; "sphere of knowledge" present)
[3] ok with caveat: types of departmentalization match; the page does not state "common basis" in those words; teams crossing departmental lines is stated
[4] fixed: the key-concepts page does not define team size or "bounded group"; the definition is cited to [5] in the summary
[5] ok (the redirected TIM page says "a stable group of 5 to 9 people working towards a shared goal as a unit")
[6] ok ("a group of people with different functional expertise working toward a common goal")
[7] ok (same page as [3])
[8] ok with caveat: two reporting lines and "accountability without control" are stated; the cost cited on the page is lost energy and efficiency, not accountability ambiguity as such
[9] fixed: the page attributes one-Accountable to "some theories of project management"; the summary now says so
[10] fixed: the Stanford clip does not explain the DRI practice; the Bitesize page does (one person accountable); the Apple link to Jobs is "reportedly"
[11] ok (temporary; "does not usually make final decisions")
[12] ok
[13] ok with caveat: standing and ad hoc, reports to a parent body; the page does not say committees "deliberate"
[14] ok (buffer between the chief executive and direct reports)
[15] ok with caveat: describes protective gatekeeping for the CEO, not the word "buffer"; the buffer claim rests on [14]
[16] ok with caveat: the page says "secretary" is being replaced by administrative assistant and links it to low-status work; "clerical" is the report's paraphrase
[17] ok with caveat: the page covers the clerical sense and points to a separate page for senior titles; "Secretary of State" is not named
[18] ok (senior corporate governance position)
[19] ok (temporary room for a crisis or goal)
