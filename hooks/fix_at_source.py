#!/usr/bin/env python3
"""Fix at the source: a Claude Code hook that makes corrections and bug fixes travel upstream.

When the principal corrects an agent, or a bug gets fixed, the agent should not only fix
this instance but name where the behaviour came from (a skill, a template, a shared
component, a doctrine) and fix *that*, so the next session does not need the same
correction. Claude Code's auto-memory saves corrections into the current project's memory
folder, which no session in another directory loads. This hook is the trigger; the
procedure is the ``fix-at-source`` skill, and the standing rule is the CLAUDE.md block in
``templates/claude-md/fix-at-source.md``.

One script, three registrations (``hooks/registrations.json``, in ``settings.json``):

``UserPromptSubmit``
    If the prompt reads as a correction or a standing instruction ("remember to",
    "from now on", "root cause", "at the source", "I already told you" ...), inject one
    line pointing at the skill and asking for a ``Write-back:`` line in the reply.
``PostToolUse`` on ``Bash``
    If the command was a ``git commit`` whose message starts with fix / bugfix / hotfix, and
    its output shows it was made (git's ``[branch sha]`` line, or, for ``git commit -q``,
    which prints nothing when it succeeds, no sign of a failure), log the trigger and inject
    one line asking for the fix's origin (the line once per session). A command only counts
    as a commit where a command starts, outside quotes. In a compound command the output of
    the other commands is read too, so a ``fatal:`` from a later ``git push`` hides a quiet
    commit (the Stop check still sees it), and one that failed behind ``2>/dev/null || true``
    counts as made.
``Stop``
    Read the transcript since the last compaction. If a trigger (a strong correction
    typed by the human, or a fix commit, unless its call never ran) came after the last
    ``Write-back:`` line the agent wrote, block the stop once, with the reason. Never twice for the same trigger,
    never while ``stop_hook_active`` (so it cannot loop), never in a headless session
    (``claude -p``, spawned workers: an extra turn would replace the caller's result).
    The turn's final reply can reach the transcript after Stop fires, so the event's
    ``last_assistant_message`` counts too, and without that field the scan is retried
    once after a second. Task notifications, peer messages, subagent hand-backs and
    compaction summaries are not the human typing.

A helper run does nothing at all, logs included: one with ``CROWSNEST_QUIET_HOOKS=1`` (the
``claude -p`` runs crowsnest and other tools start for themselves, which quote a session's
prompts), or a headless run (``claude -p``) working under the system temp folder outside any
git checkout. An interactive session that moved into a scratch folder is not one.

The same file is a small command line for the rest of the mechanism (``--help``):
``settings`` prints the resolved settings (where the digest is, who reviews),
``digest add`` / ``digest list`` write and read the "landed on your behalf" digest,
``held`` lists held write-back pull requests older than ``hold_days``, for the job that
expires them, and ``retire`` lists the write-backs older than ``retire_days`` with what the
event log says about triggers since, for the weekly look that retires rules. Every one of
them but ``digest add`` only reads; none deletes anything.

Settings: one JSON file, ``$FIX_AT_SOURCE_SETTINGS`` or ``~/.claude/fix-at-source.json``.
Every key is optional; a missing file means the defaults in ``DEFAULTS``. The keys are
documented in the skill's ``references/settings.md``.

The event log (setting ``event_log``; ``$FIX_AT_SOURCE_LOG`` overrides it) is the hook's
documented output for readers such as a weekly look. One JSON line per event, metadata
only, never prompt text: ``{"v": 2, "ts", "session", "cwd", "event"}``, where ``ts`` is UTC with
a ``Z`` (in lines with ``"v": 1``, the local time of the machine, with no zone) and ``event`` is
``trigger-prompt``, ``trigger-fix-commit``, ``stop-block`` or ``writeback-seen`` (logged
at a stop for the latest resolved trigger). A ``writeback-seen`` also carries ``none``: ``true``
when every ``Write-back:`` line after that trigger, so far, starts with "none". A ``trigger-prompt`` also carries
``opens``: ``true`` when nothing in its session was answered before it, so that it is mostly a task and
not a correction of earlier work (left out when the transcript cannot be read). It also carries ``strength``:
``strong`` (a correction's phrasing, which arms the Stop check when the transcript shows the
human typed it) or ``weak`` (a standing-instruction phrasing, which only injects the line and
never arms it), and ``armed``, ``true`` or ``false``: whether a prompt of that strength arms
the check (not whether this turn will be stopped: see below). Count triggers by it, so that a
strength added later is read right. Events logged before a field have none. "Corrections
written back" is read as ``writeback-seen`` over the triggers that can be resolved (fix
commits and prompts with ``armed`` true). It is an approximation that errs low: one ``Write-back:`` line resolves every
trigger before it but is logged once, every fix commit is logged, a strong prompt the
transcript does not show as typed by the human (a slash command's arguments, a scheduled
turn) or one in a headless session is counted but never stops a turn, and a window can
split a trigger from its write-back.

The digest (setting ``digest``) is append-only JSON lines, one per rule landed without
the principal: ``{"v": 1, "at", "repo", "pr", "rule", "origin", "why", "revert",
"reviewers", "decided_by"}``, ``decided_by`` being ``review`` or ``expiry``.

Stdlib only and Python 3.9-compatible. As a hook it never fails a tool call or a stop on
its own error: any exception exits 0 silently.

Run the tests with ``python3 hooks/test_fix_at_source.py``.
"""

import argparse
import json
import os
import bisect
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

LOG_SCHEMA_VERSION = 2
#: The ``strength`` of a prompt that arms the Stop check; any other only injects the line.
ARMING_STRENGTH = "strong"
DIGEST_SCHEMA_VERSION = 1
#: How the event log and the digest write a time: UTC, to the second.
_UTC_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
SETTINGS_ENV = "FIX_AT_SOURCE_SETTINGS"
SETTINGS_FILE = "~/.claude/fix-at-source.json"
# Every setting, with the default that holds when the host has no principal model and no
# private companion repositories. The meaning of each key: references/settings.md.
DEFAULTS = {
    "skill": "~/.claude/skills/fix-at-source/SKILL.md",
    "event_log": "~/.local/state/fix-at-source/events.jsonl",
    "digest": "~/.local/share/equerry/verdicts/landed.jsonl",
    "private_rationale": [],
    "principal_model": None,
    "adversary": "contradictor",
    "always_hold": ["secret_or_account_change", "grant_permission", "spend", "publish", "message_person"],
    "hold_days": 7,
    "retire_days": 90,
    "retire_repos": [],  # local checkouts whose ``Origin:`` commits ``retire`` also lists
    "held_label": "write-back:held",
    "held_author": "@me",  # "" searches every author the label reaches
    "recall_rules": None,
    "host_notes": None,
}
DIGEST_FIELDS = ("repo", "pr", "rule", "origin", "why", "revert")
#: Settings that are a file's path and have one by default: an empty string is no path (#137).
_PATH_KEYS = ("skill", "event_log", "digest")


def settings_path():
    """The settings file this host reads (it need not exist)."""
    return Path(os.path.expanduser(os.environ.get(SETTINGS_ENV) or SETTINGS_FILE))


