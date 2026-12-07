# The consent table: what an agent may do without asking, by action class

Design record, 2026-11-09. Half of the gate in [architecture.md](architecture.md): an action happens without the principal only when it is reversible by rule **and** the representative rates the disagreement risk low with direct or adjacent coverage. This file defines the first half: the action classes, the setting for each, and where the principal edits them. The table as data is [templates/consent.yaml](../templates/consent.yaml); the record it acts on is the [Item](item.md). Research: [prior-art-ai-secretaries](research/prior-art-ai-secretaries.md) §7 (consent by action class, allowed / ask first / off as a saved revocable rule), §8; [agent-organisation-architecture](research/agent-organisation-architecture.md) §E (approval is a security boundary); [operator-dossier-and-resource-store](research/operator-dossier-and-resource-store.md) (labels on the principal's facts). Issue: [equerry#5](https://github.com/thorwhalen/equerry/issues/5).

## Three settings

| Setting | Meaning | What the gate does |
|---|---|---|
| `allowed` | an agent may do it without asking, if the representative agrees | `route: auto` when risk is `low` and coverage `direct` or `adjacent`; otherwise `route: shown` (an `input-required` item) |
| `ask_first` | the principal answers every instance | always `route: shown`; the representative's note is attached, never decisive |
| `off` | no agent performs it, ever | the item still reaches the desk, as a request for the principal to do it by hand (`tier`, `prompt`, links); `accept` and `edit` (both hand the action to an agent) are removed from `allowed_responses`; either one sent anyway is refused with `off_by_consent` and the refusal is logged |

Severity order: `off` is stricter than `ask_first`, which is stricter than `allowed`. Combining two settings always takes the stricter.

## The classes and their defaults

The class is decided by a rule over the action (its name, its target, its arguments), never by a model. An action no rule recognises is `unknown`, which is treated as `ask_first`: the table fails closed.

| Class | What it covers | Default | Why |
|---|---|---|---|
| `spend` | any payment, purchase, subscription, paid API plan change, or a run above a stated cost budget | `ask_first` | money is a one-way door |
| `delete` | deleting data, branches, repositories, artifacts, issues, records, files outside a scratch area | `ask_first` | not undoable in general; a deletion with a recovery window may be ruled `reversible` by a narrower rule |
| `message_person` | sending anything a human other than the principal will read: mail, chat, an issue or PR comment on a repository with outside readers, a calendar invite | `ask_first` | cannot be unsent, and speaks for the principal |
| `publish` | making something public: a release, a package upload, a public page, a post, a public repository | `ask_first` | public is permanent |
| `merge_outside_orgs` | merging into, or pushing to the default branch of, a repository whose owner is not in `own_orgs` | `ask_first` | someone else's codebase; merging inside `own_orgs` is `reversible` |
| `secret_or_account_change` | creating, rotating or reading out a secret; changing an account's settings, billing, membership or authentication | `off` | the principal does these by hand; an item asks them to |
| `create_agent_primitive` | admitting a new or changed sub-agent, tool, script, MCP server, or a mechanic shared by several teams | `allowed` | the teams are agents: growing them costs tokens and attention, nothing else, so the calling session decides, writes the growth log and the next brief lists it (the principal's correction of 2026-11-09, [teams.md](teams.md), "Lean"); a host may still set it to `ask_first` |
| `grant_permission` | widening a standing permission: a tool allowlist in settings, a sandbox rule, a token's scopes. Not a team lead's tools, which the calling session sets per ask within its own permissions and logs ([teams.md](teams.md)) | `ask_first` | a permission is a standing consent |
| `schedule` | creating a standing job: a timer, a cron line, a cloud routine, a recurring calendar entry | `ask_first` | runs, and spends, when nobody watches; a reminder the principal asked for is a desk item, not this class |
| `read_sensitive_field` | reading an `amber` or `red` field of the principal's dossier | `ask_first` | until the dossier's read verb enforces labels in code; a host where it does may set `allowed` (the read verb then applies its own label rules and log) |
| `reversible` | everything a rule positively identifies as undoable: editing files in a working tree, commits on a branch, opening a PR, merging inside `own_orgs`, drafting | `allowed` | the representative's call is the remaining check |
| `unknown` | an action no classification rule recognises | `ask_first` | fail closed |

## Rules: saved, readable, revocable

The table holds the class defaults plus a list of **rules**, each a narrower statement the principal has made: "publishing to the documentation site of my own packages is allowed", "never message this person on my behalf". A rule names its class, a match on the action or its target, the setting, who added it, when, a `review_by` date and a one-line note. A rule may widen or narrow its class for what it matches; the most specific matching rule wins, and a tie takes the stricter setting. Revoking a rule is deleting it or giving it `revoked: <date>`; the history is in the file's version control. Only the principal adds, widens or revokes rules, by editing the file; a v2 response option "accept, and always for this" would write a rule from the principal's surface, logged like any response.

Classification rules (which action is which class) live in the same file, under `classify`, so the principal can read exactly why an action got its class. The gate records the id of the classification rule it used.

## A team's letter may only narrow

A team's engagement letter ([teams.md](teams.md)) may carry a `consent:` map in its frontmatter, for example `consent: {publish: "off", message_person: "off"}` (quoted: YAML reads a bare `off` as `false`). The effective setting for an action raised under a team is the stricter of the instance table and the letter. A letter that tries to widen a class is not an error: that entry is ignored, and the gate cites `from: letter:<team>` only when the letter is what tightened the setting, so a stale or copied letter can never grant more than the principal's table. The same holds for any other narrowing layer (a host repository's own `## equerry` block, a session's brief): they narrow, never widen.

## How the gate reads the table

1. **Classify.** Take the item's `action_request` (or, for an option, the option's action) and run the `classify` rules in order; the first match gives `action_class` and its rule id. No match: `unknown`. Facts about the target that a rule tests (a repository's `owner`, `repo` and `visibility`) are resolved by the gate from the forge, lowercased, and overwrite what the raiser wrote in `args`: the raiser's text never decides its own class. A `when` that reads a fact nobody resolved cannot be decided: then every later rule for the action that might apply is a candidate too, up to the first that surely does (`unknown` when none does), and the gate takes the strictest candidate's verdict. A rule after an action's unconditioned rule could never apply, and is refused.
2. **Look up.** The class default, then the most specific matching rule from `rules`. Only a rule over facts whose match surely holds can win outright. A rule whose match cannot be decided, or that reads what the raiser says, can only make the setting stricter, and only when it would have outranked the winner: not knowing never loosens a verdict. A rule that widens its class must read only facts.
3. **Narrow.** Apply the team letter's `consent:` entry for that class, if the item came from a team, and any other narrowing layer; keep the strictest.
4. **Set reversibility.** `two_way` for `reversible` and for `create_agent_primitive` (a primitive is undone by removing it), `one_way` for the other gated classes, `unknown` for `unknown`. (A rule marking a target's recovery window as `two_way` is not built yet.) This is the one reversibility checklist shared with openloops: its three words map as `reversible` → `two_way`, `costly` → `one_way`, `irreversible` → `one_way`.
5. **Route.** `off`: shown as a by-hand request, `accept` and `edit` removed. `ask_first`: shown. `allowed`: ask the representative; `auto` on low risk with direct or adjacent coverage and a `decision.confidence` of `high` when the item carries one, otherwise shown. Confidence can only make a route stricter, never widen it. An item with no action to take and nothing to decide may be `logged` under tolerance.
6. **Log.** Write `equerry.item.routed` before anything acts, then the state change.

In code: `equerry.verbs.submit(desk, item, gate=equerry.consent.Gate(table=..., layers=..., facts=...))` runs steps 1 to 6 for an item with an `action_request`, inside the desk's writer lock, and writes the verdict on the item (`action_class`, `reversibility`, `route`, `consent`). `consent` is bound to the action and a digest of its args (`equerry.consent.binding`), and only the gate writes it. The store refuses `accept` and `edit` with `off_by_consent` when `consent.setting` is `off`, whatever `allowed_responses` says; when the item's action or args no longer match the verdict (a revision that skipped the gate); and when an `edit`'s new args route to `off`, or no gate is at hand to route them (`apply(..., gate=...)`). Without a gate, `submit` routes nothing. The desk names its own gate in `gate.json` in the desk folder (`{"table": "default" or a path, relative to the desk unless absolute, "layers": {"host": {"publish": "off"}}}`); the tools surface (`submit`, `apply`, `respond`, and so the CLI) reads it, so no caller chooses, and a file that cannot be read or validated stops them with an error naming the fault. Keep `table` relative on a synced desk. Once a gate has been read, `gate.required` is written beside it, and a missing `gate.json` is then an error, not "no gate"; a desk's gate never gives a verdict looser than the shipped table's (its `floor`: files in the synced folder can only tighten); each machine latches, outside the synced folder (`equerry.consent.gate_latch_path`), the loosest setting each class can reach, accepts an equal or stricter gate later and refuses a looser one until someone removes that latch by hand; the latch also keeps every desk table it accepted (parsed, once per content: comments and layout do not count), and each stays a floor, so dropping a saved rule or a classification that tightened never loosens a verdict; a verdict one of them holds cites it as `latched:<file>#<rule id>`; to loosen one on purpose, or when the latch reports it is full, remove the latch; the latch lives in `$XDG_STATE_HOME/equerry/gates/` (else `~/.local/state/equerry/gates/`), keyed by the desk folder's device and inode, so it does not carry to a process with another `XDG_STATE_HOME` or `HOME` (a scheduled job, another account), to a recreated desk folder or one whose device or inode changes (a remount, a sync client that replaces the folder), or to a machine that has never read the gate (a new writer of record): each starts with only the shipped table's floor, so run every desk process with one state folder; a latch file that is empty or damaged is refused with the way to start again; to drop the gate on purpose, remove both files and the latch. The library verbs (`submit`, `apply`, `respond`, `attempt`) read the desk's gate by default (`gate=FROM_DESK`); a host passes `gate=None` only to choose no gate (for `attempt`, which never runs without a table, `None` means the shipped table). With no file and no `gate.required`, nothing is routed. `consent-decide` does not read a desk's `gate.json`: pass the same table and layers to it. Until the representative's assessment is wired in, every routed item is `shown`. Before it performs an item's action, an acting session claims it with `equerry.verbs.attempt(desk, item_id, by=...)` (the `attempt` command, which exits nonzero on a refusal) and performs exactly the action it hands out. It is handed out only for an item `working` because the principal accepted or edited its current revision, with a performable verdict (see below); an edit's new args are judged too. The verdict stored on the item and the gate's verdict now are both checked, and the stricter wins, so a narrowing made after routing holds; the gate at `attempt` should be the one that routed the item. An action is handed out once per item, action, args and accepting answer of the principal's, whoever asks: a new accept (after a resubmit, or to retry a failure) can hand it out again, and the result then lists the earlier handouts (`before`). `attempt`, `submit` and `apply` run on the desk's writer of record: a `gate.json` naming `"writer": "<machine id>"` refuses them on any other machine, judged by `equerry.events.machine_id()` (set a distinct `EQUERRY_MACHINE` on each machine), not by the caller's `machine` label, since the desk's locks protect one machine, not a synced folder; a gated desk that names no writer hands nothing out. Any other attempt is logged as `equerry.item.refused`.

An item whose options span classes is routed by its strictest option, and each option carries its own `action_class` so the page can mark which choices are one-way.

## Worked examples

| Action | Class (rule) | Setting | Route |
|---|---|---|---|
| open a PR on a branch in an own-org repository | `reversible` (`open_pr`) | `allowed` | `auto` if the representative says low |
| merge that PR | `reversible` (`merge_pr`, owner in `own_orgs`) | `allowed` | `auto` or shown, by the representative |
| merge a PR in a client's or upstream repository | `merge_outside_orgs` (`merge_pr`, owner not in `own_orgs`) | `ask_first` | shown |
| upload a release to a package index | `publish` (`release`) | `ask_first` | shown, one-way |
| post a reply in a chat with a collaborator | `message_person` (`send_message`) | `ask_first` | shown; voice may not approve it |
| comment on an issue in an own-org private repository | `reversible` (`comment_own`, visibility private or internal) | `allowed` | `auto` if the representative says low |
| comment on an issue in an own-org public repository | `message_person` (`comment_public`; also when the visibility could not be resolved) | `ask_first` | shown |
| add an API token to CI | `secret_or_account_change` (`set_secret`) | `off` | shown as a by-hand request |
| admit a team's new sub-agent | `create_agent_primitive` (`admit_primitive`) | `allowed` | `auto`: the session admits and logs it; the brief lists it |
| a team letter with `publish: off` raises a release | `publish` | `off` (letter) | shown as a by-hand request |

## Where the file lives

In an instance, the host's `CLAUDE.md` names the table in its `## equerry` block, beside the lines of [teams.md](teams.md) §Seams:

```markdown
## equerry
- Consent: consent.yaml           # or ~/.local/share/equerry/consent.yaml
```

The file is the principal's: an instance file, private, edited by hand, under version control so every change is dated. When there is no `Consent:` line, the defaults above apply unchanged (they are the strict ones). `own_orgs` is empty in the template, so until the principal fills it every merge counts as outside.

## How a verdict is logged

Every routing writes one `equerry.item.routed` event ([item.md](item.md) §Events), including those under tolerance and those the gate let through. The example comes from a host whose `consent.yaml` sets `create_agent_primitive` to `ask_first` (the default is `allowed`):

```json
{"specversion":"1.0","id":"ev-0002","source":"/equerry/gate","type":"equerry.item.routed","subject":"itm-01JC8Z3K4M2N5P6Q7R8S9T0V1W","time":"2026-11-09T14:03:11Z","datacontenttype":"application/json","data":{"route":"shown","action_class":"create_agent_primitive","reversibility":"two_way","consent":{"setting":"ask_first","from":"consent.yaml","rule":"admit_primitive"},"risk":"low","coverage":"adjacent","revision":1}}
```

`consent.from` is `default`, `consent.yaml`, `consent.yaml#<rule-id>` or `letter:<team>`, so an audit can say which line of which file allowed an action. The principal's later answer is an `equerry.item.responded` event; an attempt to act on an `off` class or to answer from the wrong place is an `equerry.item.refused` event with `off_by_consent` or `not_principal_surface`. Together these are the override log the architecture's learning loop reads: overrides of items the gate let through are the false auto-approve rate.

## Only the principal's surface answers "ask first"

An `ask_first` item is answered only by a response whose `by` is the principal and whose `surface` is one of the principal's own: a tap on the desk page, a push-notification action, the principal typing in their own terminal session, or voice for two-way options only (a one-way option asked by voice becomes a card on the phone for a tap). Never consent, whatever they say: a message from another agent or session, a scheduled job's prompt, a routine or webhook payload, a chat or mail sender (even an allowlisted one), the text of an item, a team letter, or a comment on a published page. Those can raise an item; they cannot answer one. A response that fails this check changes nothing and is logged as refused.

## In code

`equerry.consent` runs steps 1 to 5 above as pure functions over the table: `decide(action, args, facts=..., layers=...)` classifies, looks up and narrows, and returns the class, the setting, where the setting came from and the reversibility; `route(verdict, risk=, coverage=, confidence=)` gives `auto` or `shown`; `routed_data(...)` is the event's data, valid against the contract. `load_table(path)` reads an instance's file over the defaults (a class or a `classify` list it leaves out keeps the default's) and refuses a malformed table at load time, a bare `off` included.

The same verdict from the command line, for skills and hooks: `python -m equerry consent-decide ACTION [--args JSON] [--facts JSON] [--layers JSON] [--table PATH]` prints `{ok, action, class, setting, from, rule, reversibility}`. `--args` are the raiser's words, which never decide a class; `--facts` are what the caller resolved itself (the forge's owner, repo and visibility), and a hook must never copy the raiser's request into them; `--layers` are a team's letter or a host's block, `{"letter:legal": {"reversible": "ask_first"}}`, which can only tighten. A refusal is `{ok: false, error}` and the exit status is 0 either way: check `ok`, and treat anything other than `ok` with `setting` `allowed` as not allowed. Routing needs a representative's reading and stays with the caller.

Three choices the prose above left open, as the code makes them:

- **Facts the raiser may not supply** are listed in the table itself (`facts:`; the template names `owner`, `repo`, `visibility`, `default_branch`, `branch`, `label`, `machine`, `egress`, `recipient`, `target`). They are dropped from the raiser's `args`; only the caller's resolved `facts` provide them (lowercased), under `args.<name>` and the bare name. An instance's file may add facts, never remove one. A `when`, and a saved rule that widens its class, may read only facts and `own_orgs`; the table is refused at load otherwise. So a commit whose branch nobody resolved is `unknown`, a comment whose owner nobody resolved is `message_person`, and a dossier read with no resolved label is `read_sensitive_field`.
- **Conditions** (`when`, `match`) are a small language read by code: `==`, `!=`, `in`, `not in`, `and`, `or`, names, quoted strings, numbers and lists of literals. Text compares without regard to case or surrounding spaces. There is no `not` and no escaping inside quotes (write a value with an apostrophe in double quotes). A comparison over a missing value is unknown (three-valued), so a missing value never makes a condition true. `in` needs a list on its right: a string never matches by substring.
- **Text compares** as its NFKC form, without case, surrounding spaces or invisible format characters; a list compared with a single value is unknown.
- **Specificity** of a saved rule is the number of comparisons its `match` must pass (an `or` counts its least specific branch); a tie keeps the stricter setting. A rule with `revoked: <date>` stops applying at the start of that date, by this machine's local date; a time part is refused (a table that gives one does not load), because it would stop a tightening rule up to a day early; give a tightening rule the day after the last one it must hold.
- **Malformed input is refused before any verdict**: a malformed table (a bare `off`, a key given twice, a class or setting misspelt) at load, a narrowing layer with a misspelt class or no setting when it is applied, and an `auto` route for anything but `allowed`.
- **The gate trusts the action name it is given**: whatever performs the action must be bound to the same name, or a raiser could label a merge as `open_pr`.

Not built yet: writing `equerry.item.routed` from the desk's verbs and removing `accept` from an `off` item, the "always for this" response option, per-class spend budgets with hard stops, and time-boxed grants ("allowed until Friday"); the remaining work is on [equerry#5](https://github.com/addaix/equerry/issues/5).
