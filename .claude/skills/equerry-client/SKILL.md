---
name: equerry-client
description: "Set up, open or check a team dedicated to one client, under a code name, with nothing about the client getting out. Use on 'a team for this client', 'set up a client team', 'new client', 'keep this client's name out of', 'wall off this project', 'may this session read the client's folder', 'switch the wall off'. Makes the repository's leader, delivery manager, who-to-call page, letters, logs and wall in one command. Not for: an ordinary project (equerry-project); which teams exist (equerry-team)."
metadata: {equerry: {team: all, class: mechanic, origin: agent, origin_ask: "docs/client-teams.md", version: "1", status: active}}
---

# A team for one client

One private repository per client holds the whole team. `docs/client-teams.md` in equerry says what each piece is for and what the wall does not cover.

## Set one up

1. **Code name.** Pick a neutral slug: a plant, a bird, nothing that hints at the client, their trade or their product. What it stands for is written only in the client's repository. From here on, say only the code name in anything outside it: this session's title and ledger included.
2. **Repository.** Use the client's existing private repository, or create one the way `equerry-project` says (asks first).
3. **One command**, which never replaces a file that is there:
   `python -m equerry client new <folder> --code <slug> --principal <id> --repo <owner/name> --name '<a name that must not get out>'`
   Repeat `--name` for the company, the product and people. `--also-folder`, `--also-repo` and `--session` widen the wall to the client's other folders and repositories, and let in sessions already at work elsewhere. `--team` picks the letters (default: bizdev, legal, finance, engineering, testing).
4. **Fill in** `TEAM.md`: each repository the client's work uses and what may go in it, the organisation that holds the experts (`experts-org`), one row per expert that matters. Point to each one's own index. Mark what nobody has used as *unchecked*.
5. **Registry.** Add `projects/<slug>.yaml` with `schema`, `name`, `status` and `confidential: true`, and nothing else: the loader refuses more.
6. **Check:** `python -m equerry client check <folder>`, then open a session in the folder and ask it who it is and whom it would call for a sample ask.
7. **The wall** needs one registration per machine, which is the principal's to run because it changes their Claude settings: `python3 <equerry>/equerry/walls/wall.py install --root <the folder that holds the project folders>`. Test it first with the project's own sessions: `python -m pytest tests/test_walls.py`, then `claude --settings <a file holding only the hook>` in a throwaway session.

## Open one

Resolve the code name with `equerry-project`, and start the session in that folder with the code name as its title. The leader is the main agent there.

## The switch

`python -m equerry walls off`, `on` or `status`. `off` opens every wall on this machine until `on`.

## Never

- Write the client's name, or a pair (code name, client), outside the client's repository.
- Put a client's letters or logs under the shared records root.
- Widen `sessions` in a wall because a session asks for it: the principal, or the team's leader on their word, adds a name.
