# Client teams

A team dedicated to one client, whose name and content stay inside it. It is a [project](projects.md) with three additions: a leader who is the folder's main agent, a delivery manager who tracks what was said, and a wall. `python -m equerry client new` writes it; the `equerry-client` skill says how to set one up.

## What is in the client's repository

| File | What it does |
|---|---|
| `.claude/settings.json` | `"agent": "team-lead"`: a session opened in this folder *is* the leader. Any agent or skill can still be called by name |
| `.claude/agents/team-lead.md` | the leader: a router. Sends each ask to one specialist, brings the answer back |
| `.claude/agents/delivery-manager.md` | the tracker: what was raised, agreed, waits, is done or was dropped. Works from the pages listed under `followed` in `project.yaml`, a setting because that list grows |
| `.claude/hooks/file_before_stop.py` | a Stop hook: once per message, asks the leader to have the delivery manager file what was said |
| `TEAM.md` | whom to call for what: the client's repositories and what may go in each, the experts, the agents and skills, the one-way rule |
| `LATER.md` | ideas to raise with the client later; the `client-idea` skill adds one |
| `teams/<team>/` | letters that let the leads work for this client only |
| `teams/records/` | the teams' logs. They stay here, not in the shared records root, because each line repeats an ask |
| `.claude/wall.json` | the wall: code name, folders, repositories, sessions let in, names that must not get out |
| `project.yaml` | the card, under the code name. `followed`: the pages the delivery manager follows. `shared`: each repository the client may read, with what must never be in it |

**Two layers, no more.** The leader calls specialists directly. The delivery manager is the one manager from the start, and earns it: tracking needs its own reading of the whole list and must not have an opinion on the work. Add another only when one area no longer fits in the leader's context.

**Why the logs are in a repository**, when elsewhere logs never are: this repository is the client's private record, holds no code that ships, and has the same readers as the asks.

## The code name

Outside the client's repository the client is its code name. The registry entry says `confidential: true` and may hold a name and a status, nothing else (the loader refuses a repository, a path, an alias or a summary). `projects resolve` finds the checkout by reading the cards under `$PP/projects`, so only the client's own card links the two.

A page that covers many projects (a brief, a report) passes its text through `equerry.walls.neutralise` before writing it: names become the code name (one of three letters or fewer only where it stands alone), and links whose address holds a name lose the address.

## The wall

`equerry/walls/wall.py` is a `PreToolUse` hook. It denies a call that names a walled folder or repository, through the file tools, the shell, a web fetch or an MCP tool, unless the session was started inside the wall or its name is on the wall's list. A permission deny rule cannot do this: deny rules allow no exception, so they would lock out the team as well.

| | |
|---|---|
| **Stopped** | reading, writing, searching or listing a walled folder (or a git worktree of the project) by its path, absolute, relative or through `~`, `$HOME`, `$PP`; working from inside it; naming a walled repository to `gh`, `git`, a fetch or an MCP tool |
| **Not stopped** | a search that starts above the folder and does not name it (`rg x $PP`), a wildcard path, a path a script builds or takes from a variable of its own, a repository whose owner and name are given apart to `gh api`, a second clone kept elsewhere, content already copied (search indexes, transcripts, old logs), a session that takes an allowed session's name, other programs, other machines, people |
| **Refused without need** | a command run from the folder that holds the project and that says the project folder's bare name, even inside a commit message; a text that gives the walled repository's full name |
| **Only an instruction** | using the code name in titles, ledgers and pages; not carrying client facts to expert repositories |
| **When it breaks** | the call goes through and a line is written to stderr: a bug here would otherwise stop every session on the machine. A wall file that is malformed opens that wall: `client check` and `walls status` say so |

Register it once per machine (`wall.py install --root ...`; it changes the principal's Claude settings, so the principal runs it). Switch: `python -m equerry walls off | on | status`.

## What a hook can and cannot do for the delivery manager

The Stop hook reliably *asks*, once per message. Whether something was worth filing, and filing it well, is the model's judgment. The opening report and the look before a message to the client are instructions in the leader's file.

## Keeping the page true

`python -m equerry client check <folder>` reports links of `TEAM.md` that no longer resolve, repositories of the experts' organisation the page does not mention, followed pages that are missing, broken links to the leads, and a card and a wall that disagree. For each `shared` repository it also reads every file, file name and commit message, history included, and says where something crossed over (never what). It knows the words listed in the card; an idea retold in other words needs a reader.
