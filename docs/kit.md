# equerry.kit: safe updates for what is installed on machines nobody operates

`equerry.kit` installs the files equerry ships (the fix-at-source skill, the equerry-project skill (open a project by name, see `docs/projects.md`), the fix-at-source hook, the hook entries for `settings.json`, and a marked block for `CLAUDE.md`) so that they can be updated, checked and undone on the machine they are on. It uses only the standard library and `dol.atomic`, and imports nothing else from equerry, so it can become its own package.

```
equerry kit adopt            # take over an existing copy-install, or install
equerry kit update           # verify, check, switch, health-check, roll back on failure
equerry kit status | check | rollback | accept <item> | decline <item> | pause | resume | uninstall
python -m equerry kit build-release --source .   # write release.json (CI does this; it is not committed)
```

`--home PATH` points any command at another home folder; `--source PATH` gives `update` and `adopt` a checkout or an unpacked tag (the default is a clone of `https://github.com/addaix/equerry` at `main`, with its history, so earlier shipped versions are recognised; `--url` and `--ref` given to `adopt` are saved, and later updates follow them). There is no signed release yet, so an update is announced and `update --yes` applies it. A machine that adopted the kit when its default was `stable`, a ref the repository does not have: upgrade the equerry package first, then run `equerry kit update --yes` with it, which saves `main` (a release that asks for more than was accepted is held first, as below).

## What is whose

| | Belongs to | On update |
|---|---|---|
| The skill folder, the hook script | the kit: the live paths are links through `current` | replaced by a new generation, one rename |
| The block in `CLAUDE.md`, the hook entries in `settings.json` | the kit, inside its markers or its recorded entries | written at install; changed only under the conffile rule |
| Everything else in the agent home | you | never written |

The conffile rule: a region is replaced only if it still matches the hash of what the kit wrote. If you changed it, your version stays, the shipped one is staged under `generations/N/pending/`, and the item is held (`status` lists it; `accept` takes the shipped one and moves yours to the trash folder; `decline` keeps yours). An item still held when an update is applied is staged again from the new release, so `accept` always installs what is live. A region whose markers you removed counts as declined and is not added back. Regions are found by the stable id prefix of their markers (`<!-- equerry: fix-at-source block` and `<!-- /equerry: fix-at-source block`), and every write re-reads the file just before the atomic rename and aborts if another program changed it meanwhile.

## File layout

```
<home>/.claude/skills/fix-at-source      link to current/skills/fix-at-source
<home>/.claude/hooks/fix_at_source.py    link to current/hooks/fix_at_source.py
<home>/.claude/CLAUDE.md                 the block: two markers and one @-import of a file in current
<home>/.claude/settings.json             the hook entries, plus one SessionStart entry for the bootstrap
<home>/.local/share/equerry-kit/
    bin/update                           the bootstrap (stdlib only)
    sources/equerry/generations/N/       skills/, hooks/, claude-md/, kit_code/, release.json, pending/
    sources/equerry/current, last-good   links to generations
    state.json, ledger.jsonl             what is true of this machine; one line per action (the last 1000, of about the last year), no file contents
    trash/                               what pruning, accepting, uninstalling and cleaning up (unfinished copies, links to what is no longer shipped) move aside; nothing is deleted
```

The last three generations and `last-good` are kept; older ones move to `trash/`.

## An update

1. Verify the file hashes against `release.json`, then the signature if there is one (`ssh-keygen -Y verify -n equerry-kit`, with the allowed signers stored at adopt). A failed check stops everything.
2. Compare the release's declared capabilities (hook events and matchers, tools named in skills, skills, agents, packages, hosts, paths, permission rules, env, the bootstrap) with the accepted ones. Anything new holds the whole release before anything is staged; `accept <version>` allows it.
3. An unsigned release is only announced ("an update is available"); `update --yes`, your own command, applies it. Nothing unsigned is ever applied automatically.
4. Stage generation N+1, place it into a throwaway home (`HOME` and `CLAUDE_CONFIG_DIR` set to it) and run the probes: each `SKILL.md` has a name and description, each hook script exits 0 within its timeout on fixture input for every event it is registered for, the block markers are present once, `settings.json` is valid with the expected entries, and the generation's updater code imports.
5. Switch `current` with one rename under a lock, run the probes on the live paths, then move `last-good`. On any failure `current` goes back to `last-good` and the release is held on this machine, with the reason in the ledger.

## The bootstrap

`bin/update` is called by one SessionStart entry. It returns at once, runs the updater at most once a day (detached), and prints one line when something happened. It runs the updater code of the last good generation, never the release being applied; if that run breaks or times out, the bootstrap renames `current` back to `last-good` itself. A run that works but has nothing to apply (no network, a release it refused) leaves the live version as it is. `pause` stops it; `uninstall` puts plain copies of generation 0 back, removes the block and the bootstrap entry only if they still match what the kit wrote, and leaves the data folder. `adopt` after that is a new install, from the repository and channel saved before (after an uninstall by a version that did not record it, `adopt` says so: run `uninstall` once more first): the earlier generations go to `trash/`, and what you had held or declined is looked at afresh. An `adopt` that was cut short is taken up by the next one; a hook event removed in between is written again.

An install whose `state.json` is damaged or missing is read as paused: every command and, once a day, the session start say so, and nothing is run, rolled back or overwritten. Put a good copy back, or move the file away and run `adopt`, with `--url` and `--ref` if you had a repository or channel of your own: it writes the state again from the live generation, which stays live, holds what is not as the kit wrote it and any release you had rolled back, puts a missing bootstrap entry back, and leaves updates paused until `resume`. What you had declined, or removed whole (the block, the hook entries), is not known any more: it comes back, and can be declined again.

## What a manifest may and may not do

A manifest is untrusted input. Every path in it must be relative, normalised, without `..` and under its component's prefix; placements are a fixed allowlist (`.claude/skills/<name>`, `.claude/hooks/<file>`, the CLAUDE.md region, the settings entries). The client re-derives the capabilities (hook events and matchers, the command template, the placements, skills, tools, the bootstrap) from the verified files and refuses a manifest whose claims differ. Anything shown to the person that came from a manifest is cut to a strict character set. Notices reach the person as a SessionStart `systemMessage`, never as text the model reads.

## Last good, and the interpreter

A generation becomes `last-good` only after its own updater has completed one run (`equerry kit selfcheck`, run by the bootstrap right after a switch); until then the bootstrap runs the newest verified generation's updater and falls back to the previous verified one. The code that runs on the machine (the bootstrap, the generation's `kit_code`, the probes) uses `python3` from the PATH and works on the 3.9 that a stock Mac has, with or without `dol`.

## Release manifest

`release.json` is generated from a checkout (`build-release`): the commit, the version, each component with files, placement and sha256, the hashes of every earlier shipped version of each component (from the repository's tags, else from the history of those files) so an old copy can be told from your edit, and the declared capabilities. `equerry/kit/capabilities_extra.json` holds the hand-kept entries (hosts, paths).

`python scripts/build_release.py --write [--key SSH_KEY]` writes `release.json` (and `release.json.sig`, namespace `equerry-kit`) at the source root, for committing on the release ref. If a source has no `release.json`, the client builds one locally from the files, treats the release as unsigned (announce-only, `update --yes` applies it) and skips the file-hash check, since the manifest was computed from those same files.
