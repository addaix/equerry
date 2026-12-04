# What multi-agent systems and "AI workforce" products call their organisational units, and which words equerry should speak

Research report, 2026-12-04. Theme 3 of the equerry vocabulary work. It does not repeat [agent-organisation-architecture.md](agent-organisation-architecture.md), [prior-art-ai-secretaries.md](prior-art-ai-secretaries.md) or [self-growing-agent-organisations.md](self-growing-agent-organisations.md), which already cover A2A, MCP and several "AI company" systems. Public repository: examples are invented and no private names appear.

## Summary and recommendation

**Main finding.** The field has no shared word for the organisational unit, and the one word everybody shares, "agent", is the most overloaded: Claude Code's own `/list-agents` uses it for subagents, teammates and whole separate sessions at once [23], and Copilot Studio defines an agent as "an AI assistant" [34]. The words that do converge across unrelated traditions are **role** (every classic organisation model, MetaGPT, CrewAI, Lindy, Sintra), **team** (AutoGen, Claude Code, MetaGPT's prose, Agentforce, Microsoft Teams) and **message** (Claude Code, A2A, MetaGPT). The coordinator is the least stable word: manager (CrewAI), supervisor (LangGraph), coordinator (ADK), team lead (Claude Code), project manager (MetaGPT), recruiter (AgentVerse), selector (AutoGen), nothing at all (ChatDev, AGR, MOISE+, OperA as far as I could verify). Products for non-developers sell "employees" or "teammates" with job titles; the only empirical usability study I found (N=31, two commercial agents) found capabilities misaligned with users' mental models, but it did not test any word [36].

**Recommendation: a two-register vocabulary.** Speak the left column to the owner (by voice and on screen), keep the right column in code, skills, docs for contributors and when talking to other frameworks. Where I could find no source for a choice, the row says "my judgment".