def load_settings(path=None):
    """``DEFAULTS`` overlaid with the settings file; the defaults alone if it is missing or bad."""
    out = dict(DEFAULTS)
    try:
        data = json.loads(Path(path or settings_path()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return out
    if isinstance(data, dict):
        out.update({k: v for k, v in data.items() if not k.startswith("_") and _valid(k, v)})
    return out


def _valid(key, value):
    """A value of the default's kind (a path or name may be null only where the default is)."""
    default = DEFAULTS.get(key)
    if key not in DEFAULTS:
        return True  # unknown keys are kept, and reported by the ``settings`` command
    if key in _PATH_KEYS and isinstance(value, str) and (not value.strip() or "\0" in value):
        return False
    if default is None:
        return value is None or isinstance(value, str)
    if isinstance(default, bool) or isinstance(value, bool):
        return type(value) is type(default)
    return isinstance(value, type(default)) and (not isinstance(value, int) or value > 0)


def invalid_settings(path=None):
    """Keys of the settings file whose value was ignored for being of the wrong kind."""
    try:
        data = json.loads(Path(path or settings_path()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, dict):
        return []
    return sorted(k for k, v in data.items() if not k.startswith("_") and not _valid(k, v))


def _expand(p):
    return Path(os.path.expanduser(str(p))) if p else None


# The declaration: a line that starts with `Write-back:`, outside code fences. Bold or
# italic markers and blockquote prefixes are allowed, so the reply footer's
# `> **Write-back:** ...` counts as well as a plain `Write-back: ...`.
MARKER = re.compile(r"(?m)^[ \t]*(?:>[ \t]*)*[*_]{0,3}Write-back[*_]{0,3}:")
# What such a line starts with when nothing was written back: `none: <why>`.
_NONE = re.compile(r"[*_]{0,3}[ \t]*[*_`]{0,3}none(?!_*[^\W_])", re.I)
FENCE = re.compile(r"```.*?(?:```|\Z)", re.S)
# Set to "1" on a ``claude -p`` run a tool starts for itself: the hook then does nothing.
# crowsnest's variable (its own hooks read it the same way), which other fleet tools set too.
QUIET_ENV = "CROWSNEST_QUIET_HOOKS"
STATE_DIR = Path(
    os.environ.get("FIX_AT_SOURCE_STATE_DIR") or Path(tempfile.gettempdir()) / "fix-at-source"
)

# What a correction or standing instruction sounds like. Precision matters more than recall.
# STRONG phrasings are about recurrence or origin; they inject and arm the Stop check. WEAK
# ones are as often plain task instructions ("remember to read the docs", "you keep going"),
# so they only inject.
STRONG = re.compile(
    r"""(?ix)
    \broot[\s-]?caus |
    \bat\s+(?:its|it'?s|the)\s+(?:source|origin)\b |
    \b(?:the\s+)?origin\s+of\s+(?:it|this|that|the\s+(?:problem|bug|issue|error))\b |
    \b(?:doesn'?t|does\s+not|won'?t|will\s+not|can'?t|cannot|never)\s+(?:happen\s+again|recur|reproduce|come\s+back)\b |
    \bfrom\s+now\s+on\b |
    \bI\s+(?:already\s+|just\s+)?told\s+you\b |
    \bas\s+I\s+(?:said|mentioned|told\s+you)\b |
    \b(?:I\s+keep|I'?ve\s+had\s+to|I\s+have\s+to|so\s+I\s+don'?t\s+have\s+to)\s+(?:repeat|say|tell|ask|remind)\w* |
    \b(?:don'?t|do\s+not|never)\s+(?:ever\s+)?(?:do\s+(?:that|this)\s+)?again\b |
    \b(?:I'?ve|I\s+have)\s+(?:already\s+)?(?:repeated|said|told\s+you)\s+this\b | \brepeated\s+this\s+many\s+times\b |
    \bI\s+keep\s+on\b | \bonce\s+again\b | \brecurring\s+(?:problem|issue|bug|theme)\b |
    \b(?:didn'?t|did\s+not|doesn'?t|does\s+not)\s+pick\s+up\s+on\b |
    \b(?:update|inform|tell|teach|fix)\s+the\s+[\w-]+[\s-]skills?\b |
    \bmaking\s+its\s+way\s+to\s+the\s+agent
    """
)
WEAK = re.compile(
    r"""(?ix)
    \bremember\s+to\b | \bnext\s+time\b | \bgoing\s+forward\b | \bas\s+always\b |
    \b(?:every|each)\s+time\s+(?:you|we)\b | \byou\s+(?:always|never|keep)\s+\w+ |
    \bhow\s+many\s+times\b | \bfrom\s+(?:its|the)\s+source\b | \bI\s+(?:just\s+)?asked\s+you\b |
    \bstop\s+(?:doing|using|adding|writing|putting|asking|leaving|making)\b
    """
)
# Where a commit message's first line starts: -m / -am / --message, or the first line of a
# heredoc (`-F - <<'EOF'` or `-m "$(cat <<'EOF'`). Body lines never count.
MESSAGE_START = re.compile(
    r"""(?:\s-[a-zA-Z]*m\s*|\s--message[=\s]\s*)(?:["']?\$\(cat\s+)?|<<-?\s*\\?["']?[A-Za-z_][\w.-]*["']?[^\n]*\n"""
)
# Where MESSAGE_START can begin: searched only inside a call's own arguments.
_MESSAGE_CANDIDATE = re.compile(r"\s-[a-zA-Z]*m|\s--message[=\s]|<<")
_HEREDOC_NEXT = re.compile(r"\s*<<")  # -m "$(cat <<'EOF'": the subject is the heredoc's first line
_SEG_LOOKAHEAD = 64  # ends scanned for a command start's own segment end
FIX_SUBJECT = re.compile(r"""(?i)\s*["']?\s*(?:(?:bug|hot)?fix(?:es|ed)?\b(?!-))""")
# A git commit from its ``git`` on: read only where that ends the first word of a command, a path
# or not (:func:`_calls_in`). The options are counted so that hostile input stays cheap.
COMMIT_CALL = re.compile(r"git(?:\s+(?:-[cC]\s+\S+|--[\w-]+(?:=\S+)?)){0,100}\s+commit\b")
_BLANK = re.compile(r"\s|\Z")
# What :func:`_lex` can read in two ways.
_TWO_READINGS = re.compile(r"\$\(\(|\$\{[\s|]")
_COMMAND_BRACE = re.compile(r"\$\{[\s|]")  # the second of them: ${ command; }
# What stands before the ``}`` that closes a ``{`` or a ``${ ``: anywhere else a ``}`` is an argument.
_BEFORE_CLOSE = re.compile(r"(?:[;&\n(){}]|(?<![\w-])(?:fi|done|esac))[ \t]*\Z")
# What stands before a ``{`` that opens a group, besides the start of a command: ``f() {``, ``if {``.
_BEFORE_OPEN = re.compile(r"(?:\)|(?<![\w-])(?:if|while|until|elif|coproc|function[ \t]+[\w-]+))[ \t]*\Z")
_BLANKS_BEFORE_BRACE = 200  # how far back either is looked for
# What may stand between where a command starts and its program: assignments (X=1) and
# wrappers or keywords (env, nice -n 10, time, command, sudo, then, do, else, {, !).
_PREFIXES = re.compile(
    r"(?:(?:\w+=(?:\$\([^()\n]*\)|[^\s;&|()<>])*|env|nice(?:\s+-n\s*-?\d+)?|time|command|sudo|then|do|else|\{|!)\s+){0,100}"
)
COMMITTED = re.compile(r"(?m)^\[[^\]\n]+ [0-9a-f]{7,}\]")  # git's "[branch abc1234] subject"
# What git prints when a commit did not happen. ``git commit -q`` prints nothing at all when it
# succeeds, so a quiet commit is judged by the absence of these.
NOT_COMMITTED = re.compile(
    r"(?im)^(?:nothing to commit|nothing added to commit|no changes added to commit|"
    r"fatal:|error:|aborting commit)|(?<!\.)\.{3,}\s*Failed\s*$"  # the last: a pre-commit hook's verdict
)
# How the transcript words a Bash call that never ran: refused by a hook, by the permission
# system or by the tool itself. Only wordings known to mean that: a call that was cancelled, or
# ended in an error not listed here, may have been running.
_NEVER_RAN = re.compile(
    r"(?:Error: )?(?:PreToolUse:|Permission |<tool_use_error>\s*(?:Blocked|InputValidationError)\b)"
)
# A quiet flag among a commit's own arguments (-q, --quiet, -qam), quoted text blanked out.
QUIET_FLAG = re.compile(r"(?:^|\s)(?:--quiet|-[a-zA-Z]*q[a-zA-Z]*)(?=[\s\"']|$)")

# The reply footer: a rule, then the Write-back and Recap lines as one blockquote.
FOOTER = (
    "\n---\n\n> **Write-back:** <what, where, links>   (or: none: <why>)\n>\n"
    "> **Recap:** <one or two sentences; what waits on the principal>"
)


def messages(skill):
    """The three lines the hook speaks, naming the skill at ``skill``."""
    return {
        "prompt": (
            "[fix-at-source] This message reads as a correction or a standing instruction. Apply it "
            "here, then name where the behaviour came from (this code's own mistake, or a skill, "
            "template, shared component or doctrine it inherited) and write it back to that source, "
            "or file an issue in its repo: " + skill + ". End your reply with the footer:\n" + FOOTER + "\n"
            "This project's auto-memory alone is not a write-back: no session outside this "
            "directory loads it."
        ),
        "commit": (
            "[fix-at-source] You committed a fix. Name its origin in one line: this repo's own "
            "mistake, or something inherited (a skill, a template, a shared component, a doctrine). "
            "If inherited, fix it there or file an issue in its repo (" + skill + "), and end your "
            "reply with the footer:\n" + FOOTER
        ),
        "stop": (
            "[fix-at-source] This session received a correction or committed a fix after your last "
            "`Write-back:` line. Before stopping, name the origin and write it back (" + skill + "), "
            "then end with the footer (`none: <why>` if it was a local mistake or not a "
            "correction):\n" + FOOTER
        ),
    }


_DEFAULT_MESSAGES = messages(DEFAULTS["skill"])
PROMPT_LINE = _DEFAULT_MESSAGES["prompt"]
COMMIT_LINE = _DEFAULT_MESSAGES["commit"]
STOP_REASON = _DEFAULT_MESSAGES["stop"]


def is_correction(prompt, *, strong_only=False):
    """Does the prompt read as a correction (strong) or a standing instruction (weak)?"""
    if not prompt:
        return False
    return bool(STRONG.search(prompt)) or (not strong_only and bool(WEAK.search(prompt)))


_HEREDOC = re.compile(r"""<<(-?)\s*\\?(["']?)([A-Za-z_][\w.-]*)\2""")


# A ``case`` or ``esac`` where a command starts, on that line (after "then", "do" and the like).
_CASE_WORD = re.compile(r"(?:(?:then|do|else|\{|!)[ \t]+)*(case|esac)(?![\w=-])")


# Characters that :func:`_lex` only steps over, outside and inside "...": taken in one go.
_PLAIN = re.compile(r"""[^\\'"$#<>\n;&|(){}]+""")
_PLAIN_QUOTED = re.compile(r"""[^\\"$\n]+""")


def _lex(command, *, as_shell=False, in_quotes=False):
    """``(plain, starts, ends)`` of a shell command line, in one left-to-right pass.

    ``plain`` is ``command`` with every quoted character (the quotes too), comment and
    heredoc body replaced by a NUL, same length. ``starts`` are ``(position, depth)`` where a
    command begins outside quotes: the start, and after ``&&``, ``||``, ``;``, ``|``, ``&``,
    a newline (not a ``\\`` continuation), ``(`` or ``$(`` (also inside ``"..."``). ``ends``
    are ``(position, depth)`` of those separators (``(`` and ``$(`` aside) and of ``)``,
    which end the arguments of a command at that depth or deeper. The depth counts the
    open ``(``, ``$(`` and ``"..."`` around a position, so a ``;`` inside a ``$( )`` in a
    commit's message does not end the commit's arguments. A ``case`` pattern's ``)`` closes
    nothing and begins a command, and nothing in ``${...}`` is a comment or a separator.
    ``$((`` opens arithmetic, but also ``$( (a) && b )`` written without blanks, and ``${`` and a
    blank or ``|`` a command in bash 5.3: ``as_shell`` reads both as shell, and ``in_quotes``
    reads ``"${ command; }"`` as a command, up to its ``}``. Not a
    full shell grammar (backquotes, for one, are not modelled): enough to tell a command from
    a mention of one.
    """
    n, out, starts, ends = len(command), list(command), [], []
    # Each frame: its kind ("n" plain shell, '"' a double-quoted string, "{" a ${...}, "b" the shell in
    # a quoted ${ command; }), its open parens, and the open parens at each ``case`` still open in it.
    # A "b" has a fourth: its open { groups.
    frames = [["n", 0, []]]
    pending = []  # heredoc delimiters seen on this line: (delimiter, strip leading tabs)
    depth = 0
    i = 0

    def start_at(j):
        while j < n and command[j] in " \t":
            j += 1
        starts.append((j, depth))
        word, frame = _CASE_WORD.match(command, j), frames[-1]
        if word and word.group(1) == "case":
            frame[2].append(frame[1])
        elif word and frame[2]:
            frame[2].pop()

    def past_quote(j):  # j at a quote: the position after the quote that closes it
        quote, j = command[j], j + 1
        while j < n and command[j] != quote:
            j += 2 if command[j] == "\\" and quote == '"' else 1
        return j + 1

    def past_arithmetic(j):  # j at "$((": the position after its "))"; its << is a shift
        j, parens = j + 3, 2
        while j < n and parens:
            if command[j] in "'\"":
                j = past_quote(j)
                continue
            parens += {"(": 1, ")": -1}.get(command[j], 0)
            j += 2 if command[j] == "\\" else 1
        return min(j, n)

    start_at(0)
    while i < n:
        c, kind = command[i], frames[-1][0]
        run = (_PLAIN_QUOTED if kind == '"' else _PLAIN).match(command, i)
        if run:
            if kind == '"':
                out[i:run.end()] = "\0" * (run.end() - i)
            i = run.end()
            continue
        if kind == '"':
            if c == "\\":
                out[i:i + 2] = "\0" * len(command[i:i + 2])
                i += 2
            elif c == '"':
                out[i] = "\0"
                frames.pop()
                depth -= 1
                i += 1
            elif not as_shell and command.startswith("$((", i):
                j = past_arithmetic(i)
                out[i:j] = "\0" * (j - i)
                i = j
            elif command.startswith("$(", i):
                frames.append(["n", 0, []])
                depth += 1
                start_at(i + 2)
                i += 2
            elif in_quotes and _COMMAND_BRACE.match(command, i):
                frames.append(["b", 0, [], 0])
                depth += 1
                i += 2  # a "|" there starts the command itself
                start_at(i)
            else:
                if c != "\n":
                    out[i] = "\0"
                i += 1
            continue
        if c == "\\":
            i += 2
        elif c == "'" or command.startswith("$'", i):
            j = i + (2 if c == "$" else 1)
            while j < n and command[j] != "'":
                j += 2 if (c == "$" and command[j] == "\\") else 1
            out[i:j + 1] = "\0" * len(command[i:j + 1])
            i = j + 1
        elif c == '"':
            out[i] = "\0"
            frames.append(['"', 0, []])
            depth += 1
            i += 1
        elif as_shell and kind in "nb" and _COMMAND_BRACE.match(command, i):
            if kind == "b":
                frames[-1][3] += 1  # its } does not close the quoted one
            i += 2
            start_at(i)
        elif kind == "b" and c == "{" and (starts[-1][0] == i or _BEFORE_OPEN.search(
                command[max(0, i - _BLANKS_BEFORE_BRACE):i])):
            frames[-1][3] += 1
            i += 1
        elif kind == "b" and c == "}" and _BEFORE_CLOSE.search(
                command[max(0, i - _BLANKS_BEFORE_BRACE):i]):
            if frames[-1][3]:
                frames[-1][3] -= 1
            else:
                ends.append((i, depth))
                frames.pop()
                depth -= 1
            i += 1
        elif command.startswith("${", i):
            frames.append(["{", 0, []])
            i += 2
        elif kind == "{":  # a ${...}: only its end, quotes and $( ) mean anything
            if c == "}":
                frames.pop()
                i += 1
            elif not as_shell and command.startswith("$((", i):
                i = past_arithmetic(i)
            elif command.startswith("$(", i):
                frames.append(["n", 0, []])
                depth += 1
                start_at(i + 2)
                i += 2
            else:
                i += 1
        elif c == "#" and (i == 0 or command[i - 1] in " \t\n;&|("):
            j = command.find("\n", i)
            j = n if j < 0 else j
            out[i:j] = "\0" * (j - i)
            i = j
        elif not as_shell and command.startswith("$((", i):  # arithmetic: its << is a shift, its ( ) no command
            i = past_arithmetic(i)
        elif command.startswith("<<<", i):
            i += 3  # a here-string, not a heredoc
        elif command.startswith("<<", i):
            m = _HEREDOC.match(command, i)
            if m:
                pending.append((m.group(3), m.group(1) == "-"))
                i = m.end()
            else:
                i += 2  # an arithmetic shift, $((1<<3)), among others
        elif c == "\n":
            ends.append((i, depth))
            i += 1
            for delim, tabs in pending:  # skip each heredoc's body, through its delimiter line
                while i < n:
                    j = command.find("\n", i)
                    j = n if j < 0 else j
                    line = command[i:j].rstrip("\r")
                    out[i:j] = "\0" * (j - i)
                    i = j + 1
                    if (line.lstrip("\t") if tabs else line) == delim:
                        break
            pending = []
            start_at(i)
        elif command.startswith(("&&", "||"), i):
            ends.append((i, depth))
            start_at(i + 2)
            i += 2
        elif c in ";|" or (c == "&" and command[i - 1:i] not in "<>" and command[i + 1:i + 2] != ">"):
            ends.append((i, depth))
            start_at(i + 1)
            i += 1
        elif command.startswith("$(", i) or c == "(":
            frames[-1][1] += 1
            depth += 1
            step = 2 if c == "$" else 1
            start_at(i + step)
            i += step
        elif c == ")":
            ends.append((i, depth))  # the depth inside: it ends what it closes
            cases = frames[-1][2]
            if cases and frames[-1][1] <= cases[-1]:
                start_at(i + 1)  # a case pattern's end: its commands begin
            elif frames[-1][1] > 0:
                frames[-1][1] -= 1
                depth -= 1
                if cases and frames[-1][1] == cases[-1]:
                    start_at(i + 1)  # the same, for a pattern written "(a)"
            elif len(frames) > 1 and kind != "b":
                frames.pop()  # the end of a $( ) inside a double-quoted string
                depth -= 1
            i += 1
        else:
            i += 1
    return "".join(out)[:n], starts, ends


def _fix_commit_calls(command):
    """``[options]`` for each ``git commit`` in ``command`` whose own message's first line
    says fix, where ``options`` is that call's arguments with quoted text blanked out.

    A call counts only where a command starts (after optional ``X=1``, ``env``, ``nice``,
    ``then`` and the like), outside quotes, comments and heredoc bodies, as :func:`_lex`
    reads them: ``echo "git commit -m 'fix: x'"``, ``rg 'git commit -q -m "fix' .`` and a
    heredoc that shows a commit mention one without making one. Its subject is its own first
    message (the heredoc's first line for ``-m "$(cat <<'EOF'"``); a later ``-m`` is a body
    paragraph. What the shell can take in several ways is read each way, and any of them counts: a
    wrong reading of a ``<<`` or a quote there would hide the rest of the command.
    """
    command = command or ""
    if "commit" not in command:
        return []
    readings = [{}]
    if _TWO_READINGS.search(command):
        readings.append({"as_shell": True})
    if _COMMAND_BRACE.search(command):
        readings.append({"as_shell": True, "in_quotes": True})
        if "$((" in command:
            readings.append({"in_quotes": True})
    return next(filter(None, (_calls_in(command, **reading) for reading in readings)), [])


def _calls_in(command, **reading):
    """:func:`_fix_commit_calls` in one reading of ``command`` (:func:`_lex`)."""
    plain, starts, ends = _lex(command, **reading)
    word_from = word_end = -1  # the last blank looked for: many starts can share one long word
    end_positions = [pos for pos, _ in ends]
    calls = []  # (match, depth), in order
    last_git = command.rfind("git")
    for at, depth in starts:
        if at > last_git:
            break  # the starts are in order: no later one reaches a git
        if plain[at] == "\0":
            continue
        k0 = bisect.bisect_right(end_positions, at)
        seg_end = len(command)  # never past its segment: the first end at its depth or shallower
        for k in range(k0, min(len(ends), k0 + _SEG_LOOKAHEAD)):
            if ends[k][1] <= depth:
                seg_end = ends[k][0]
                break
        else:
            if k0 + _SEG_LOOKAHEAD < len(ends):
                seg_end = ends[k0][0]  # too deep a nest to follow: the next end
        word = _PREFIXES.match(command, at, seg_end).end()
        if not word_from <= word <= word_end:
            word_from, word_end = word, _BLANK.search(command, word).start()
        git = word_end - 3
        call = (git == word or (git > word and command[git - 1] == "/")) and COMMIT_CALL.match(command, git, seg_end)
        if call:
            calls.append((call, depth))
    if not calls:
        return []
    # Each call's arguments end at the first end, after it, at its own depth or shallower: one
    # sweep, with the calls still open on a stack.
    span_ends, stack, ci = [len(command)] * len(calls), [], 0
    for pos, d in ends:
        while ci < len(calls) and calls[ci][0].end() <= pos:
            stack.append(ci)
            ci += 1
        while stack and calls[stack[-1]][1] >= d:
            span_ends[stack.pop()] = pos
    # Where a message starts, found once over the whole command (a heredoc opener's match ends
    # at its own newline, so no call's bounds would cut one short). A "<<" or "-m" inside quotes
    # is text: c.end() - 1 is the option's or the operator's last character.
    found = [ms for ms in (MESSAGE_START.match(command, c.start())
                           for c in _MESSAGE_CANDIDATE.finditer(command)
                           if plain[c.end() - 1] != "\0") if ms]
    found_at = [ms.start() for ms in found]
    out = {}  # by where its git is: of two starts that reach it (x="${ git ...), the later and nearer one counts
    for (call, _), span_end in zip(calls, span_ends):
        k = bisect.bisect_left(found_at, call.end())
        messages = [ms for ms in found[k:k + 2] if ms.start() < span_end]
        if not messages:
            continue
        heredoc_subject = len(messages) > 1 and _HEREDOC_NEXT.match(command, messages[0].end())
        if not FIX_SUBJECT.match(command, messages[1 if heredoc_subject else 0].end()):
            continue
        options = plain[call.end():span_end].replace("\0", " ")
        if call.start() in out and options.count("`") % 2:
            continue  # the nearer one ends inside a `...`, which is not read: the arguments go on
        out[call.start()] = options
    return list(out.values())


def is_fix_commit(command):
    """Is this shell command a ``git commit`` whose message's first line says fix?"""
    return bool(_fix_commit_calls(command))


def has_marker(text):
    """Does assistant text declare a write-back (a ``Write-back:`` line outside code fences)?"""
    return bool(MARKER.search(FENCE.sub("", text or "")))


def _says_none(text):
    """Do all ``Write-back:`` lines of assistant text say "none" (true too when it has no such line)?"""
    text = FENCE.sub("", text or "")
    return all(_NONE.match(text, m.end()) for m in MARKER.finditer(text))


def _user_text(message):
    """The human's typed text in a transcript user entry, or '' for tool results and meta."""
    content = (message or {}).get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
            return ""
        return "\n".join(
            str(b.get("text") or "") for b in content if isinstance(b, dict) and b.get("type") == "text"
        )
    return ""


# Tags the harness wraps around text the human did not type (one list builds both patterns).
_INJECTED_TAGS = (
    r"system-reminder|task-notification|cross-session-message|agent-message|"
    r"command-[\w-]+|local-command-[\w-]+"
)
_WRAPPED = re.compile(rf"<({_INJECTED_TAGS})\b(?:\"[^\"]*\"|[^>\"])*>.*?</\1>", re.S)
_NOTIFICATION_START = re.compile(r"\s*\[SYSTEM NOTIFICATION")  # no closing tag, so the whole turn goes
_QUOTED_LINE = re.compile(r"^[ \t]*>.*$", re.M)
# A fence closed on its own line: a stray ``` in a sentence must not hide what follows it.
_CLOSED_FENCE = re.compile(r"^[ \t]*(```|~~~).*?^[ \t]*\1[ \t]*$", re.M | re.S)


def _typed_text(prompt):
    """The part of a prompt the human typed now: '' for a notification turn.

    A system reminder, a relayed subagent report, a quoted past message or a code fence may
    contain correction-shaped words; none of them is a correction by the human now.
    """
    if _NOTIFICATION_START.match(prompt or ""):
        return ""
    return _QUOTED_LINE.sub("", _CLOSED_FENCE.sub("", _WRAPPED.sub("", prompt or "")))


def _typed_by_human(entry):
    """A user entry the human typed: not meta, not a compaction summary, not a notification."""
    if entry.get("isMeta") or entry.get("isCompactSummary") or entry.get("isSidechain"):
        return False
    return entry.get("turnOrigin") in (None, "human")


# What reading a transcript entry, or a block, of a shape not known raises.
_ODD_SHAPE = (ValueError, TypeError, AttributeError, LookupError, RecursionError)


def scan(transcript_path):
    """Read the transcript since its last compaction.

    Returns ``{"pending", "resolved", "none", "headless"}``: the uuid of the latest trigger not
    followed by a ``Write-back:`` line (or None), the uuid of the latest trigger that was
    (or None), whether all such lines after that one say "none", and whether the session runs
    headless (``entrypoint`` ``sdk-*``). A trigger
    is a strong correction typed by the human, or a Bash call that reads as a ``git commit`` of a
    fix, unless its result says the call never ran (:func:`_never_ran`).
    """
    happened = []  # in order: (uuid of a trigger, its tool call's id or None), or for a marker whether it says none
    never_ran, ran = set(), set()  # ids of the tool calls whose result says so, or anything else
    headless = False

    def read_block(kind, block, uuid):
        if kind == "user" and block.get("type") == "tool_result":
            call = block.get("tool_use_id")
            if isinstance(call, str):
                (never_ran if _never_ran(block) else ran).add(call)
        elif kind == "assistant" and block.get("type") == "text":
            text = str(block.get("text") or "")
            if has_marker(text):
                happened.append(_says_none(text))
        elif kind == "assistant" and block.get("type") == "tool_use" and block.get("name") == "Bash":
            if is_fix_commit((block.get("input") or {}).get("command", "")):
                call = block.get("id") if isinstance(block.get("id"), str) else None
                happened.append((str(uuid or "commit"), call))

    try:
        with open(transcript_path, encoding="utf-8", errors="replace") as f:
            for line in f:
                if '"compact_boundary"' in line:
                    happened.clear()
                    continue
                if '"entrypoint":"sdk' in line or '"entrypoint": "sdk' in line:
                    headless = True
                if not ('"user"' in line or "Write-back" in line or "commit" in line):
                    continue  # cheap prefilter before json parsing
                try:
                    entry = json.loads(line)
                    kind, msg, uuid = entry.get("type"), entry.get("message") or {}, entry.get("uuid")
                    blocks = msg.get("content")
                    for block in blocks if isinstance(blocks, list) else []:
                        try:
                            read_block(kind, block, uuid)
                        except _ODD_SHAPE:
                            continue  # nor one block the blocks beside it
                    if kind == "user" and _typed_by_human(entry) and is_correction(
                            _typed_text(_user_text(msg)), strong_only=True):
                        happened.append((str(uuid or "prompt"), None))
                except _ODD_SHAPE:
                    continue  # one entry of a shape not known never turns the check off
    except OSError:
        pass
    pending = resolved = None
    none = True
    for event in happened:
        if isinstance(event, bool):
            if pending:
                resolved, pending, none = pending, None, True
            none = none and event
        elif event[1] not in never_ran or event[1] in ran:
            pending = event[0]
    return {"pending": pending, "resolved": resolved, "none": none, "headless": headless}


def _opens_session(transcript_path):
    """Has the model answered nothing yet in this session, compactions and subagents aside? None when the
    transcript cannot be read. It is read up to the first answer only, so the prompt itself may be in it or not."""
    if not isinstance(transcript_path, str) or not transcript_path:
        return None
    try:
        if os.path.exists(transcript_path) and not os.path.isfile(transcript_path):
            return None  # a pipe would be waited for, and a prompt never waits
        with open(transcript_path, encoding="utf-8", errors="replace") as f:
            for line in f:
                if '"assistant"' not in line:
                    continue
                try:
                    entry = json.loads(line)
                    if (entry.get("type") == "assistant" and not entry.get("isSidechain")
                            and not entry.get("isApiErrorMessage")
                            and entry["message"].get("model") != "<synthetic>"):  # written by the harness
                        return False
                except _ODD_SHAPE:
                    continue
    except FileNotFoundError:
        return True  # the first prompt can come before the file is made
    except (OSError, ValueError):
        return None
    return True


def pending_trigger(transcript_path):
    """The uuid of the latest trigger not followed by a ``Write-back:`` line, else None."""
    return scan(transcript_path)["pending"]


def _is_headless_env():
    return os.environ.get("CLAUDE_CODE_ENTRYPOINT", "").startswith("sdk")


def _in_git_checkout(path):
    return any((p / ".git").exists() for p in (path, *path.parents))


def _is_helper_run(event, *, temp_roots=None):
    """A helper run, not a session with a human in it: the hook stays out of it entirely.

    Either the run says so (``QUIET_ENV=1``, which crowsnest and other tools set on the
    ``claude -p`` runs they start for themselves), or it is headless and works in a folder
    under the system temp folder that is in no git checkout (a synthesiser's empty scratch
    folder). The principal's words such a run quotes are not a correction given to it, and
    nothing it says could write one back. An interactive session in its scratchpad is not a
    helper run: the event's ``cwd`` is where the session is now, not where it started.
    """
    if os.environ.get(QUIET_ENV) == "1":
        return True
    cwd = event.get("cwd")
    if not cwd or not _is_headless_env():
        return False
    try:
        path = Path(cwd).resolve()
        roots = {Path(r).resolve() for r in (temp_roots or _temp_roots())}
    except (OSError, RuntimeError):
        return False
    under_temp = any(path == r or r in path.parents for r in roots)
    return under_temp and not _in_git_checkout(path)


def _temp_roots():
    return [tempfile.gettempdir(), "/tmp", os.environ.get("TMPDIR") or tempfile.gettempdir()]


_KEY_LIMIT = 200  # characters of a key kept in its file's name: a file system takes 255 bytes


def _claim(event, key, *, state_dir):
    """Atomically mark ``key`` as done for this session; False if it already was."""
    sid = event.get("session_id")
    if not sid:
        return True
    d = Path(state_dir) / re.sub(r"[^\w-]", "_", str(sid))
    d.mkdir(parents=True, exist_ok=True)
    try:
        os.close(os.open(str(d / re.sub(r"[^\w-]", "_", key)[:_KEY_LIMIT]), os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        return True
    except FileExistsError:
        return False


def _log_file(settings):
    return Path(os.environ.get("FIX_AT_SOURCE_LOG") or _expand(settings["event_log"]))


def _append_line(path, line):
    """Append ``line`` to ``path``, on a line of its own when the last one was cut short."""
    with open(path, "ab+" if os.path.isfile(path) else "ab") as f:  # a pipe cannot be read back
        if f.seekable() and f.readable() and f.seek(0, os.SEEK_END):
            f.seek(-1, os.SEEK_END)
            line = line if f.read(1) == b"\n" else "\n" + line
        f.write((line + "\n").encode("utf-8"))


def log(event, name, *, log_file, fields=None):
    """Append one metadata line (schema in the module docstring); never content. ``fields``
    adds metadata keys an event carries beyond the common ones (``strength``); it never
    replaces a common one."""
    log_file = Path(log_file)
    try:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        _append_line(log_file, json.dumps(dict(fields or {}, **{
            "v": LOG_SCHEMA_VERSION,
            "ts": _now().strftime(_UTC_FORMAT),
            "session": event.get("session_id"),
            "cwd": event.get("cwd"),
            "event": name,
        })))
    except OSError:
        pass


def _quiet_commit(command, *, calls=None):
    """Is a fix commit in ``command`` quiet (``-q``, ``--quiet`` or ``-qam`` among its own
    arguments, outside its message) and not a dry run? The same call must be both: a quiet
    ``chore:`` commit beside a mention of a fix commit is not a quiet fix commit. ``calls``: the
    command's fix commits, when they are known."""
    return any(QUIET_FLAG.search(options) and "--dry-run" not in options
               for options in (_fix_commit_calls(command) if calls is None else calls))


def _commit_succeeded(event, *, calls=None):
    """Does the tool response show the commit was made? ``calls``: the command's fix commits, when they are known.

    git's ``[branch abc1234]`` line proves it. ``git commit -q`` prints nothing when it
    succeeds, so a quiet commit counts as made unless the output shows a failure; any other
    commit without that line (a command that only mentions one) does not count.
    """
    resp = event.get("tool_response")
    if not isinstance(resp, dict) or "stdout" not in resp:
        return True  # unknown shape: give the benefit of the doubt
    out = resp.get("stdout") or ""
    if COMMITTED.search(out):
        return True
    command = (event.get("tool_input") or {}).get("command", "")
    return _quiet_commit(command, calls=calls) and not NOT_COMMITTED.search(out + "\n" + (resp.get("stderr") or ""))


def _never_ran(block):
    """Does a transcript's ``tool_result`` block say its Bash call never ran?

    Stricter than :func:`_commit_succeeded`, which needs a sign of success before it speaks:
    this one disarms the Stop check. A failed call is no proof that no commit was made: its exit
    status can be a trap's, a pipe's or a second try's, and what it printed another command's.
    """
    text = block.get("content")
    if isinstance(text, list):
        text = "\n".join(str(b.get("text") or "") for b in text if isinstance(b, dict))
    return bool(block.get("is_error") and isinstance(text, str) and _NEVER_RAN.match(text))


def handle(event, *, settings=None, state_dir=STATE_DIR, log_file=None, settle_seconds=1.0):
    """The hook's JSON output for one event, or None for no output."""
    if _is_helper_run(event):
        return None
    settings = settings or load_settings()
    log_file = log_file or _log_file(settings)
    lines = messages(settings["skill"])
    name = event.get("hook_event_name")
    if name == "UserPromptSubmit":
        typed = _typed_text(event.get("prompt"))
        if is_correction(typed):
            strength = ARMING_STRENGTH if is_correction(typed, strong_only=True) else "weak"
            opens = _opens_session(event.get("transcript_path"))
            log(event, "trigger-prompt", log_file=log_file,
                fields=dict({"strength": strength, "armed": strength == ARMING_STRENGTH},
                            **({} if opens is None else {"opens": opens})))
            return {"hookSpecificOutput": {"hookEventName": name, "additionalContext": lines["prompt"]}}
    elif name == "PostToolUse" and event.get("tool_name") == "Bash":
        calls = _fix_commit_calls((event.get("tool_input") or {}).get("command", ""))  # read once per event
        if calls and _commit_succeeded(event, calls=calls):
            log(event, "trigger-fix-commit", log_file=log_file)
            if _claim(event, "commit-line", state_dir=state_dir):
                return {
                    "suppressOutput": True,
                    "hookSpecificOutput": {"hookEventName": name, "additionalContext": lines["commit"]},
                }
    elif name == "Stop" and not event.get("stop_hook_active"):
        path = event.get("transcript_path") or ""
        found = scan(path)
        last = event.get("last_assistant_message")
        last = last if isinstance(last, str) else ""
        if has_marker(last):
            # The turn's final reply may not be in the transcript yet when Stop fires.
            if found["pending"]:
                found.update(resolved=found["pending"], pending=None, none=True)
            found["none"] = found["none"] and _says_none(last)
        elif found["pending"] and "last_assistant_message" not in event:
            time.sleep(settle_seconds)  # older Claude Code: give the transcript time to flush
            found = scan(path)
        if found["resolved"] and _claim(event, "seen-" + found["resolved"], state_dir=state_dir):
            log(event, "writeback-seen", log_file=log_file, fields={"none": found["none"]})
        trigger = found["pending"]
        if trigger and not (found["headless"] or _is_headless_env()):
            if _claim(event, "stop-" + trigger, state_dir=state_dir):
                log(event, "stop-block", log_file=log_file)
                return {"decision": "block", "reason": lines["stop"]}
    return None


# --- the digest and the expiry of held rules ------------------------------------------


def _now():
    return datetime.now(timezone.utc)


def digest_add(row, *, settings):
    """Append one landing to the digest; returns the row written. Raises ValueError if incomplete."""
    missing = [k for k in DIGEST_FIELDS if not row.get(k)]
    if missing:
        raise ValueError("digest row needs: " + ", ".join(missing))
    out = {"v": DIGEST_SCHEMA_VERSION, "at": _now().strftime(_UTC_FORMAT)}
    out.update({k: row[k] for k in DIGEST_FIELDS})
    out["reviewers"] = list(row.get("reviewers") or [])
    out["decided_by"] = row.get("decided_by") or "review"
    path = _expand(settings["digest"])
    path.parent.mkdir(parents=True, exist_ok=True)
    _append_line(path, json.dumps(out))
    return out


def digest_rows(*, settings, days=None):
    """The digest's rows, newest last; only the last ``days`` days when given."""
    path = _expand(settings["digest"])
    if not path.exists():
        return []
    since = _now() - timedelta(days=days) if days is not None else None
    rows = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict):
            continue
        if since is None or _parse_time(row.get("at")) >= since:
            rows.append(row)
    return rows


def _parse_time(text):
    try:
        return datetime.strptime(text, _UTC_FORMAT).replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return datetime.min.replace(tzinfo=timezone.utc)


def held_overdue(*, settings, run=subprocess.run):
    """Open pull requests labelled ``held_label`` and older than ``hold_days``, oldest first.

    Uses ``gh search prs``; ``run`` is injectable for tests. Each item: url, title, repo,
    created (ISO), age_days.
    """
    cmd = ["gh", "search", "prs", "--state", "open", "--label", settings["held_label"],
           "--limit", "200", "--json", "url,title,repository,createdAt"]
    if settings.get("held_author"):
        cmd += ["--author", settings["held_author"]]
    r = run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "gh search prs failed").strip())
    cutoff = _now() - timedelta(days=settings["hold_days"])
    out = []
    for pr in json.loads(r.stdout or "[]"):
        created = datetime.strptime(pr["createdAt"][:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
        if created <= cutoff:
            out.append({"url": pr["url"], "title": pr["title"],
                        "repo": (pr.get("repository") or {}).get("nameWithOwner"),
                        "created": pr["createdAt"], "age_days": (_now() - created).days})
    return sorted(out, key=lambda x: x["created"])


# --- retirement candidates ------------------------------------------------------------

ORIGIN_LINE = re.compile(r"(?m)^Origin:[ \t]*(\S.*)$")


def _events(*, settings):
    """The event log's rows (malformed lines skipped); none when it is missing."""
    try:
        text = _log_file(settings).read_text(encoding="utf-8", errors="replace")
    except (OSError, ValueError):  # missing, unreadable, or a path holding a NUL: no log to read
        return []
    rows = []
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def _resolvable(row):
    """A trigger a write-back can resolve: a fix commit, or a prompt that armed the Stop check
    (logged before ``armed``: one not rated ``weak``)."""
    return row.get("event") == "trigger-fix-commit" or (
        row.get("event") == "trigger-prompt"
        and (row["armed"] is True if "armed" in row else row.get("strength") != "weak"))


def _event_time(row):
    """When an event was logged, in UTC with a ``Z``: a time without a zone (version 1 of the log) is
    this machine's local time. ``""`` when it cannot be read."""
    try:
        when = datetime.fromisoformat(str(row.get("ts")).replace("Z", "+00:00"))
        return when.astimezone(timezone.utc).strftime(_UTC_FORMAT)
    except (ValueError, OverflowError, OSError):
        return ""


def _utc_text(text):
    """An ISO time with any offset (``2026-12-06T10:36:55+01:00``) as the digest writes times,
    in UTC with a ``Z``; ``""`` when it cannot be read."""
    try:
        when = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return ""
    if when.tzinfo is None:
        return ""
    return when.astimezone(timezone.utc).strftime(_UTC_FORMAT)


_GITHUB_REMOTE = re.compile(
    r"^(?:(?:https?|ssh|git|git\+ssh|ssh\+git)://(?:[^@/\s#?]+@)?(?:ssh\.)?github\.com(?::\d+)?/"  # a URL
    r"|(?:[^@/:\s]+@)?(?:ssh\.)?github\.com:)"  # or scp-like: [user@]host:path (no colon: a local path)
    r"/*([^/\s]+/[^/\s]+?)(?:\.git)?/?$", re.I)
#: The host names of GitHub's ssh service: the usual one, and the one on port 443.
_GITHUB_HOSTS = ("github.com", "ssh.github.com")
#: An ssh remote whose host may be an alias in ``~/.ssh/config`` (``git@github-work:o/r.git``): the scp form
#: ``[user@]host:owner/name`` and ``ssh://[user@]host[:port]/owner/name``.
_SSH_REMOTE = re.compile(r"^(?:ssh://(?:[^@/\s]+@)?([^:/\s]+)(?::\d+)?/|(?:[^@/:\s]+@)?([^:/\s]+):)"
                         r"([^/~\s][^/\s]*/[^/\s]+?)(?:\.git)?/?$")
#: The branches ``retire`` reads, in order, when the checkout has no ``origin/HEAD``; then ``HEAD``.
_DEFAULT_BRANCHES = ("refs/remotes/origin/main", "refs/remotes/origin/master", "refs/heads/main", "refs/heads/master")


def _ssh_hostname(host, *, run):
    """The host name ssh connects to for ``host`` (an alias resolved by ``ssh -G``, which runs the
    ``Match exec`` lines of the ssh config, so it is given at most 10 seconds), lower-cased; ``""`` when
    ssh is missing, slow or says nothing."""
    try:
        r = run(["ssh", "-G", "--", host], capture_output=True, text=True, timeout=10, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return ""
    for line in (r.stdout or "").splitlines() if r.returncode == 0 else ():
        key, _, value = line.partition(" ")
        if key == "hostname":
            return value.strip().lower()
    return ""


_URL_USER = re.compile(r"(?i)^((?:[a-z][a-z0-9+.-]*://)?)[^/\s]*@")


def _without_user(url):
    """``url`` without its user part (a user and password before ``@host`` in ``ssh://...@host/o/r`` -> ``ssh://host/o/r``): what ``retire``
    prints of a remote goes to a log the weekly run shows.

    Everything up to the last ``@`` before the first ``/`` goes, in the scp-like form too. That form
    cannot tell a path from a password: ``gitserver:o@x/r.git`` (host, then a path holding ``@``) reads
    exactly like ``u:pw@host/r`` (a user and password), so an ``@`` in such a path is cut with it, and
    the printed line names the host on its own (#137: fail closed)."""
    return _URL_USER.sub(r"\1", url, count=1)


def _github_repo(url, *, run, hosts=None, say=None):
    """``owner/name`` when the remote ``url`` is on GitHub, else ``None``. An ssh host that is not GitHub's
    by name is an alias when ``ssh -G`` resolves it to GitHub's (asked once per host when ``hosts``, a dict,
    is given); any other host is not GitHub, which ``say`` reports, so its commits are named by their sha
    and never matched to a digest row."""
    url = (url or "").strip()
    found = _GITHUB_REMOTE.search(url)
    if found:
        return found.group(1)
    found = _SSH_REMOTE.match(url)
    if not found:
        return None
    # never a user or password fragment on the host ssh -G is run with, or kept as a key (#137):
    # ``ssh://u:p@ss@gitserver/o/r`` reads the host ``ss@gitserver``
    host = (found.group(1) or found.group(2)).rsplit("@", 1)[-1]
    if not host:  # "ssh://u@x@/o/r": no host to ask ssh about
        return None
    hosts = {} if hosts is None else hosts
    if host not in hosts:
        hosts[host] = _ssh_hostname(host, run=run)
    if hosts[host] in _GITHUB_HOSTS:
        return found.group(3)
    if say and hosts[host] != host.lower():  # an alias, or ssh failed: a plain other host is not worth a line
        say(f"{_without_user(url)}: ssh host {host} is not GitHub's ({hosts[host] or 'ssh -G did not say'}), "
            "so its commits match no row")
    return None


def _branch(path, *, run, say):
    """What ``retire`` reads in the checkout at ``path``: ``origin/HEAD``, else the first of
    :data:`_DEFAULT_BRANCHES` there, else ``HEAD``, else ``None`` (an unborn branch: nothing to read);
    a fallback is said through ``say``."""
    for ref in ("refs/remotes/origin/HEAD", *_DEFAULT_BRANCHES):
        if _git(path, "rev-parse", "--verify", "-q", ref + "^{commit}", run=run).returncode == 0:
            if ref != "refs/remotes/origin/HEAD":
                hint = " (git remote set-head origin -a sets it)" if ref.startswith("refs/remotes/") else ""
                say(f"{path}: no origin/HEAD, so {ref.split('/', 2)[2]} is read{hint}")
            return ref
    if _git(path, "rev-parse", "--verify", "-q", "HEAD^{commit}", run=run).returncode == 0:
        say(f"{path}: no origin/HEAD, main or master, so the current branch (HEAD) is read")
        return "HEAD"
    say(f"{path}: no commit to read (an empty checkout), so it is skipped")
    return None


def _say(message):
    sys.stderr.write(f"retire: {message}\n")


def _git(path, *args, run, errors="replace", bytewise=False):
    """``git -C path args`` with no inherited ``GIT_*`` setting, so ``path`` alone says which repository; its
    output read as UTF-8, a byte that is not (a commit message in latin-1) replaced rather than fatal.
    ``bytewise``: in the C locale, so a ``--grep`` matches bytes: macOS's regex, which Apple's Git uses, matches
    nothing in a message that is not valid UTF-8 under a UTF-8 locale (an illegal byte sequence, #142)."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    if bytewise:
        env["LC_ALL"] = "C"
    return run(["git", "-C", path, *args], capture_output=True, text=True, encoding="utf-8", errors=errors,
               env=env)


def origin_commits(*, repos, run=subprocess.run, say=None):
    """Commits with an ``Origin:`` line (a write-back on a private repository) in the local
    checkouts ``repos`` (their default branch: ``origin/HEAD``, else main or master, else the current
    one, which ``say`` reports, by default on stderr), through ``git log --grep``; merges are skipped and
    ``run`` is injectable. Each: at (ISO, UTC), repo (``owner/name`` when the checkout's origin is on
    GitHub, else its path), url (the commit's page, else its sha), rule (the subject), origin.
    A commit read through two checkouts is listed for each (:func:`_not_landing` keeps one).
    A path that is not the top of a full (not shallow) checkout raises ``RuntimeError``."""
    say = say or _say
    out, hosts = [], {}
    for given in repos:
        if not isinstance(given, str) or not given.strip() or "\0" in given:
            raise RuntimeError(f"not a checkout path: {given!r}")
        path = os.path.realpath(os.path.expanduser(given))
        top = _git(path, "rev-parse", "--show-toplevel", "--is-shallow-repository", run=run, errors="surrogateescape")
        lines = [x for x in (top.stdout or "").split("\n") if x]
        if top.returncode != 0 or len(lines) != 2 or os.path.realpath(lines[0]) != path:
            raise RuntimeError(f"{given}: not the top folder of a git checkout"
                               + (f" ({top.stderr.strip()})" if (top.stderr or "").strip() else ""))
        if lines[1] == "true":
            raise RuntimeError(f"{given}: a shallow clone; its older commits cannot be read")
        branch = _branch(path, run=run, say=say)
        if branch is None:
            continue
        r = _git(path, "log", branch, "-z", "--no-merges", "--no-show-signature", "--basic-regexp", "--grep", "^Origin:",
                 "--format=%H%n%cI%n%B", run=run, bytewise=True)
        if r.returncode != 0:
            raise RuntimeError(f"git log in {given}: " + ((r.stderr or "").strip() or "failed"))
        remote = _git(path, "remote", "get-url", "origin", run=run)
        named = _github_repo(remote.stdout, run=run, hosts=hosts, say=say) if remote.returncode == 0 else None
        repo = named or path
        for record in (r.stdout or "").split("\0"):
            fields = record.lstrip("\n").split("\n", 2)
            if len(fields) != 3:
                continue
            sha, date, message = fields
            found = ORIGIN_LINE.search(message)
            if not found:
                continue
            out.append({"at": _utc_text(date), "repo": repo,
                        "url": f"https://github.com/{repo}/commit/{sha}" if named else sha,
                        "rule": message.split("\n", 1)[0].strip(), "origin": found.group(1).strip()})
    return out


_PR_NUMBER = re.compile(r"/pull/(\d+)/?$")


def _same_rule(commit, row):
    """Whether ``commit`` is the landing of the digest ``row`` (same repository, in any case, and the
    same subject or a squash subject ending in the row's pull request number: a merge commit is not read)."""
    mine, theirs = commit.get("repo"), row.get("repo")
    if not isinstance(mine, str) or not isinstance(theirs, str) or mine.lower() != theirs.lower():
        return False
    if commit.get("rule") == row.get("rule"):
        return True
    number = _PR_NUMBER.search(str(row.get("pr") or ""))
    return bool(number) and str(commit.get("rule") or "").endswith(f"(#{number.group(1)})")


def _sha(commit):
    """The commit's sha: the end of its page's URL, or the sha itself when it has no page."""
    return str(commit.get("url") or "").rsplit("/", 1)[-1]


def _once_per_checkout(commits):
    """``commits`` with copies read through two checkouts of one repository (same name in any case, same
    sha) kept once, in order."""
    unique, seen = [], set()
    for c in commits:
        key = (str(c.get("repo")).lower(), _sha(c))
        if key not in seen:
            seen.add(key)
            unique.append(c)
    return unique


def _landings(unique, rows):
    """The indexes in ``unique`` of the commits that land one of ``rows`` (a list): each row takes at most one
    commit of its repository with its subject or its pull request number (:func:`_same_rule`), closest in time
    first, whatever the order of the rows or the commits. The pairs are sorted once; within one repository
    and one rule every row meets every commit, so the time is quadratic there (3,000 rows by 3,000 commits of
    one rule: under a minute), linear across rules."""
    by_rule, by_number = {}, {}  # a row meets only the commits of its repository and its rule or number
    for j, c in enumerate(unique):
        if isinstance(c.get("repo"), str):
            repo, at = c["repo"].lower(), _parse_time(c.get("at"))
            by_rule.setdefault((repo, json.dumps(c.get("rule"), default=str)), []).append((j, c, at))
            number = re.search(r"\(#(\d+)\)$", str(c.get("rule") or ""))
            if number:
                by_number.setdefault((repo, number.group(1)), []).append((j, c, at))
    pairs = []
    for i, r in enumerate(rows):
        when, repo = _parse_time(r.get("at")), str(r.get("repo")).lower()
        number = _PR_NUMBER.search(str(r.get("pr") or ""))
        near = {j: (c, at) for j, c, at in by_rule.get((repo, json.dumps(r.get("rule"), default=str)), ())}
        near.update({j: (c, at) for j, c, at in by_number.get((repo, number.group(1)) if number else None, ())})
        mark = (str(r.get("at")), str(r.get("url")), str(r.get("rule")))
        pairs += [(abs(at - when), str(c.get("at")), str(c.get("url")), mark, i, j)
                  for j, (c, at) in near.items() if _same_rule(c, r)]
    pairs.sort(key=lambda p: p[:4])
    taken_rows, taken = set(), set()
    for *_, i, j in pairs:
        if i not in taken_rows and j not in taken:
            taken_rows.add(i)
            taken.add(j)
    return taken


def _github_first(commit):
    """How :func:`_not_landing` ranks two names of one commit: its GitHub name first, then the name that sorts
    first."""
    return (not str(commit.get("url")).startswith("https://github.com/"), str(commit.get("repo")).lower(),
            str(commit.get("repo")))


def _not_landing(commits, digest):
    """The ``commits`` that land no ``digest`` row, each commit once: copies read through two checkouts of
    one repository count once (:func:`_once_per_checkout`); each row (rows repeated by a retried add count
    once) takes at most one commit (:func:`_landings`); a commit read through another name (a fork, a mirror)
    is dropped when a row took it under one name, and listed once otherwise (:func:`_github_first`)."""
    unique = _once_per_checkout(commits)
    rows = {}
    for row in digest:
        rows.setdefault(json.dumps([row.get("url"), row.get("rule")], default=str), row)
    landed = {_sha(unique[j]) for j in _landings(unique, list(rows.values()))}
    left = {}
    for j, c in enumerate(unique):
        if _sha(c) in landed:
            continue
        mine = left.get(_sha(c))
        if mine is None or _github_first(c) < _github_first(mine[1]):
            left[_sha(c)] = (mine[0] if mine else j, c)
    return [c for _, c in sorted(left.values(), key=lambda x: x[0])]


def retirement_candidates(*, settings, repos=(), run=subprocess.run, say=None):
    """Write-backs older than ``retire_days``, oldest first, each with ``triggers_since``: how many
    triggers a write-back can resolve (fix commits, prompts not rated weak) the event log has seen
    since it landed, in every folder. The log does not tie a trigger to a rule, so that count is
    context for the whole setup, not evidence about one rule. Rules come from the digest (rules
    landed without the principal) and from ``Origin:`` commits in the checkouts ``repos``
    (:func:`origin_commits`), a commit that lands a digest row counting once (:func:`_not_landing`); a rule the principal
    stated on a public repository has neither, so it is not listed.

    Read-only: it proposes, and a person decides each deletion."""
    cutoff = _now() - timedelta(days=settings["retire_days"])
    digest = [dict(row, source="digest", url=row.get("pr")) for row in digest_rows(settings=settings)]
    commits = origin_commits(repos=repos, run=run, say=say)  # every age: a young commit still lands its row
    rows = digest + [dict(c, source="commit") for c in _not_landing(commits, digest)]
    events = [_event_time(e) for e in _events(settings=settings) if _resolvable(e)]
    out, seen = [], set()
    for row in rows:
        at = _parse_time(row.get("at"))
        if at > cutoff or at == datetime.min.replace(tzinfo=timezone.utc):
            continue
        key = json.dumps([row.get("url"), row.get("rule")], default=str)
        if key in seen:
            continue
        seen.add(key)
        since = at.strftime(_UTC_FORMAT)
        out.append({"source": row["source"], "at": row.get("at"), "age_days": (_now() - at).days,
                    "repo": row.get("repo"), "url": row.get("url"), "rule": row.get("rule"),
                    "origin": row.get("origin"),
                    "triggers_since": sum(when >= since for when in events)})
    return sorted(out, key=lambda x: str(x["at"]))


def cli(argv, *, settings=None, run=subprocess.run, stdout=sys.stdout):
    """The command line: ``settings``, ``digest add|list``, ``held``, ``retire``. Returns an exit code."""
    settings = settings or load_settings()
    ap = argparse.ArgumentParser(prog="fix_at_source.py", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("settings", help="print the resolved settings and where they come from")
    dg = sub.add_parser("digest", help="the 'landed on your behalf' digest")
    dsub = dg.add_subparsers(dest="action", required=True)
    add = dsub.add_parser("add", help="log one rule landed without the principal")
    for k in DIGEST_FIELDS:
        add.add_argument("--" + k, required=True)
    add.add_argument("--reviewer", action="append", dest="reviewers", default=[])
    add.add_argument("--decided-by", choices=["review", "expiry"], default="review")
    ls = dsub.add_parser("list", help="print the digest's rows as JSON lines")
    ls.add_argument("--days", type=int)
    sub.add_parser("held", help="held write-back PRs older than hold_days, as JSON lines")
    rt = sub.add_parser("retire", help="write-backs older than retire_days, with triggers since, as JSON lines "
                                       "(read-only: a person decides each deletion)")
    rt.add_argument("--repo", action="append", dest="repos",
                    help="a local checkout whose Origin: commits to list (repeatable; default: retire_repos)")
    a = ap.parse_args(argv)
    if a.cmd == "settings":
        unknown = sorted(set(load_settings()) - set(DEFAULTS))
        report = dict(settings, _file=str(settings_path()), _file_exists=settings_path().exists())
        if unknown:
            report["_unknown_keys"] = unknown
        if invalid_settings():
            report["_ignored_bad_values"] = invalid_settings()
        stdout.write(json.dumps(report, indent=2) + "\n")
    elif a.cmd == "digest" and a.action == "add":
        row = {k: getattr(a, k) for k in DIGEST_FIELDS}
        row.update(reviewers=a.reviewers, decided_by=a.decided_by)
        stdout.write(json.dumps(digest_add(row, settings=settings)) + "\n")
    elif a.cmd == "digest":
        for row in digest_rows(settings=settings, days=a.days):
            stdout.write(json.dumps(row) + "\n")
    elif a.cmd == "held":
        for pr in held_overdue(settings=settings, run=run):
            stdout.write(json.dumps(pr) + "\n")
    elif a.cmd == "retire":
        repos = settings["retire_repos"] if a.repos is None else a.repos
        try:
            rows = retirement_candidates(settings=settings, repos=repos, run=run)
        except (RuntimeError, OSError, OverflowError) as e:
            sys.stderr.write(f"retire: {e}\n")
            return 2
        for row in rows:
            stdout.write(json.dumps(row) + "\n")
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv:
        return cli(argv)
    try:
        out = handle(json.load(sys.stdin))
    except Exception:  # a reminder must never get in the way of the work
        return 0
    if out:
        json.dump(out, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
