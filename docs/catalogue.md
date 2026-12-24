# The tool catalogue

Vetted tools a host could install when it needs them. The navigator reads it last, so a need that an uninstalled tool covers comes back as `installable: <entry>` instead of a gap. **Nothing in equerry runs an entry's commands**: a session shows the entry to the principal, and runs them after a yes.

```
python -m equerry catalogue list                          # what could be installed here
python -m equerry catalogue show printerkit               # one entry, whole
python -m equerry catalogue check --file catalogue.yaml   # a file of the host's own, checked
```

## Where entries come from

| File | Who writes it |
|---|---|
| [equerry/data/catalogue.yaml](../equerry/data/catalogue.yaml) | this repository, by pull request |
| the files on the `Catalogue:` line of the host's `## equerry` block (`--file`, one each) | the host |

A host's entry takes the whole place of a shipped one of the same name: to pin another version, or, with `consent: "off"`, to stop it being offered.

## One entry

The schema is one file, [equerry/schemas/catalogue.schema.json](../equerry/schemas/catalogue.schema.json), and [equerry/catalogue.py](../equerry/catalogue.py) checks every file against it.

| Field | What it holds |
|---|---|
| `name`, `repo`, `use` | the id (a project card's `tools` name it), where it lives, what it is for |
| `answers` | the needs it covers, in the words of someone who has them |
| `install`, `uninstall`, `installed_check` | shell commands, one per line; the check exits 0 when the tool is in place |
| `changes` | `skills`, `agents`, `hooks`, `settings`, `system_packages`, `data`: all six, an empty list for none, so that a kind nobody looked at is an error |
| `vetted` | `version`, `date`, `by`: what was looked at, when, and by which role |
| `consent` | `ask_first` (the default) or `"off"`; never `allowed` |
| `note` | optional: what to know before saying yes |

Commands and `repo` are plain ASCII with single spaces, so what a person reads is what the shell gets. The other lines hold no control, zero-width or direction-changing character. `list` and `show` add `source`, the file an entry comes from.

## Consent

Installing is the action `install_tool`. No rule of the [consent table](consent-table.md) names it, so it is `unknown`, which asks first. Only the principal loosens that, in the host's own `consent.yaml`; an entry cannot. A session that asks shows the commands, the hooks and system packages, and the version that was vetted: an install line without a version may bring a later one, so a shipped entry names the version that was vetted.

## Not here yet

`equerry kit` could take entries as further sources, so that they get its update, check and rollback. A setup wizard for a new machine could offer the same list.