| Concept | Everyday register (owner-facing) | Technical register (kept alongside) | Why |
|---|---|---|---|
| Front agent | **the secretary** (a job title, not a persona name) | front agent; lookout when it only watches | A job title is the pattern the commercial products converged on (Lindy's "Executive Assistant", Devin's "Chief of Staff" bot) [29][33]. Avoid "assistant" as the generic word: Copilot Studio uses it for any agent [34] (CAMEL and OpenAI's older API also do; unverified here: the CAMEL abstract [4] does not show it and the OpenAI claim has no cited source). |
| Team | **team** | team; group when speaking to the classic MAS literature | AutoGen defines a team as "a group of agents that work together to achieve a common goal" [13]; Claude Code, Agentforce and Microsoft Teams use it too [21][32][42]. Collision: Claude Code's experimental "agent teams" are one ephemeral team per session [21], so always write "standing team" in docs and never reuse the flag's name for ours. |
| Department | **do not add a layer by default**; if a second level is needed, department = a set of teams in one domain | domain | No framework or product I read uses "department" as a structural unit, so there is no prior art to inherit or collide with (absence in the pages I read, not a systematic survey). My judgment: it is only worth a word when teams outnumber what the owner can hold in mind. |
| Member agent | **colleague** in speech, addressed by job title ("the bookkeeper"); noun "member" in lists | agent, subagent definition, role | Role titles are what Lindy, Sintra and Devin sell, and Motion names features by role ("AI Project Manager") rather than selling employees [29][30][31][33]; Claude Code already says "teammate" for a peer session [21]. Do not say "employee": the vendor register, and a poor fit when a people/legal team exists (my judgment), and the anthropomorphism literature reports expectation gaps (secondary evidence, section 5) [39]. |
| Skill | **skill** (gloss: "a playbook it follows") | SKILL.md, Agent Skills standard | Claude Code's own word, and its docs call bundled skills "prompt-based playbooks" [22][25]. Beware A2A, where "skills" in an Agent Card are advertised capabilities, a different thing [19]. |
| Knowledge base | **library** for documents; **house rules** for standing instructions; **notes** for what an agent remembers | CLAUDE.md, auto memory, retrieval index | Claude Code separates instructions you write from notes Claude writes for itself [25]; Copilot Studio says "knowledge sources" [34]. The three-way split of words is my proposal. If one word is wanted, "knowledge base" is accepted everywhere and is the safe fallback. |
| Working session | **session** ("a working session with the finance team"); the long-lived container of related sessions is a **project** | session, background session, attach/resume | "Session" is already Claude Code's noun and its verbs are resume and attach [24][25]; Basecamp's "project" is the closest everyday container with tools and people inside it [41]. See section 4 for why not channel, room or office. |
| Message between sessions | **message** (a note one session sends another); **handoff** only when ownership of the work moves | message, SendMessage, mailbox, handoff | Claude Code: "A message is a piece of text one Claude writes to another, never the sender's conversation history" [23]. OpenAI: a handoff "transfers control" [16]. Keeping the two words apart preserves a real distinction. |
| Connector | **connector** | MCP server | Claude Code's glossary defines a connector as an MCP server added to a claude.ai account [25]; Copilot Studio uses the same word for data sources [34]. |

**Three cautions that cost nothing.** (1) Do not use "channel" for anything: in Claude Code a channel is an MCP server that pushes events into a session [25], Copilot Studio's "channels" are the apps where an agent is published [34], and Slack/Teams/Discord use it for a conversation space [40][42]. (2) Do not use "agent team" or "teammate" as our own coined terms without the "standing" qualifier, for the reason in the table. (3) "Workflow" means something specific to Anthropic ("predefined code paths") and to Copilot Studio (a separate building block from agents) [27][34]; reserve it for that sense.

## 1. Multi-agent research systems and classic organisation models

The question per system: what is the unit, the conversation, the coordinator. Fetches of full PDFs failed for several papers (binary, over the size cap), so entries rest on arXiv abstracts and the HTML versions, which the fetch tool returned only up to about 100,000 characters; anything not read is marked.

| System | Unit | Conversation / meeting | Coordinator | Source |
|---|---|---|---|---|
| MetaGPT | "software company" with five roles (Product Manager, Architect, Project Manager, Engineer, QA Engineer); SOPs encoded into prompts | a **shared message pool** with a "solution-subscription mechanism": agents publish and read what concerns their role | none named; the Project Manager is the closest (breaks work into tasks for Engineers) | [1] |
| ChatDev | a "chat-powered software development framework"; agents with social roles (CEO, CTO, programmer, reviewer, tester); the phrase "virtual software company" was not found in the HTML text I read | **chat chain**: waterfall phases (design, coding, testing) made of subtasks; each subtask is a dialogue between an **instructor** and an **assistant** until consensus. "Seminars" were not found in what I read | none; sequence plus instructor role per subtask | [2] |
| AgentVerse | "multi-agent group" / "expert group" that can change composition | four stages: expert recruitment, collaborative decision-making, action execution, evaluation; **horizontal** (democratic) or **vertical** (solver plus reviewers) structure | a **recruiter** agent "similar to a human resource manager" | [3] |
| CAMEL | role-playing agents; a "society of agents" is the object of study | role-playing conversation guided by "inception prompting" (the AI user and AI assistant role names are not on the abstract page; I did not read the full text) | none in the abstract | [4] |
| Generative Agents | agents in a sandbox "small town"; memory, reflection, planning | natural-language interaction, emergent coordination (a party invitation spreading) | none: no organisational vocabulary beyond the town | [5] |
| AGR (Aalaadin) | **agent, group, role**; the group is "the basic unit of agent aggregation"; a role is "an abstract representation of an agent function, service or identification within a group" and is local to a group | the group is "a context of interaction", "an organizational unit in which all members are able to interact freely" | none in the core model (a group manager role exists in later AGR work, but I did not verify it) | [6][7] |
| MOISE+ | three dimensions: **structural** (roles, groups, links), **functional** (global plans, missions, goals), **deontic** (obligations, permissions) | the functional plan, not a meeting | none; roles carry obligations | [7][8] |
| Gaia | an MAS as "an organisation of interacting roles"; macro (society) and micro (agent) levels | interactions between roles (detail not read) | not read | [9] |
| OperA | **organisational model** (roles, interaction structure, norms), **social model** (maps roles to agents), **interaction model** (contracts); **scenes** follow **scene scripts** | the **scene** is the nearest thing to a meeting | not read | [10] |

Two points matter for equerry. First, the classic models separate the *role* from whoever plays it (AGR: an agent may handle several roles, each local to a group [7]; OperA's social model maps roles to agents [10]). That is exactly the relation between a job title ("the bookkeeper") and the session or definition that fills it today, so "role" is the right technical word for the slot and the everyday word for the person-like handle. Second, MOISE+ keeps structure, function and obligation independent so one can change without the others [8]; equerry's team letters (who), playbooks (what) and approval rules (may) map onto that three-way split. A 2015 survey notes there is "no a fit-to-all organizational model" [7].

## 2. Developer frameworks: their word to a generic concept

| Generic concept | CrewAI | AutoGen / AG2 (AgentChat) | LangGraph / LangChain | OpenAI Agents SDK | Google ADK / A2A | Claude Code / Agent SDK |
|---|---|---|---|---|---|---|
| A worker | agent (role, goal, backstory, tools) [11] | agent | agent | "LLMs equipped with instructions and tools" [17] | agent; A2A: server/remote agent [19] | subagent (Markdown file with YAML frontmatter) [20]; teammate [21]; a session [24] |
| A group | **crew**: "a collaborative group of agents working together to achieve a set of tasks" [11] | **team**: presets RoundRobinGroupChat, SelectorGroupChat, MagenticOneGroupChat, Swarm [13] | multi-agent system; patterns subagents, handoffs, skills, router, custom workflow [15] | not named | multi-agent system | **agent team**: lead plus teammates, task list, mailbox (experimental) [21] |
| Coordinator | **manager** agent in the hierarchical process [11] | a model selects the next speaker (SelectorGroupChat) [13]; the page I read did not mention a "group chat manager", which I recall from AutoGen 0.2 but did not re-verify | **supervisor**, which "controls all communication flow and task delegation"; supervisors of supervisors [14] | the active agent after a handoff | **coordinator** role in collaborative workflows [18] | **team lead**, fixed for the session's life [21]; the main agent for subagents [20] |
| Unit of work | **task** (description, expected output, agent) [11] | task given to a team run, ended by a termination condition [13] | graph node | run | A2A task | task in the shared task list: pending, in progress, completed [21] |
| Control flow | **process** (sequential, hierarchical); **flow** is the event-driven layer above crews [11][12] | team type | graph | **handoff**: a tool `transfer_to_<agent>` that "transfers control" [16] | workflow agents (Sequential, Parallel, Loop) [18] | the agentic loop; skills, hooks [25] |
| Capability description | role/goal/backstory | agent description | tool description | `handoff_description` [16] | **Agent Card**, a JSON "digital business card" with identity, endpoint, capabilities, auth and `skills` [19] | subagent `description`; skill `description` [20][22] |
| Message | task output / context | chat message, HandoffMessage [13] | state update | conversation items | A2A message | `SendMessage`, mailbox JSON file per agent [21][23] |
| Persistent unit | none | none | thread/checkpoint | "Sessions", "a persistent memory layer for maintaining working context within an agent loop" [17] | A2A context | **session**: "a saved conversation tied to a project directory", nameable, resumable, forkable [24] |

Claude Code adds three distinctions that matter here. A **subagent** "stays inside the session that spawned it" and returns a summary; an **agent team** is several independent sessions with a lead, a shared task list and peer messaging; **cross-session messaging** lets separate sessions you run yourself pass plain text, addressed by session name, with inbound controls (`accept`, `hold`, `refuse`) and the rule that such a message "can't approve anything" [20][21][23][25]. Teammates can be reached directly by the owner (Enter on the panel) [21], and `/list-agents` lists subagents, teammates, other local sessions, cloud sessions and Remote Control sessions in one list [23]. The Agent SDK defines an agent as "an application that completes a task by planning its own steps and calling tools" [26], and Anthropic's earlier essay splits "agentic systems" into **workflows** (predefined code paths) and **agents** (the model directs its own process) [27]. Note that the SDK's branding rules allow "Claude Agent" but not "Claude Code" or "Claude Code Agent" for partner products [26], which matters for how a public framework names itself.

## 3. Products sold to non-developers

Vendor pages are marketing: they show the words chosen, not that the words work. Page summaries came from a fetch tool that summarises; quoted words are as returned.

| Product | Words for the AI | Words for the group / place | Notes | Source |
|---|---|---|---|---|
| Relevance AI | agent, "AI Workforce", tool, "multi-agent system"; verbs "Recruit", "Invent" (create an agent by describing it) | "AI Workforce: a digital team you can hire" | the product recruits agents like staff; has escalation to humans | [28] |
| Lindy | "AI employee"; named jobs (Account Manager, Executive Assistant, Bookkeeper...) | works inside Slack, email, text, calendar | asks approval for outside-facing actions at first | [29] |
| Sintra | "AI employees" / AI workers with given names and specialties (Soshie for social media, Cassie for support) | "workspace", "business profiles" | FAQ says they support staff, not replace them. The word "helpers" did not appear in what I read | [30] |
| Motion | no personified word; features named by job: "AI Project Manager", "AI Task Manager", "AI Calendar" | project, workflow | role titles without persons | [31] |
| Microsoft Copilot Studio | **agent** ("an AI assistant"), workflow, agent flow, topic, knowledge source, tool, harness | "primary agent works with specialized sub-agents"; publishes to "channels" | some agents get "their own account" to act proactively | [34] |
| Salesforce Agentforce | agent, "digital labor" | "agent 'teams'" via multi-agent orchestration | commercial, labour-substitution framing | [32] |
| Devin | "AI software engineer and teammate"; prebuilt "bots" (Chief of Staff, QA Engineer) | "@Devin in Slack or Teams"; "parallel cloud agents" | session per VM | [33] |

**Which words recur.** Everyday framing is a job title plus employee/teammate (Lindy, Sintra, Devin); the developer word "agent" survives in the platform products aimed at builders (Relevance, Copilot Studio, Agentforce). A new framework aimed at one owner who is not a developer sits between the two audiences, which is why the table above recommends job titles for the person-like handle and "agent" only in the technical register.

**What confuses users: evidence and its limits.**
- Definitional drift is documented: an AIES 2025 paper argues the term "agent" "has been diluted beyond utility" [35]; a trade-press piece records two different OpenAI definitions within one week and calls Salesforce's the most wide-ranging [37]. These are position pieces, not user studies.
- The one empirical study found is "Why Johnny Can't Use Agents": a think-aloud study, 31 participants, two commercial agents (Operator, Manus), 102 marketed agents reviewed. Users were impressed but "agent capabilities [were] misaligned with user mental models" and agents lacked self-monitoring [36]. It tests behaviour, not vocabulary, so it supports "set expectations" more than "avoid the word agent" (my inference).
- A 2026 compendium reports, second-hand, that another study (Shome et al.) found mismatches between agent behaviour and users' mental models, with users unsure of their own role [44]. I did not open the primary study.
- On personification ("employee", "coworker"): search summaries (not opened in full) report that humanlike appearance influenced hiring decisions more than trust, that highly humanlike agents drew forgiveness when they failed but risk "acute disappointment" when appearance promises more than performance, and that participants in a coaching study worried about unrealistic expectations [39]. This is indirect: none tested the word "employee". Estimate: the risk is moderate and mostly about expectations of reliability; a job title without a human name keeps most of the benefit.
- Not searched (budget or time): usability evidence specifically on "AI employee" labels, Microsoft's or Salesforce's own research on naming, and voice-interface naming studies.

## 4. Metaphors for the place where work happens

| Metaphor | What the sources say it is | Fit for a long-running session the user can enter and that can message others |
|---|---|---|
| Workspace | Slack: "work is organized into dedicated spaces called channels" within a workspace [40] | Too big: it is the whole organisation, not one session. |
| Channel | A topic space with many members and a shared history; Teams: a team contains channels, threads nest inside [42][43] | Poor: a session is one agent's context window, not a many-member room; and "channel" already means an event-pushing MCP server in Claude Code [25] and a publish target in Copilot Studio [34]. |
| Thread | A focused side conversation inside a channel [42] | Fits a bounded exchange or a reply chain, not a place you enter and return to over days. |
| Room | Synchronous, ephemeral (Discord voice, meeting rooms) | Matches "enter" but not persistence. No source tested it; my judgment. |
| Project | Basecamp: "Every project in Basecamp gets its own page", holding to-dos, message boards, chat; "you can invite co-workers, clients, and AI agents" [41] | Best fit for the container of related work; a project can hold several sessions. |
| Office | The whole organisation | Fits the dashboard or map view of everything, not one session. |
| Session | Claude Code: "a saved conversation tied to a project directory", resumed or attached by name [24][25] | The most accurate noun; the user-visible verbs already exist (attach, resume, rename) [24]. |

Recommendation: keep **session** for the running conversation with one team or member, use **project** (not channel) for the container, and say "open a session with the finance team" rather than "go to the finance channel". This is analysis, not a tested result.

## 5. Standard terminology and things you did not ask about

- **Standard terms.** Multi-agent system (MAS); organisation-centred MAS (OCMAS) versus agent-centred (ACMAS), a distinction from Ferber's principles as cited in a 2015 survey [7]; role, group, norm (obligation, permission, prohibition) [7][10]; orchestration versus choreography is common usage, not sourced here; "agentic systems" with workflows versus agents [27]; "harness" for the runtime around the model, used by both Claude Code and Copilot Studio [25][34].
- **Collisions inside our own stack.** "Channel" (above); "team" (Claude Code's experimental agent teams are one per session, cannot nest, and are not restored on resume [21]); "agent" (Claude Code lists sessions, subagents and teammates together [23]); "skill" (Claude Code skill versus A2A skill [19][22]); "workflow" (Anthropic versus Copilot Studio [27][34]); "assistant" [34][4].
- **Naming and branding.** The Agent SDK's branding guidance limits what a public product built on it may call itself [26]; check before choosing the framework's public name.
- **Experimental features.** The agent teams documentation marks them experimental and disabled by default [21]; vocabulary tied to them may move.
- **Voice.** A voice front agent is addressed by a short name; the table's job titles are short enough to say. Voice-specific naming evidence was not searched.

## Gaps and verification notes

- Not opened or unreachable: the full Ferber and Gutknecht 1998 paper and the HAL copy (access denied), the MOISE+ and Gaia full texts, the OperA primary papers (secondary summaries via search), Teams' own help page (404; the Teams definition rests on a search summary [42]), Discord's help page (403), the LangGraph multi-agent concepts page and ADK multi-agent page (redirect stubs; replaced by the supervisor README [14] and the ADK workflows page [18]).
- PDF fetches of MetaGPT, ChatDev and AgentVerse failed (binary or over size); the HTML versions were used, and the tool read only the first 100,000 characters of MetaGPT and AgentVerse.
- Fetch summaries are produced by a small model; load-bearing claims are quoted from them, but I did not diff them against the pages.
- About 10 of roughly 25 searches were used. No search was refused. Queries not run: voice-assistant naming studies, "AI employee" label usability, Microsoft and Salesforce naming research, and a second pass on AGR group-manager roles.

## REFERENCES

1. [MetaGPT: Meta Programming for a Multi-Agent Collaborative Framework (arXiv 2308.00352)](https://arxiv.org/html/2308.00352)
2. [ChatDev: Communicative Agents for Software Development (arXiv 2307.07924)](https://arxiv.org/html/2307.07924)
3. [AgentVerse: Facilitating Multi-Agent Collaboration (arXiv 2308.10848)](https://arxiv.org/html/2308.10848)
4. [CAMEL: Communicative Agents for "Mind" Exploration (arXiv 2303.17760)](https://arxiv.org/abs/2303.17760)
5. [Generative Agents: Interactive Simulacra of Human Behavior (arXiv 2304.03442)](https://arxiv.org/abs/2304.03442)
6. [Ferber and Gutknecht, A meta-model for the analysis and design of organizations in multi-agent systems (1998), record via the AGR follow-up on HAL](https://hal-lirmm.ccsd.cnrs.fr/lirmm-00269681)
7. [Abbas, Shaheen, Amin, Organization of Multi-Agent Systems: An Overview (arXiv 1506.09032)](https://arxiv.org/pdf/1506.09032)
8. [Hübner, Sichman, Boissier, MOISE+: Towards a structural, functional, and deontic model for MAS organization (2002)](https://repositorio.usp.br/item/001292019)
9. [Wooldridge, Jennings, Kinny, The Gaia Methodology for Agent-Oriented Analysis and Design (2000)](https://eprints.soton.ac.uk/253748/)
10. [Dignum, OperA organizing agent societies (Utrecht repository)](https://dspace.library.uu.nl/bitstream/1874/19709/1/dignum_05_organizing.pdf)
11. [CrewAI docs: Crews](https://docs.crewai.com/en/concepts/crews)
12. [CrewAI docs: Flows](https://docs.crewai.com/en/concepts/flows)
13. [AutoGen AgentChat: Teams](https://microsoft.github.io/autogen/stable/user-guide/agentchat-user-guide/tutorial/teams.html)
14. [langgraph-supervisor-py](https://github.com/langchain-ai/langgraph-supervisor-py)
15. [LangChain docs: Multi-agent](https://docs.langchain.com/oss/python/langchain/multi-agent)
16. [OpenAI Agents SDK: Handoffs](https://openai.github.io/openai-agents-python/handoffs/)
17. [OpenAI Agents SDK: overview](https://openai.github.io/openai-agents-python/)
18. [Google ADK: Workflows](https://adk.dev/workflows/)
19. [A2A protocol: Agent Discovery](https://a2a-protocol.org/latest/topics/agent-discovery/)
20. [Claude Code docs: Subagents](https://code.claude.com/docs/en/sub-agents)
21. [Claude Code docs: Orchestrate teams of Claude Code sessions](https://code.claude.com/docs/en/agent-teams)
22. [Claude Code docs: Skills](https://code.claude.com/docs/en/skills)
23. [Claude Code docs: Message your other Claude Code sessions](https://code.claude.com/docs/en/cross-session-messaging)
24. [Claude Code docs: Manage sessions](https://code.claude.com/docs/en/sessions)
25. [Claude Code docs: Glossary](https://code.claude.com/docs/en/glossary)
26. [Claude Agent SDK overview](https://code.claude.com/docs/en/agent-sdk/overview)
27. [Anthropic, Building effective agents](https://www.anthropic.com/engineering/building-effective-agents)
28. [Relevance AI: Announcing the AI Workforce](https://relevanceai.com/blog/announcing-the-ai-workforce) and [Relevance AI home](https://relevanceai.com)
29. [Lindy](https://www.lindy.ai)
30. [Sintra](https://sintra.ai)
31. [Motion](https://www.usemotion.com)
32. [Salesforce Agentforce](https://www.salesforce.com/agentforce/)
33. [Devin](https://devin.ai)
34. [Microsoft Copilot Studio overview](https://learn.microsoft.com/en-us/microsoft-copilot-studio/fundamentals-what-is-copilot-studio)
35. [Bent, The Term 'Agent' Has Been Diluted Beyond Utility and Requires Redefinition (AIES 2025; arXiv 2508.05338)](https://arxiv.org/abs/2508.05338)
36. [Why Johnny Can't Use Agents: Industry Aspirations vs. User Realities with AI Agent Software (arXiv 2509.14528)](https://arxiv.org/abs/2509.14528)
37. [TechCrunch, No one knows what the hell an AI agent is (2025-03-14)](https://techcrunch.com/2025/03/14/no-one-knows-what-the-hell-an-ai-agent-is/)
38. [Fully Autonomous AI Agents Should Not be Developed (arXiv 2502.02649)](https://arxiv.org/pdf/2502.02649), consulted only through search results for the point that definitions conflict
39. Anthropomorphism and expectations, search-result summaries only: [Humanlike AI in the workplace, Cambridge Judge Business School](https://www.jbs.cam.ac.uk/2025/humanlike-ai-in-the-workplace-comfort-or-control/); [The importance of distrust in trusting digital worker chatbots, CACM](https://cacm.acm.org/research/the-importance-of-distrust-in-trusting-digital-worker-chatbots); [Generative AI in Training and Coaching (arXiv 2508.11662)](https://arxiv.org/pdf/2508.11662)
40. [Slack help: What is a channel](https://slack.com/help/articles/360017938993-What-is-a-channel)
41. [Basecamp features](https://basecamp.com/features)
42. [Microsoft Support: overview of teams and channels](https://support.microsoft.com/en-gb/office/8e7b8f6f-0f0d-41c2-9883-3dc0bd5d4cda), read through a search summary
43. [Slack, Slack vs Discord](https://slack.com/blog/compare/slack-vs-discord) (vendor comparison, used only for how Slack describes itself)
44. [Defining AI Agents: A Compendium of Criteria, Metrics, and Benchmarks (arXiv 2609.11018)](https://arxiv.org/pdf/2609.11018), consulted through a search summary; its report of Shome et al. 2026 is second-hand

## Reference check (2026-12-04)

Each summary-cited reference was opened by URL and compared with the sentence citing it. No searches were run.

[4] unverified: the arXiv abstract does not show "assistant" roles; the paper body was not read
[13] ok (quote found)
[16] ok ("handoff() always transfers control")
[19] ok (Agent Card lists AgentSkill objects)
[21] ok (experimental; one team per session; lead and teammates)
[22] ok with caveat: the skills page says "prompt-based" but not "playbooks"; the glossary [25] has "Prompt-based playbooks", which the table also cites
[23] ok (message quote; /list-agents lists subagents, teammates and other sessions)
[25] ok (connector, channel, auto memory vs CLAUDE.md, session)
[27] ok (workflows as predefined code paths)
[29] ok ("Executive Assistant" role)
[30] ok (AI "employees" with role titles)
[31] fixed: no AI employees on the page; role-named features only; the table row now says so
[32] ok ("team" and "teammates" used for agents)
[33] ok (Chief of Staff bot template)
[34] ok (agent is "an AI assistant"; channels; workflows; knowledge sources)
[36] fixed: N=31 and two commercial agents (Operator, Manus) confirmed; "expectation mismatch" reworded to mismatch with users' mental models
[39] ok for the Cambridge piece (humanlike agents, expectation gaps); the other two items not opened
[40] ok
[41] ok
[42] ok
