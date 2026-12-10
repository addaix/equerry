# Projects

A project is a working unit with its own agents, skills, tools and memory: one private repository per project, which is also a Claude Code plugin marketplace. The repository holds the project's particulars; equerry holds only a name for it, so that saying the project's name wires in the right stuff. Nothing here loads anything itself: the platform loads a folder's agents, skills and plugins, and the `equerry-project` skill resolves a name and opens the right folder or plugin.

The schema is one file, [equerry/schemas/project.schema.json](../equerry/schemas/project.schema.json), with two documents, and [equerry/projects.py](../equerry/projects.py) loads and checks both against it. Examples: [project.card.yaml](../equerry/schemas/examples/project.card.yaml) and [project.entry.yaml](../equerry/schemas/examples/project.entry.yaml).

## The card

`project.yaml` at the project repo's root, schema `equerry/project/v1`. Fields: `name` (a slug), `aliases`, `principal` (an acquaint id), `repo` (`owner/name`), `plugin` (`plugin@marketplace`, or null), `status` (`active`, `paused`, `done`), `summary`, `agents`, `skills` (names, for the navigator; the files are the truth), `tools`, `channels` (correspond references; an address itself may live in the repo's private tier), `schedules` (`{what, when, how}`), `privacy` (`{class: public|internal|personal|special, local_only}`) and an optional `acquaint_project` (the people-side record, pointed at, never copied).

A card in a cloned repo is untrusted input. It has no free shell `install:` string. A `tools` entry is `{id, why}`, where `id` is an id in the tool catalogue (addaix/equerry#108). Installing goes through the `install_tool` action, which is `ask_first` in the consent table, so a card can ask for a tool but never run a command. The loader refuses unknown keys, duplicate keys, anchors and aliases.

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

## Opening a project

The strong form, the default: a session whose working folder is the project. Everything loads natively there: CLAUDE.md, agents, skills, settings, hooks and MCP servers. If the folder is missing, `gh repo clone <repo> <path>`, then open a new session in it (in the desktop app, the Code tab and that folder); an agent starts one with `crowsnest spawn` and that working directory.

The light form, to stay in the current session: `claude plugin install <plugin>@<marketplace> --scope local` once, then `/reload-plugins`, then `/add-dir <path>` for its files. Its skills and plugin agents become available beside the generic ones. Limits: plugin agents ignore `hooks`, `mcpServers` and `permissionMode`; and an added directory's CLAUDE.md does not load unless `CLAUDE_CODE_ADDITIONAL_DIRECTORIES_CLAUDE_MD=1` is set, so the skill reads `project.yaml` (and the project's state note, if it keeps one) into the conversation instead.

## Groups that already exist

If a principal already bundles repositories in working sets (a priv group, say), a group gets a card without being replaced: the entry's `repo` is the group's repository, `path` its checkout under `$PP`, and `plugin` is null while the group has no plugin. The group keeps doing what it does; the card only gives it a name the skill can resolve.

## The skill

[.claude/skills/equerry-project](../.claude/skills/equerry-project/SKILL.md): open, list, create or park a project by name. It is not yet in the kit's shipped set (see the pull request that introduced it for the open point).
