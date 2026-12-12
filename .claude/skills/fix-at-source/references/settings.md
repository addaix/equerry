# fix-at-source settings

One JSON file holds everything that differs between hosts: `$FIX_AT_SOURCE_SETTINGS` if set, else `~/.claude/fix-at-source.json`. Every key is optional; a missing or unreadable file means every default below. Keys that start with `_` are comments. `python3 ~/.claude/hooks/fix_at_source.py settings` prints the resolved values, the file it read, and any key it does not know.

The defaults suit a host with no principal model and no private companion repositories: every inferred rule is held for the principal, expiry only ever closes one, and no rationale is written anywhere public. A value of the wrong kind (a string for `hold_days`, `null` for a path that has a default) is ignored for that key's default, and `settings` lists it under `_ignored_bad_values`.

| Key | Default | What it sets |
|---|---|---|
| `skill` | `~/.claude/skills/fix-at-source/SKILL.md` | the path the hook's lines point to |
| `event_log` | `~/.local/state/fix-at-source/events.jsonl` | the hook's metadata log (`$FIX_AT_SOURCE_LOG` overrides it) |
| `digest` | `~/.local/share/equerry/verdicts/landed.jsonl` | the "landed on your behalf" digest: one JSON line per rule landed without the principal, beside the verdict log of the equerry data root |
| `private_rationale` | `[]` | where the reasons behind a change to a public repository go, as repository patterns tried in order, `{owner}` and `{repo}` filled from the public one (e.g. `["{owner}/_{repo}", "{owner}/private-notes"]`); empty means the digest row only |
| `principal_model` | `null` | the skill or agent that predicts the principal's view of a rule (verdict mode); `null` means none, so every inferred rule is held |
| `adversary` | `"contradictor"` | the agent briefed to refute an inferred rule |
| `always_hold` | `["secret_or_account_change", "grant_permission", "spend", "publish", "message_person"]` | consent classes (`docs/consent-table.md`) an inferred rule may never land in without the principal, by review or by expiry |
| `hold_days` | `7` | how long a held rule waits before the expiry job sends it to an independent decider |
| `retire_days` | `90` | how old a write-back must be before `retire` lists it as a candidate for retirement |
| `retire_repos` | `[]` | local checkouts (paths, `~` allowed) whose `Origin:` commits `retire` also lists, from their default branch (`origin/HEAD`, else `origin/main`, `origin/master`, `main` or `master`, else the current one, saying on stderr which it read; an empty checkout is skipped and said); `retire --repo PATH` replaces it for one run |
| `held_label` | `"write-back:held"` | the label on a held rule's pull request; `held` searches for it |
| `held_author` | `"@me"` | whose pull requests `held` searches (`gh search prs --author`); `""` searches every author the label reaches |
| `recall_rules` | `null` | a recall-rules file for rung 3 (a hook that fires a rule when a pattern is written); `null` skips that rung |
| `host_notes` | `null` | a Markdown file of this host's additions to the skill (its own tools for finding an owner, its own guards); read after the skill |

Example, for a host with a principal model and private companion repositories:

```json
{
  "principal_model": "principal-review",
  "private_rationale": ["{owner}/_{repo}", "{owner}/private-notes"],
  "host_notes": "~/agent-config/fix-at-source-host.md"
}
```

The digest row: `{"v": 1, "at", "repo", "pr", "rule", "origin", "why", "revert", "reviewers", "decided_by"}`, written only by `fix_at_source.py digest add`, which refuses a row without `repo`, `pr`, `rule`, `origin`, `why` and `revert`.
