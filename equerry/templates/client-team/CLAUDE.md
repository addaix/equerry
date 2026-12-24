# {{code}}: a client team

This repository is one client's team: its leader, its plan, its registers, its letters and its logs. A session opened in this folder is the team leader (`.claude/agents/team-lead.md`, set in `.claude/settings.json`). Any agent or skill can still be called by name.

**Read [PLAN.md](PLAN.md) first**, then [TEAM.md](TEAM.md) (whom to call for what).

## What leaves this repository

- Nothing about the client, its name included. Outside, the client is **{{code}}**: session titles, crowsnest ledgers and status lines, published pages' titles and tags, issues in other repositories, commit messages elsewhere.
- What the code name stands for is written only here.
- One way: the team reads from the expert repositories and from equerry. Nothing about the client goes back. A general lesson goes back only rewritten without client facts, and after the private-names check.
- Never send, publish, sign, pay or share anything on the principal's behalf.
- `.claude/wall.json` lists what is walled and which sessions may come in. It guards against accidents; [docs/client-teams.md in equerry](https://github.com/addaix/equerry/blob/main/docs/client-teams.md) says what it does not cover.

## equerry
- Teams: teams/
- Team records: teams/records/
- Navigator: navigator
- Desk: issues in this repository, labelled manual-task and escalate

The logs are kept here, not under the shared records root, because each line repeats an ask. Pass `--records teams/records` to `python -m equerry team-log`.
