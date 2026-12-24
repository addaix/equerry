# Projects

A project is a working unit with its own agents, skills, tools and memory: one private repository per project, which is also a Claude Code plugin marketplace. The repository holds the project's particulars; equerry holds only a name for it, so that saying the project's name wires in the right stuff. Nothing here loads anything itself: the platform loads a folder's agents, skills and plugins, and the `equerry-project` skill resolves a name and opens the right folder or plugin.

The schema is one file, [equerry/schemas/project.schema.json](../equerry/schemas/project.schema.json), with two documents, and [equerry/projects.py](../equerry/projects.py) loads and checks both against it. Examples: [project.card.yaml](../equerry/schemas/examples/project.card.yaml) and [project.entry.yaml](../equerry/schemas/examples/project.entry.yaml).

## The card

`project.yaml` at the project repo's root, schema `equerry/project/v1`. Fields: `name` (a slug), `aliases`, `principal` (an acquaint id), `repo` (`owner/name`), `plugin` (`plugin@marketplace`, or null), `status` (`active`, `paused`, `done`), `summary`, `agents`, `skills` (names, for the navigator; the files are the truth), `tools`, `channels` (correspond references; an address itself may live in the repo's private tier), `schedules` (`{what, when, how}`), `privacy` (`{class: public|internal|personal|special, local_only}`) and an optional `acquaint_project` (the people-side record, pointed at, never copied).

A card in a cloned repo is untrusted input. It has no free shell `install:` string. A `tools` entry is `{id, why}`, where `id` is a name in the [tool catalogue](catalogue.md). Installing goes through the `install_tool` action, which is `ask_first` in the consent table (no rule names it, so it falls to `unknown`), so a card can ask for a tool but never run a command. The loader refuses unknown keys, duplicate keys, anchors and aliases.

## The registry

`projects/<name>.yaml` in the principal's own equerry repo, one file per project so that entries merge cleanly. Schema `equerry/project-entry/v1`: `name`, `aliases`, `repo`, `plugin`, `status`, an optional `summary` and `acquaint_project`, and `path`. The registry is an index, not a copy: everything else is read from the project repo's own `project.yaml`.

The registry is committed, so a path is never absolute. `path` starts with `$PP/` (the projects folder on whichever machine reads it), or is omitted and derived as `$PP/<repo name>`. The loader refuses an absolute path, `~` and `..`. On a machine where `$PP` is not set, it means the folder that holds the principal's equerry repo: projects are checked out beside it.

A name or alias resolves to exactly one entry (case-insensitive). None, or several, is an error that lists the candidates; it never guesses, which is the rule acquaint follows for people.

```
python -m equerry projects list projects/
python -m equerry projects resolve projects/ <name-or-alias>
python -m equerry projects show projects/ <name-or-alias>
python -m equerry projects check projects/          # every entry, or one project.yaml card
```

An entry with `confidential: true` holds a code name and a status and nothing else; `resolve` finds its checkout by the name on the project's own card. See [client teams](client-teams.md).

## Opening a project

The strong form, the default: a session whose working folder is the project. Everything loads natively there: CLAUDE.md, agents, skills, settings, hooks and MCP servers. If the folder is missing, `gh repo clone <repo> <path>`, then open a new session in it (in the desktop app, the Code tab and that folder); an agent starts one with `crowsnest spawn` and that working directory.

The light form, to stay in the current session: `claude plugin install <plugin>@<marketplace> --scope local` once, then `/reload-plugins`, then `/add-dir <path>` for its files. Its skills and plugin agents become available beside the generic ones. Limits: plugin agents ignore `hooks`, `mcpServers` and `permissionMode`; and an added directory's CLAUDE.md does not load unless `CLAUDE_CODE_ADDITIONAL_DIRECTORIES_CLAUDE_MD=1` is set, so the skill reads `project.yaml` (and the project's state note, if it keeps one) into the conversation instead.

## Groups that already exist

If a principal already bundles repositories in working sets (a priv group, say), a group gets a card without being replaced: the entry's `repo` is the group's repository, `path` its checkout under `$PP`, and `plugin` is null while the group has no plugin. The group keeps doing what it does; the card only gives it a name the skill can resolve.

## The terminal is the exception

A principal who is not a developer should never have to copy a line into a terminal (addaix/equerry#145: in a first project's set-up, one principal pasted commands six times in one sitting, sometimes into the wrong terminal, and typed a secret twice because "no" read as if it would lose it). Every tool a project ships follows five rules:

1. **The agent runs it.** Installs, upgrades, checks and re-pins are the agent's: each interactive script has a form that asks nothing (`--check`, `--upgrade`) and allows itself in the project's settings. An update a fix needs reaches the principal by that form, run by the agent or by a weekly scheduled job, never by a pasted line.
2. **Choices go through the chat.** A question that is not private is asked by the agent in the session, and the answer passed to the script as an argument.
3. **Secrets and the principal's own yes go through a local page.** A password, an app password, a private phone number, the words that must never be published, and the yes for each send are asked in a page the script opens in the browser (served on this computer only, with a one-time address, closed after one answer), or behind a Desktop app button that runs the script; never in the chat, so the value never passes through the model, and the yes is bound to the exact text shown. [`equerry.ask`](../equerry/ask.py) is that page, standard library only: `ask([Field(...)])` and `confirm(text)` from Python, and `python -m equerry ask secret --service S --account A --label ...` from a shell (straight into the Keychain). `confirm` has no shell form on purpose: the program that sends calls it, started where the agent cannot change it, and sends the approved text at once (`Approval.valid_for(text)`, its `nonce` used once, valid one hour); an approval written to a file by a command the agent started proves nothing. Text that can look other than it is (invisible characters, direction overrides) is refused, and an address in mixed alphabets is flagged. The terminal stays available for whoever prefers it (`--terminal`). Its residual risk, to repeat in the project's own: a program running as the same user can read the process list, drive the browser and read what `/usr/bin/security` stored; the page keeps secrets and the yes out of the conversation with the agent, and is not a wall against such a program.
4. **Every question says what each answer does.** When a value is already saved, say so and keep it on Enter ("The app password is already in the Keychain: the mailbox stays connected. Enter keeps it; type new to replace it").
5. **Environment fixes happen once, at install.** A tool's folder goes on the PATH during set-up (`uv tool update-shell`), so no line the principal might ever paste needs a prefix.

The agent's guards are not loosened to get there: what the agent may run without asking is listed, word for word, in the project's settings, and the forms it may run cannot install from anywhere but the project's chosen index.

## The skill

[.claude/skills/equerry-project](../.claude/skills/equerry-project/SKILL.md): open, list, create or park a project by name. It is not yet in the kit's shipped set (see the pull request that introduced it for the open point).
