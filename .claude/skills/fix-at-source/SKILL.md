---
name: fix-at-source
description: >-
  When the principal corrects you, states a standing instruction, or a bug gets fixed (frontend, backend, apps, deploys, docs, anything), fix the instance and then the source of the behaviour, so no session needs the same correction twice.
  Name the origin in one line (this code's own mistake, or something it inherited: a skill, a reference, a template or scaffold, a shared component, a doctrine in CLAUDE.md); write it back to that source at the highest rung that stops it recurring, or file an issue in its repo; send a rule you inferred through review, log it in the digest or hold it; keep skills from bloating; end every reply with the footer (Write-back and Recap lines).
  Use on "remember to", "from now on", "I already told you", "root cause", "fix it at the source", "so it doesn't happen again", "don't make me repeat this", on any bug fix, and whenever the `[fix-at-source]` hook line appears.
metadata:
  audience: agents
  hook: hooks/fix_at_source.py
  settings: references/settings.md
  claude-md-block: templates/claude-md/fix-at-source.md
---

# fix-at-source: a correction is fixed where it came from

The cost this removes: the principal repeating the same correction to each new session, because the first one was applied to one file and saved, at best, to the auto-memory of one directory, which no session elsewhere loads.

**Settings first.** Run `python3 ~/.claude/hooks/fix_at_source.py settings` (the hook's path in this agent home): it prints where the digest is, who reviews an inferred rule, where a public repository's rationale goes, and the host's notes file. Every key and its default: [references/settings.md](references/settings.md). When `host_notes` names a file, read it now: it adds this host's tools to the steps below.

## 1. Four steps, in order

1. **Fix the instance**, as asked. Add a regression test when there is a test suite.
2. **Name the origin, in one line.** Why did this happen *here*, and where did the cause come from? Use the table in §2. First ask: **would a fresh session, with the same context, make this mistake again?** If yes, it is not "my own mistake": the origin is what the environment did not give that session (a tool that answers the question, a check that stops the action, a line where it would be read), and that is what you write back. "Local mistake, nothing inherited" is valid only for a one-off slip a fresh session would not repeat; say why it would not.
3. **Write it back to the origin** at the highest rung in §3 that fits, under the authority rules in §4. When you cannot (another live session owns that repo, the change is not small, it is not your repo to land), file an issue in the origin's repo: the incident in general terms, the root cause, the failing case, the proposed rule or fix.
4. **Declare it, in the footer.** **Every** reply ends with the **footer**, whether or not anything was corrected: a blank line, a rule, a blank line, then the Write-back line and the Recap line as one blockquote, so the principal finds both at a glance:

   ```
   ---

   > **Write-back:** <what changed or was filed, where, with links>   (or: none: <why>)
   >
   > **Recap:** <one or two sentences; what waits on the principal>
   ```

   Both lines are always there, in every reply. A turn with nothing to tell (a watcher re-arming, a wake-up that finds nothing new) is not a reply: it ends with no prose and no footer, so the same footer is not repeated through the context. `none: <why>` is the Write-back line when nothing was written back: no correction in this turn, a local mistake, or a project-specific fact saved to the project's `CLAUDE.md`. The Recap says what was done and what waits on the principal. The `fix_at_source` Stop hook checks only after a correction: it asks for the footer once when a correction or a fix commit came after your last `Write-back:` line (plain, bold or quoted, outside code fences); the principal reads it to curate what you wrote.

## 2. Where origins live

| The origin | Example | Write back to |
|---|---|---|
| This code's own mistake, and a fresh session would not repeat it | an off-by-one written in this session | nothing beyond the regression test |
| A **gap in the environment**: any session would see the same defaults or evidence | checking whether a package is installed with the wrong interpreter, getting "no", and proposing a reinstall | the missing tool, check or line, at the highest rung in §3 |
| A **shared component or template** the code was built from | a text input loses focus after each keystroke because a shared field component is redefined on every render | the component's repo: fix + test there, or an issue with the failing case; also the app |
| A **skill or reference** that taught the wrong pattern, or did not teach the right one | a skill's example defines a component inside render | that skill's file, in place |
| A **rule that already existed** and was not followed | `CLAUDE.md` says "never hard-wrap prose" and a session wrapped it | not a restatement: move the rule up a rung, e.g. a check or a hook |
| A **principal's preference** that holds across projects | "link issues, never bare numbers" | the skill that owns that subject; the global `CLAUDE.md` only if it is cross-domain and must hold in every session |
| A **project-specific** fact or choice | "this app deploys from the server, not the laptop" | that project's `CLAUDE.md` or dev skill |
| A **tool or harness** behaviour | a hook that silently did not fire | the tool's repo, with the version |
| A **brief** that pointed the wrong way | a dispatch without the routing document | the skill or template the brief was written from |

To find the owner of a skill: `readlink ~/.claude/skills/<name>` gives its repo.

## 3. The rung, best first

1. **Make the bug impossible in the component or template**: a code fix with a test where the code is shared. Nothing to remember.
2. **A check that fails**: a test, a lint, a `PreToolUse` block, a CI step.
3. **A recall rule** that fires when the pattern is written, when the host has one (setting `recall_rules`); skip this rung otherwise.
4. **Sharpen an existing line** in the skill that owns the subject.
5. **A new line** in that skill.
6. **A line in the global `CLAUDE.md`**: last, for a cross-domain rule every session needs.

Auto-memory is not on the ladder: it loads only in sessions whose working directory matches.

## 4. Who may write where

- **The principal stated it**: their words are the gate. Write it back now, at the rung that fits, and land it.
- **You inferred it from the bug** (the principal did not state a rule): a code fix with a test, or correcting a factual error in a skill, you may land. A *new behavioural rule* you made up goes through §6: reviewed, then landed and logged, or held.
- **Another live session owns the origin's repo**, or you are inside someone else's repo: file the issue; never a second session on that repo.
- **Not your repo to merge**: open the PR or the issue, and stop there.
- **The origin's repo is public**: land there only the generic change, worded for any user of the package (a rule, a fix, a test). The incident and the principal's own reasons (their correspondence, clients, projects, "the principal asked") stay out of its commits, PR, issues and discussions. They go to the first repository the setting `private_rationale` names for it; with none, in the digest row's `why` and nowhere public. A change that only makes sense for this principal is not generic: it goes in their private config or data, not in the package.
- **The origin's checkout is live in the agent home** (its skills or hooks are symlinked into `~/.claude`): work in a git worktree on a branch; never switch the main checkout's branch under running sessions.

## 5. Keeping skills from bloating

- **Replace, don't append.** Search the owning file for the subject first (`rg -i <word> <skill dir>`). If a line exists, sharpen it. If it existed and was ignored, more words are not the fix: move up a rung.
- **One subject, one owner.** Write the rule once, in the file that owns the subject; other files point to it.
- **Write at the narrowest scope where it is true**: a component's docs before a skill, a skill before `CLAUDE.md`.
- **One or two sentences per correction**, as a rule plus its reason. The incident goes in the commit message (`Origin: <incident>`) on a private repository, and in the private rationale for a public one; never in the skill.
- **A rule that has a code form does not also need a prose form.** If rung 1 or 2 now makes it impossible, delete the prose that warned about it.
- **Run its cases before it lands.** When the skill or agent you are editing has eval cases, run them (or the cheap ones) before landing and record the run in the host's exam registry; when it has none, the edit still lands and the registry shows the gap. A write-back that creates a skill or an agent, or changes what one teaches, follows the host's change checklist for them (in an equerry host: the `equerry-agentops` skill), because a rule nobody examined is the kind most likely to be wrong for the next context.
- **Retire.** The host's weekly run (the periodic look that also expires held rules, §6) runs `python3 ~/.claude/hooks/fix_at_source.py retire` and shows its list where it shows the digest, never in a public tracker (the list carries each rule's origin). It lists the write-backs older than `retire_days` that it can see: the digest's rows (rules landed without the principal) and the `Origin:` commits on the default branch of the checkouts named by `retire_repos` (or `--repo`), a commit that lands a digest row counting once. A commit is matched to its digest row only when it is a squash landing (its subject is the rule's, or ends in the row's pull request number), in the same repository (any case; an ssh host alias counts when `ssh -G` resolves it to `github.com` or `ssh.github.com`); each row takes at most one commit, the closest in time. A pull request landed by a merge commit is listed twice. A rule the principal stated on a public repository is in neither, so the host looks at those itself. Each row carries `triggers_since`, the triggers a write-back can resolve (fix commits, prompts not rated weak) that the event log has seen since, in every folder: the log does not tie a trigger to a rule, so this is context for the whole setup, not evidence about that rule. The command only reads; a person decides each deletion.

## 6. An inferred rule: review, digest, expiry

A behavioural rule you inferred never waits on the principal in limbo.

1. **Review it independently.** Two readers who did not write it: the principal model (setting `principal_model`, e.g. a skill or agent that predicts the principal's view from their record) in verdict mode, and the adversary (setting `adversary`, default the `contradictor` agent), briefed to refute it.
2. **Land it** when both agree and it touches none of the consent classes in `always_hold` (default: secrets and accounts, permissions, spend, publishing, messaging a person). Then log it: `python3 ~/.claude/hooks/fix_at_source.py digest add --repo <owner/repo> --pr <url> --rule "<one line>" --origin "<one line>" --why "<one line>" --revert "<command or link>" --reviewer <name> --reviewer <name>`. The digest (setting `digest`) is append-only JSON lines in the principal's private data; the principal's brief or desk shows it ("landed on your behalf"), and `digest list --days 7` prints the week.
3. **Hold it** otherwise: open the PR without merging, add the label `held_label` (default `write-back:held`; create it first if the repo lacks it: `gh label create write-back:held -R <owner/repo> || true`), and give its body a line `Held: <the reviewers' disagreement, or the class it touches>`. **With no principal model** (`principal_model` unset), every inferred rule is held: nothing else predicts the principal's view.
4. **Expiry.** A held rule waits at most `hold_days` (default 7). The job that expires it is the host's periodic look (a weekly desk or brief run, or any session asked to clear it): `python3 ~/.claude/hooks/fix_at_source.py held` lists held PRs older than that. For each, dispatch an independent decider (a fresh session that did not write it) to land or close it, log a landing with `--decided-by expiry`, and tell the principal in the next brief. Expiry never lands a rule that touches an `always_hold` class, nor any rule when `principal_model` is unset (nothing predicted the principal's view): the decider closes it, with its reason, or leaves it on the principal's desk.

Record the outcome in the footer's Write-back line: `landed, digest row added`, or `held: <PR link>`.

## Examples across domains

- **Frontend.** Tooltips stuck open after a tap on a tablet: the origin was a pattern (hover opened on `mouseenter`, which touch browsers synthesise). Fixed in the app and written back as a press-and-touch rule in the frontend skill.
- **Backend / packaging.** A generated CI file is wrong in one repo: fix the generator's template and add a test there, not only the repo's copy.
- **Apps / deploy.** A deploy deleted runtime data: the origin is the deploy script's sync rule, and the rule belongs in the skill that owns app data, not in one app.
- **Docs.** A session hard-wrapped Markdown although a global rule forbids it: the rule exists, so the write-back is a rung up (a check), not a louder sentence.
