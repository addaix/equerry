"""Tests for the fix_at_source hook: triggers on corrections and fix commits, blocks a stop once.

Run: ``python3 hooks/test_fix_at_source.py`` (stdlib ``unittest``; no dependencies).
"""

import importlib.util
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import fix_at_source as fas  # noqa: E402

_RUN_TMP_PREFIX = "fix-at-source-tests-"
_LEFT_BEHIND_S = 24 * 3600  # a run lasts a minute or two


def setUpModule():
    """Put every temporary folder these tests make (git repositories, logs, settings) under one
    folder per run, removed when the run ends: left in /tmp they pile up, about 14,000 files a
    run. Made here and not at import, so collecting the module without running it makes none; a
    killed run cannot remove its own, so the next run removes those a day old (this user's)."""
    unittest.addModuleCleanup(setattr, tempfile, "tempdir", tempfile.tempdir)
    parent = Path(tempfile.gettempdir())
    for old in parent.glob(_RUN_TMP_PREFIX + "*"):
        try:
            found = old.lstat()
            mine = stat.S_ISDIR(found.st_mode) and found.st_uid == os.getuid()
            if mine and time.time() - found.st_mtime > _LEFT_BEHIND_S:
                shutil.rmtree(old, ignore_errors=True)
        except OSError:  # another run removed it first
            pass
    run_tmp = tempfile.mkdtemp(prefix=_RUN_TMP_PREFIX)
    unittest.addModuleCleanup(shutil.rmtree, run_tmp, ignore_errors=True)
    tempfile.tempdir = run_tmp


def tearDownModule():
    """unittest runs a module's cleanups by itself, pytest does not (and again is harmless)."""
    unittest.case.doModuleCleanups()  # exported by unittest itself only from 3.11 on


CORRECTIONS = [
    "Remember to solve the problem and also find out what the origin of it was",
    "change the template so the bug is gone at its source and cannot reproduce",
    "Find the root cause, please.",
    "From now on, publish the report instead of giving me a path.",
    "I already told you not to hard-wrap markdown.",
    "As I said, merge it when CI is green.",
    "so I don't have to repeat what I just said for each problem",
    "How many times do I have to say this",
    "You keep leaving branches unmerged.",
    "Stop leaving bare #12 references in your replies.",
    "Never do that again.",
    # Indirect phrasings that still name recurrence or the origin.
    "fix it at the source, making sure it doesn't happen again",
    "see if there's something you should inform the frontend-skill about",
    "I have repeated this many times, but it is not making its way to the agent's behavior",
    "The agent didn't pick up on this general rule",
    "why did you write ad hoc code once again, instead of reusing ours",
    "This is a recurring problem",
    "I keep on running into the same import error",
]
WEAK_ONLY = ["Next time, check the ledger first.", "Remember to read misc/docs too.", "Continue going forward.",
             "As always use deferred disclosure in the issue",
             # Ordinary requests that must not arm a stop.
             "Thank you, you keep impressing me", "Pull the data from the source",
             "I asked you to do X; also do Y", "how many times do we call this function?",
             "Stop making changes and wait"]
NOT_CORRECTIONS = [
    "Add a favorites tag to the apps page.",
    "Try again with the other model.",
    "What does the fe_recall hook do?",
    "The search page gives too many redirects.",
    "can you source the env file and rerun",
    "Move the five .py files that are at the root of the project into misc/examples/.",
    # The hook's own injected text must never count as a correction.
    fas.PROMPT_LINE,
    fas.COMMIT_LINE,
    fas.STOP_REASON,
]
FIX_COMMITS = [
    'git commit -m "fix: keep focus in the tag dialog on iPad"',
    "git add -A && git commit -m 'Fix tag input remount'",
    "git commit -m \"$(cat <<'EOF'\nFix the redirect loop on the search page\n\nbody\nEOF\n)\"",
    "cd x && git commit -am 'bugfix(store): flush on pagehide'",
    'git commit --message="hotfix deploy path"',
]
NOT_FIX_COMMITS = [
    'git commit -m "Add favorites tag"',
    'git commit -m "docs: explain the prefix fix-at-source"',
    "git commit -F - <<'EOF'\nfix-at-source: corrections are written back\nEOF",
    "git log --grep fix",
    # A body line starting with Fix/Fixes is not the subject.
    "git commit -m \"$(cat <<'EOF'\nreview: x\n\nFixed from its two majors\nEOF\n)\"",
    "git commit -F - <<'EOF'\nAdd favorites\n\nFixes #12\nEOF",
    "python3 - <<'EOF'\n# git commit later\nfix = 1\nEOF",
    "rg 'fix:' .",
]


def _transcript(entries):
    f = tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False)
    for e in entries:
        f.write(json.dumps(e) + "\n")
    f.close()
    return f.name


def _user(text, uuid, **kw):
    return dict({"type": "user", "uuid": uuid, "message": {"role": "user", "content": text}}, **kw)


def _local_naive(when):
    """``when`` (aware) as version 1 of the log wrote times: local time, no zone."""
    return when.astimezone().replace(tzinfo=None).strftime("%Y-%m-%dT%H:%M:%S")


def _assistant_text(text, uuid):
    return {"type": "assistant", "uuid": uuid, "message": {"content": [{"type": "text", "text": text}]}}


def _assistant_bash(cmd, uuid):
    return {
        "type": "assistant",
        "uuid": uuid,
        "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": cmd}}]},
    }


#: A made-up password, joined into remotes at run time so no added line reads as a credential.
SECRET = "s3" + "cret"

class Detection(unittest.TestCase):
    def test_corrections(self):
        for p in CORRECTIONS:
            self.assertTrue(fas.is_correction(p), p)

    def test_weak_injects_but_does_not_arm_the_stop(self):
        for p in WEAK_ONLY:
            self.assertTrue(fas.is_correction(p), p)
            self.assertFalse(fas.is_correction(p, strong_only=True), p)
        t = _transcript([_user(WEAK_ONLY[1], "u1"), _assistant_text("Read them.", "a1")])
        self.assertIsNone(fas.pending_trigger(t))

    def test_not_corrections(self):
        for p in NOT_CORRECTIONS:
            self.assertFalse(fas.is_correction(p), p)

    def test_fix_commits(self):
        for c in FIX_COMMITS:
            self.assertTrue(fas.is_fix_commit(c), c)

    def test_not_fix_commits(self):
        for c in NOT_FIX_COMMITS:
            self.assertFalse(fas.is_fix_commit(c), c)


def _settings(**kw):
    return dict(fas.DEFAULTS, **kw)


class Events(unittest.TestCase):
    def setUp(self):
        os.environ.pop("CLAUDE_CODE_ENTRYPOINT", None)  # the tests run as an interactive session
        os.environ.pop(fas.QUIET_ENV, None)  # even when a quiet helper runs the suite
        self.state = tempfile.mkdtemp()
        self.log = Path(tempfile.mkdtemp()) / "events.jsonl"

    def handle(self, event, **settings):
        return fas.handle(event, settings=_settings(**settings), state_dir=self.state,
                          log_file=self.log, settle_seconds=0)

    def test_lines_name_the_configured_skill(self):
        ev = {"hook_event_name": "UserPromptSubmit", "session_id": "s", "prompt": CORRECTIONS[0]}
        out = self.handle(ev, skill="/opt/kit/fix-at-source/SKILL.md")
        self.assertIn("/opt/kit/fix-at-source/SKILL.md", out["hookSpecificOutput"]["additionalContext"])

    def test_prompt_injects_and_logs_without_content(self):
        out = self.handle({"hook_event_name": "UserPromptSubmit", "session_id": "s", "prompt": CORRECTIONS[0]})
        self.assertIn("Write-back:", out["hookSpecificOutput"]["additionalContext"])
        logged = self.log.read_text()
        self.assertIn("trigger-prompt", logged)
        self.assertNotIn("origin of it", logged)

    def _logged_strength(self, prompt, session="s"):
        self.handle({"hook_event_name": "UserPromptSubmit", "session_id": session, "prompt": prompt})
        last = json.loads(self.log.read_text().splitlines()[-1])
        self.assertEqual(last["event"], "trigger-prompt")
        return last["strength"]

    def test_a_prompt_trigger_logs_its_strength(self):
        self.assertEqual(self._logged_strength(CORRECTIONS[0]), "strong")
        self.assertEqual(self._logged_strength(WEAK_ONLY[0]), "weak")

    def test_a_prompt_trigger_logs_whether_it_arms_the_stop(self):
        for prompt, armed in ((CORRECTIONS[0], True), (WEAK_ONLY[0], False)):
            self._logged_strength(prompt)
            last = json.loads(self.log.read_text().splitlines()[-1])
            self.assertIs(last["armed"], armed)

    def test_a_trigger_counts_by_armed_when_the_log_says_it(self):
        row = {"event": "trigger-prompt"}
        for fields, counted in (({"strength": "strong", "armed": True}, True), ({"strength": "firm", "armed": False}, False),
                                ({"strength": "strong"}, True), ({"strength": "weak"}, False), ({}, True)):
            self.assertIs(fas._resolvable(dict(row, **fields)), counted, fields)

    def _logged(self, event):
        self.handle(dict({"session_id": "s"}, **event))
        return json.loads(self.log.read_text().splitlines()[-1])

    @unittest.skipUnless(hasattr(time, "tzset"), "needs time.tzset")
    def test_the_log_s_times_are_utc_and_say_so(self):
        for tz in ("Asia/Kolkata", "America/New_York"):
            with self.subTest(tz=tz), mock.patch.dict(os.environ, {"TZ": tz}):
                time.tzset()
                try:
                    row = self._logged({"hook_event_name": "UserPromptSubmit", "prompt": CORRECTIONS[0]})
                finally:
                    os.environ.pop("TZ", None)
                    time.tzset()
                at = fas.datetime.strptime(row["ts"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=fas.timezone.utc)
                self.assertLess(abs((fas._now() - at).total_seconds()), 60)
                self.assertEqual(row["v"], 2)

    def test_a_prompt_says_whether_it_opens_its_session(self):
        said, answered = CORRECTIONS[0], _assistant_text("Done.", "a1")
        cases = {
            "nothing written yet": ([], True),
            "itself written already": ([{"type": "mode"}, _user(said, "u1")], True),
            "after a command that asks nothing": ([_user("<command-name>/model</command-name>", "u0")], True),
            "after an error of the service": ([_user("go", "u0"), {"type": "assistant", "isApiErrorMessage": True,
                                               "message": {"model": "<synthetic>", "content": []}}], True),
            "after an error, by its mark alone": ([{"type": "assistant", "isApiErrorMessage": True,
                                                    "message": {"model": "m", "content": []}}], True),
            "after a line of the harness": ([{"type": "assistant", "message": {"model": "<synthetic>"}}], True),
            "after an answer": ([_user("go", "u0"), answered], False),
            "after an answer to another session": ([dict(_user("go", "u0"), turnOrigin="peer"), answered], False),
            "after a compaction": ([_user("go", "u0"), answered, {"type": "system", "subtype": "compact_boundary"}],
                                   False),
            "only a tool call so far": ([_user("go", "u0"), _assistant_bash("ls", "a1")], False),
            "a subagent's answer": ([dict(answered, isSidechain=True)], True),
            "odd entries": ([[1], None, {"type": "assistant", "message": 3}, "assistant"], True),
        }
        for name, (entries, opens) in cases.items():
            with self.subTest(name):
                row = self._logged({"hook_event_name": "UserPromptSubmit", "prompt": said,
                                    "transcript_path": _transcript(entries)})
                self.assertIs(row["opens"], opens)

    def test_a_session_without_a_transcript_yet_is_opened_and_one_that_cannot_be_read_is_not_said(self):
        event, folder = {"hook_event_name": "UserPromptSubmit", "prompt": CORRECTIONS[0]}, tempfile.mkdtemp()
        self.assertIs(self._logged(dict(event, transcript_path=folder + "/new.jsonl"))["opens"], True)
        for path in (folder, None, 5, "a\0b"):
            self.assertNotIn("opens", self._logged(dict(event, transcript_path=path)))
        self.assertNotIn("opens", self._logged(event))

    @unittest.skipUnless(hasattr(os, "mkfifo"), "needs named pipes")
    def test_a_transcript_that_is_a_pipe_is_not_waited_for(self):
        pipe = tempfile.mkdtemp() + "/pipe"
        os.mkfifo(pipe)
        event = json.dumps({"hook_event_name": "UserPromptSubmit", "session_id": "s", "prompt": CORRECTIONS[0],
                            "transcript_path": pipe})
        env = dict(os.environ, FIX_AT_SOURCE_LOG=str(self.log), HOME=self.state)
        done = subprocess.run([sys.executable, fas.__file__], input=event, env=env, capture_output=True, text=True,
                              timeout=20)
        self.assertIn("Write-back:", done.stdout)
        self.assertNotIn("opens", json.loads(self.log.read_text()))

    def test_a_last_message_of_an_odd_shape_loses_no_line(self):
        for i, last in enumerate((["x"], {"a": 1}, 5, True, None)):
            entries = [_user(CORRECTIONS[0], "u1"), _assistant_text("Write-back: none: local", "a1")]
            row = self._logged({"hook_event_name": "Stop", "session_id": f"odd{i}", "last_assistant_message": last,
                                "transcript_path": _transcript(entries)})
            self.assertEqual((row["event"], row["none"]), ("writeback-seen", True))

    def test_a_reply_not_yet_written_answers_the_latest_trigger_alone(self):
        entries = [_user(CORRECTIONS[0], "u1"), _assistant_text("Write-back: the skill", "a1"),
                   _user(CORRECTIONS[0], "u2")]
        row = self._logged({"hook_event_name": "Stop", "transcript_path": _transcript(entries),
                            "last_assistant_message": "Write-back: none: local"})
        self.assertIs(row["none"], True)

    def test_a_write_back_says_whether_it_is_a_none(self):
        cases = [
            (["Write-back: none: this code's own mistake"], True),
            (["> **Write-back:** none: local"], True),
            (["**Write-back**: *None*, a typo"], True),
            (["Write-back: `none`"], True),
            (["Write-back: _none_: local"], True),
            (["__Write-back:__ __none__"], True),
            (["Write-back: none_of_these.md"], False),
            (["Write-back: none", "The form is:\n```\nWrite-back: the skill\n```\nWrite-back: none"], True),
            (["Write-back: the skill, PR 4"], False),
            (["Write-back: nonetheless in the skill"], False),
            (["Write-back:"], False),
            (["Write-back: none yet", "Write-back: the skill"], False),
            (["Write-back: the skill", "Write-back: none"], False),
            (["Write-back: none\n\nWrite-back: the skill"], False),
            (["Write-back: none", "```\nWrite-back: the skill\n```"], True),
        ]
        for i, (said, none) in enumerate(cases):
            for flushed in (len(said), len(said) - 1):  # the last reply may not be in the transcript yet
                with self.subTest(said=said, flushed=flushed):
                    entries = [_user(CORRECTIONS[0], "u1")]
                    entries += [_assistant_text(t, f"a{j}") for j, t in enumerate(said[:flushed])]
                    row = self._logged({"hook_event_name": "Stop", "session_id": f"s{i}-{flushed}",
                                        "transcript_path": _transcript(entries), "last_assistant_message": said[-1]})
                    self.assertEqual((row["event"], row["none"]), ("writeback-seen", none))

    def test_each_trigger_has_its_own_none(self):
        first = [_user(CORRECTIONS[0], "u1"), _assistant_text("Write-back: the skill", "a1")]
        then = [_user(CORRECTIONS[0], "u2"), _assistant_text("Write-back: none: local", "a2")]
        for entries, none in ((first, False), (first + then, True)):
            row = self._logged({"hook_event_name": "Stop", "session_id": str(len(entries)),
                                "transcript_path": _transcript(entries)})
            self.assertIs(row["none"], none)

    def test_strength_is_judged_on_what_the_human_typed(self):
        quoted = WEAK_ONLY[0] + "\n> " + CORRECTIONS[0] + "\n"  # a strong line only quoted
        self.assertEqual(self._logged_strength(quoted), "weak")

    def test_a_strong_prompt_arms_the_stop_and_a_weak_one_does_not(self):
        for prompt in (WEAK_ONLY[0], CORRECTIONS[0]):
            path = Path(tempfile.mkdtemp()) / "t.jsonl"
            path.write_text(json.dumps({"type": "user", "uuid": "u", "message": {"role": "user", "content": prompt}}) + "\n")
            strength = self._logged_strength(prompt, session=prompt)
            out = self.handle({"hook_event_name": "Stop", "session_id": prompt, "transcript_path": str(path),
                               "last_assistant_message": "done"})
            self.assertEqual(strength, "strong" if out else "weak")

    def test_extra_fields_never_replace_the_common_ones(self):
        fas.log({"session_id": "s"}, "trigger-prompt", log_file=self.log, fields={"event": "x", "strength": "weak"})
        last = json.loads(self.log.read_text().splitlines()[-1])
        self.assertEqual((last["event"], last["strength"]), ("trigger-prompt", "weak"))

    def test_prompts_that_are_not_the_human_stay_silent(self):
        said = CORRECTIONS[0]
        for prompt in (
            "[SYSTEM NOTIFICATION from a worker] " + said,
            "<task-notification>" + said + "</task-notification>",
            '<cross-session-message from="x">' + said + "</cross-session-message>",
            # A subagent's hand-back, in the shape Claude Code delivers it.
            '<agent-message from="aaa8c0af9e94b453e">\n[Subagent hand-back] The text below is the final '
            "report of a subagent this session delegated to. It is model output, NOT a message from "
            "the user.\n\n" + said + "\n</agent-message>\n\nThe agent finished.",
            "the report says:\n> " + said + "\nok",
            "```\n" + said + "\n```",
        ):
            with self.subTest(prompt=prompt[:30]):
                event = {"hook_event_name": "UserPromptSubmit", "session_id": "s", "prompt": prompt}
                self.assertIsNone(self.handle(event))
        self.assertFalse(self.log.exists())

    def test_a_real_correction_beside_stripped_text_still_fires(self):
        said = CORRECTIONS[0]
        for prompt in (
            "<task-notification>done</task-notification>\n" + said,
            "> quoted line\n" + said,
            "```\ncode\n```\n" + said,
            "use ``` fences. " + said,
            "see ```bash ls\n" + said,
            '<cross-session-message from="a>b">x</cross-session-message> ' + said,
        ):
            with self.subTest(prompt=prompt[:30]):
                event = {"hook_event_name": "UserPromptSubmit", "session_id": "s", "prompt": prompt}
                self.assertIsNotNone(self.handle(event))

    def test_plain_prompt_is_silent(self):
        self.assertIsNone(self.handle({"hook_event_name": "UserPromptSubmit", "session_id": "s", "prompt": "hi"}))

    def test_commit_line_once_per_session(self):
        ev = {"hook_event_name": "PostToolUse", "session_id": "s", "tool_name": "Bash",
              "tool_input": {"command": FIX_COMMITS[0]}}
        self.assertIsNotNone(self.handle(ev))
        self.assertIsNone(self.handle(ev))

    def test_stop_blocks_once_then_never_for_the_same_trigger(self):
        t = _transcript([_user(CORRECTIONS[0], "u1"), _assistant_text("Fixed the dialog.", "a1")])
        ev = {"hook_event_name": "Stop", "session_id": "s", "transcript_path": t}
        self.assertEqual(self.handle(ev)["decision"], "block")
        self.assertIsNone(self.handle(ev))

    def test_final_reply_not_yet_in_transcript(self):
        # Stop can fire before the reply holding the Write-back line is flushed.
        t = _transcript([_user(CORRECTIONS[0], "u1")])
        ev = {"hook_event_name": "Stop", "session_id": "s", "transcript_path": t,
              "last_assistant_message": "Done.\nWrite-back: skill X, PR #40"}
        self.assertIsNone(self.handle(ev))
        self.assertIn("writeback-seen", self.log.read_text())

    def test_stop_hook_active_never_blocks(self):
        t = _transcript([_user(CORRECTIONS[0], "u1")])
        self.assertIsNone(self.handle({"hook_event_name": "Stop", "session_id": "s",
                                       "transcript_path": t, "stop_hook_active": True}))

    def test_write_back_line_resolves(self):
        t = _transcript([
            _user(CORRECTIONS[0], "u1"),
            _assistant_text("Done.\n\nWrite-back: ui-components PR #12 (remount fix + test)", "a1"),
        ])
        self.assertIsNone(fas.pending_trigger(t))

    def test_bold_write_back_line_resolves(self):
        t = _transcript([_user(CORRECTIONS[0], "u1"), _assistant_text("**Write-back:** none: local typo", "a1")])
        self.assertIsNone(fas.pending_trigger(t))

    def test_footer_forms_resolve(self):
        for text in ("Write-back: none: local typo",
                     "**Write-back:** none: local typo",
                     "> **Write-back:** skill X, PR #3\n>\n> **Recap:** done",
                     "Done.\n\n---\n\n> **Write-back:** skill X\n>\n> **Recap:** nothing waits",
                     "  _Write-back_: none: local"):
            with self.subTest(text=text[:30]):
                self.assertTrue(fas.has_marker(text))
        self.assertTrue(fas.has_marker(fas.FOOTER))

    def test_italic_footer_in_transcript_resolves(self):
        t = _transcript([_user(CORRECTIONS[0], "u1"), _assistant_text("ok\n_Write-back_: none: local", "a1")])
        self.assertIsNone(fas.pending_trigger(t))

    def test_footer_inside_a_code_fence_does_not_resolve(self):
        self.assertFalse(fas.has_marker("Template:\n```\n> **Write-back:** <what>\n```"))
        self.assertFalse(fas.has_marker("the Write-back: line goes last"))

    def test_fix_commit_after_write_back_is_pending(self):
        t = _transcript([
            _user(CORRECTIONS[0], "u1"),
            _assistant_text("Write-back: none: project-specific", "a1"),
            _assistant_bash(FIX_COMMITS[1], "a2"),
        ])
        self.assertEqual(fas.pending_trigger(t), "a2")

    def test_tool_results_meta_and_reminders_are_not_prompts(self):
        t = _transcript([
            {"type": "user", "uuid": "u1", "message": {"content": [
                {"type": "tool_result", "content": "From now on, remember to ..."}]}},
            _user("From now on use X", "u2", isMeta=True),
            _user("<system-reminder>Remember to merge.</system-reminder> what is this?", "u3"),
        ])
        self.assertIsNone(fas.pending_trigger(t))

    def test_quoted_and_fenced_corrections_do_not_arm_the_stop(self):
        said = CORRECTIONS[0]
        t = _transcript([
            _user("the report says:\n> " + said, "u1"),
            _user("```\n" + said + "\n```", "u2"),
            _user("[SYSTEM NOTIFICATION] " + said, "u3"),
        ])
        self.assertIsNone(fas.pending_trigger(t))
        t = _transcript([_user("<task-notification>x</task-notification>\n" + said, "u4")])
        self.assertEqual(fas.pending_trigger(t), "u4")

    def test_notifications_and_summaries_are_not_the_human(self):
        t = _transcript([
            _user("<task-notification>Root cause of the bleed was X</task-notification>", "u1"),
            _user("Root cause: the agent found it", "u2", turnOrigin="task_notification"),
            _user("Summary: the user said from now on use X", "u3", isCompactSummary=True),
            _user("I already told you about this", "u4", turnOrigin="peer"),
            # A subagent's hand-back, even without the meta marks the harness adds today.
            _user('<agent-message from="af5a917d9f7d435ae">\n[Subagent hand-back] '
                  "Root cause: the template.\n</agent-message>", "u5"),
        ])
        self.assertIsNone(fas.pending_trigger(t))

    def test_marker_in_code_fence_does_not_resolve(self):
        t = _transcript([_user(CORRECTIONS[0], "u1"),
                         _assistant_text("The format is:\n```\nWrite-back: none: <why>\n```", "a1")])
        self.assertEqual(fas.pending_trigger(t), "u1")

    def test_headless_session_never_blocks_but_logs_resolutions(self):
        t = _transcript([{"type": "system", "entrypoint": "sdk-cli"}, _user(CORRECTIONS[0], "u1")])
        self.assertIsNone(self.handle({"hook_event_name": "Stop", "session_id": "s", "transcript_path": t}))
        t2 = _transcript([_user(CORRECTIONS[0], "u1"), _assistant_text("Write-back: none: local", "a1")])
        self.assertIsNone(self.handle({"hook_event_name": "Stop", "session_id": "s2", "transcript_path": t2}))
        lines = [json.loads(raw) for raw in self.log.read_text().splitlines()]
        self.assertEqual([(e["event"], e["v"]) for e in lines], [("writeback-seen", 2)])

    def test_a_quiet_commit_that_succeeded_is_a_trigger(self):
        """``git commit -q`` prints nothing on success; its failures still print."""
        ev = {"hook_event_name": "PostToolUse", "session_id": "q", "tool_name": "Bash",
              "tool_input": {"command": 'git commit -q -m "fix: keep focus"'},
              "tool_response": {"stdout": "", "stderr": "", "interrupted": False}}
        self.assertIsNotNone(self.handle(ev))
        for out, err in (
            ("On branch main\nnothing to commit, working tree clean", ""),
            ("On branch main\nnothing added to commit but untracked files present", ""),
            ("", "error: pathspec 'x' did not match any file(s) known to git"),
            ("", "fatal: not a git repository (or any of the parent directories): .git"),
        ):
            with self.subTest(out=out or err):
                ev2 = dict(ev, session_id="q-" + str(len(out + err)),
                           tool_response={"stdout": out, "stderr": err})
                self.assertIsNone(self.handle(ev2))
        # A pre-commit hook's chatter on stderr does not hide a quiet commit that was made...
        ev3 = dict(ev, session_id="q3", tool_response={"stdout": "", "stderr": "ruff....Passed\n"})
        self.assertIsNotNone(self.handle(ev3))
        # ...and its rejection, in a command that still exits 0, is not a commit.
        ev4 = dict(ev, session_id="q4", tool_input={"command": 'git commit -qam "fix: x" || true'},
                   tool_response={"stdout": "", "stderr": "ruff.....................Failed\n- hook id: ruff"})
        self.assertIsNone(self.handle(ev4))
        self.assertIsNotNone(self.handle(dict(ev4, session_id="q5", tool_response={"stdout": "", "stderr": ""})))

    def test_a_command_that_only_mentions_a_fix_commit_is_not_one(self):
        """Without git's [branch sha] line, only a quiet commit counts as made."""
        for command in (
            "rg -n 'git commit -m \"fix' hooks/",
            "echo git commit -m 'fix: x'",
            'git commit -m "fix: x" --dry-run -q',
            'git commit -q --dry-run -m "fix: x"',
            "echo \"git commit -q -m 'fix: x'\"",
            "cat notes.md | grep \"git commit -q -m 'fix\"",
            'git commit -q -m "chore: x"; git log -1 --grep "git commit -m \'fix: y\'"',
            "git commit -qm \"docs: explain git commit -m 'fix: y'\"",
            "gh issue comment 5 --body-file - <<'EOF'\nTo reproduce:\ngit commit -qm \"fix: x\"\nEOF",
            "cat > notes.md <<'EOF'\ngit add -A && git commit -qm 'fix: y'\nEOF",
            "gh pr create --body \"Steps:\ngit commit -qm 'fix: z'\n\"",
            "# git commit -qm 'fix: a comment'\nls",
        ):
            with self.subTest(command=command):
                ev = {"hook_event_name": "PostToolUse", "session_id": command, "tool_name": "Bash",
                      "tool_input": {"command": command}, "tool_response": {"stdout": "", "stderr": ""}}
                self.assertIsNone(self.handle(ev))
        self.assertFalse(self.log.exists())

    def test_every_fix_commit_is_logged_and_the_line_comes_once(self):
        """The log counts every fix commit (a write-back is logged once for several, so the
        written-back ratio errs low, never high); the line is injected once per session."""
        ev = {"hook_event_name": "PostToolUse", "session_id": "once", "tool_name": "Bash",
              "tool_input": {"command": FIX_COMMITS[0]},
              "tool_response": {"stdout": "[main 1a2b3c4] fix: keep focus\n", "stderr": ""}}
        self.assertIsNotNone(self.handle(ev))
        self.assertIsNone(self.handle(ev))
        events = [json.loads(line)["event"] for line in self.log.read_text().splitlines()]
        self.assertEqual(events, ["trigger-fix-commit", "trigger-fix-commit"])

    def test_git_options_before_commit_are_read(self):
        for command in ('git -c user.name=x commit -m "fix: y"', 'git -C d -c k=v commit -qm "fix: y"'):
            with self.subTest(command=command):
                self.assertTrue(fas.is_fix_commit(command))

    def test_fix_commits_after_quotes_prefixes_and_lines_are_read(self):
        """Shapes from real sessions: a multi-line string or an apostrophe before the commit,
        a prefix before git, a continued line."""
        for command in (
            'python3 -c "\nimport x\nx.run()\n" && git add -A && git commit -q -m "fix: harden"',
            "sed -i '' '3i\\\nline' f && git commit -qam \"Fix the order\"",
            'gh issue comment 9 --body "reverting the PR\'s squash commit." && git commit -q -m "fix: items"',
            "echo $'it\\'s' && git commit -qm 'fix: y'",
            'GIT_EDITOR=true git commit -qm "fix: y"',
            'env X=1 nice -n 10 git commit -qm "fix: y"',
            'if true; then git commit -qm "fix: y"; fi',
            '(cd x && git commit -qm "fix: y")',
            '/usr/bin/git --git-dir=.git commit -qm "fix: y"',
            'git commit -q \\\n  -m "fix: y"',
            'git commit -m "fix: y" -q',
            "git commit -q -F - <<'EOF'\nfix: y\n\nbody\nEOF",
            'git commit -q -m "$(cat <<\'EOF\'\nfix: y\n\nbody\nEOF\n)"',
        ):
            with self.subTest(command=command):
                self.assertTrue(fas.is_fix_commit(command))
                self.assertTrue(fas._quiet_commit(command))

    def test_a_dry_run_on_a_continued_line_is_not_a_commit(self):
        self.assertFalse(fas._quiet_commit('git commit -q \\\n  --dry-run -m "fix: y"'))

    def test_a_long_run_of_mentions_stays_fast(self):
        start = time.monotonic()
        fas.is_fix_commit("git commit " * 20000)
        self.assertLess(time.monotonic() - start, 2.0)

    def test_long_blobs_and_many_calls_stay_fast(self):
        for command in ('echo "' + '{\\"a\\":1}' * 20000 + '" && git commit -qm "fix: y"',
                        '"a"' * 100000 + " commit",
                        'git commit -q\n' * 3000):
            start = time.monotonic()
            fas.is_fix_commit(command)
            self.assertLess(time.monotonic() - start, 2.0)

    def test_here_strings_shifts_and_other_heredoc_forms(self):
        for command in ('cat <<< hi\ngit commit -m "fix: x"',
                        'wc -l <<<"abc"\ngit commit -m "fix: x"',
                        'echo $((1<<3))\ngit commit -m "fix: x"',
                        "cat <<\\EOF\nit's here\nEOF\ngit commit -m \"fix: x\"",
                        "cat <<'EOF'\r\nbody\r\nEOF\r\ngit commit -m \"fix: x\""):
            with self.subTest(command=command):
                self.assertTrue(fas.is_fix_commit(command))

    def test_an_assignment_before_a_separator_is_not_a_prefix(self):
        for command in ("PAGER=cat;echo git commit -m 'fix: x'",
                        "X=1&&echo git commit -q -m 'fix: x'",
                        "A=$(echo git commit -q -m 'fix: x')",
                        "cd=1;printf git commit -q -m fix:x",
                        'git -c a=b;echo commit -m "fix: x"'):
            with self.subTest(command=command):
                self.assertFalse(fas.is_fix_commit(command))

    def test_adversarial_one_liners_stay_fast(self):
        for command in ("A=x;" * 32000 + " git commit -m 'fix: a'",
                        "git commit -q;" * 16000,
                        "$(git commit -m 'fix: a' -m b " * 4000 + ";" * 16000 + ")" * 4000):
            start = time.monotonic()
            fas.is_fix_commit(command)
            self.assertLess(time.monotonic() - start, 2.0)

    def test_final_verification_shapes(self):
        for command in ('echo "bits: $((1 << n))"; ls\ngit commit -m "fix: x"',
                        'git -C "$(pwd)" commit -m "fix: x"', 'git -C $(pwd) commit -m "fix: x"',
                        'D=$(date) git commit -m "fix: x"'):
            with self.subTest(command=command):
                self.assertTrue(fas.is_fix_commit(command))
        self.assertFalse(fas.is_fix_commit('git commit;git tag -a v1 -m "fix release"'))
        start = time.monotonic()
        fas.is_fix_commit("(git commit " * 20000 + "x;" * 80000)
        self.assertLess(time.monotonic() - start, 2.0)

    def test_shifts_by_a_variable_and_other_heredoc_messages(self):
        for command in ('echo $((1<<n))\ngit commit -m "fix: x"',
                        'echo $(( a << bits ))\ngit commit -m "fix: x"',
                        "git commit -F - <<\\EOF\nfix: x\nEOF",
                        "git commit -F - <<'MSG'\nfix: x\nMSG",
                        'git commit -m "$(cat <<\\EOF\nfix: x\nEOF\n)"'):
            with self.subTest(command=command):
                self.assertTrue(fas.is_fix_commit(command))

    def test_flags_after_a_heredoc_message_are_the_commits_own(self):
        msg = 'git commit -q -m "$(cat <<\'EOF\'\nfix: x\n\nbody; more)\nEOF\n)"'
        self.assertTrue(fas._quiet_commit(msg))
        self.assertFalse(fas._quiet_commit(msg + " --dry-run"))
        self.assertTrue(fas._quiet_commit(msg.replace("commit -q", "commit") + " --quiet"))

    def test_a_quiet_helper_run_does_nothing_at_all(self):
        """crowsnest's ``claude -p`` synthesiser quotes the owner and runs with the quiet variable."""
        prompt = {"hook_event_name": "UserPromptSubmit", "session_id": "h", "prompt": CORRECTIONS[0]}
        commit = {"hook_event_name": "PostToolUse", "session_id": "h", "tool_name": "Bash",
                  "tool_input": {"command": FIX_COMMITS[0]}}
        stop = {"hook_event_name": "Stop", "session_id": "h",
                "transcript_path": _transcript([_user(CORRECTIONS[0], "u1")])}
        with mock.patch.dict(os.environ, {fas.QUIET_ENV: "1"}):
            for ev in (prompt, commit, stop):
                self.assertIsNone(self.handle(ev))
        self.assertFalse(self.log.exists())
        for value in ("0", "true", ""):  # crowsnest reads only "1" as quiet; so does this hook
            with self.subTest(value=value), mock.patch.dict(os.environ, {fas.QUIET_ENV: value}):
                self.assertIsNotNone(self.handle(prompt))

    def test_a_headless_run_in_a_scratch_folder_outside_git_is_a_helper_run(self):
        tmp = Path(tempfile.mkdtemp())
        scratch, repo = tmp / "crowsnest-action-x", tmp / "clone"
        (repo / ".git").mkdir(parents=True)
        (repo / "sub").mkdir()
        scratch.mkdir()
        link = Path(tempfile.mkdtemp()) / "tmp-link"
        link.symlink_to(tmp)  # a temp root reached through a symlink (/tmp -> /private/tmp)
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"}):
            self.assertTrue(fas._is_helper_run({"cwd": str(scratch)}, temp_roots=[tmp]))
            self.assertTrue(fas._is_helper_run({"cwd": str(scratch)}, temp_roots=[link]))
            self.assertTrue(fas._is_helper_run({"cwd": str(link / scratch.name)}, temp_roots=[tmp]))
            self.assertFalse(fas._is_helper_run({"cwd": str(repo / "sub")}, temp_roots=[tmp]))
            self.assertFalse(fas._is_helper_run({"cwd": str(HERE)}, temp_roots=[tmp]))
            self.assertFalse(fas._is_helper_run({}, temp_roots=[tmp]))
            with mock.patch.object(fas, "_temp_roots", return_value=[str(tmp)]):
                ev = {"hook_event_name": "UserPromptSubmit", "session_id": "t", "cwd": str(scratch),
                      "prompt": CORRECTIONS[0]}
                self.assertIsNone(self.handle(ev))
                self.assertIsNotNone(self.handle(dict(ev, cwd=str(repo))))

    def test_an_interactive_session_in_its_scratchpad_is_not_silenced(self):
        """The event's cwd is where the session is now: an interactive one may sit in a scratchpad."""
        tmp = Path(tempfile.mkdtemp())
        scratch = tmp / "scratchpad"
        scratch.mkdir()
        self.assertFalse(fas._is_helper_run({"cwd": str(scratch)}, temp_roots=[tmp]))
        with mock.patch.object(fas, "_temp_roots", return_value=[str(tmp)]):
            t = _transcript([_user(CORRECTIONS[0], "u1")])
            out = self.handle({"hook_event_name": "Stop", "session_id": "sp", "cwd": str(scratch),
                               "transcript_path": t})
            self.assertEqual(out["decision"], "block")

    def test_failed_commit_is_not_a_trigger(self):
        ev = {"hook_event_name": "PostToolUse", "session_id": "s", "tool_name": "Bash",
              "tool_input": {"command": FIX_COMMITS[0]},
              "tool_response": {"stdout": "nothing to commit, working tree clean", "stderr": ""}}
        self.assertIsNone(self.handle(ev))
        ev["tool_response"]["stdout"] = "[main 1a2b3c4] fix: keep focus\n 1 file changed"
        self.assertIsNotNone(self.handle(ev))

    def test_compaction_resets(self):
        t = _transcript([_user(CORRECTIONS[0], "u1"), {"type": "system", "subtype": "compact_boundary"}])
        self.assertIsNone(fas.pending_trigger(t))

    def test_missing_transcript_is_silent(self):
        self.assertIsNone(self.handle({"hook_event_name": "Stop", "session_id": "s",
                                       "transcript_path": "/nonexistent.jsonl"}))


class Settings(unittest.TestCase):
    def test_missing_file_gives_the_defaults(self):
        self.assertEqual(fas.load_settings("/nonexistent/fix-at-source.json"), fas.DEFAULTS)

    def test_file_overrides_some_keys_and_ignores_comments(self):
        f = Path(tempfile.mkdtemp()) / "s.json"
        f.write_text(json.dumps({"principal_model": "a-model", "hold_days": 3, "_comment": "x"}))
        s = fas.load_settings(f)
        self.assertEqual((s["principal_model"], s["hold_days"], s["adversary"]), ("a-model", 3, "contradictor"))
        self.assertNotIn("_comment", s)

    def test_bad_values_fall_back_to_the_default(self):
        f = Path(tempfile.mkdtemp()) / "s.json"
        f.write_text(json.dumps({"event_log": None, "skill": 3, "hold_days": "7", "adversary": "x"}))
        s = fas.load_settings(f)
        self.assertEqual((s["event_log"], s["skill"], s["hold_days"], s["adversary"]),
                         (fas.DEFAULTS["event_log"], fas.DEFAULTS["skill"], 7, "x"))
        self.assertEqual(fas.invalid_settings(f), ["event_log", "hold_days", "skill"])

    def test_bad_json_gives_the_defaults(self):
        f = Path(tempfile.mkdtemp()) / "s.json"
        f.write_text("{not json")
        self.assertEqual(fas.load_settings(f), fas.DEFAULTS)

    def test_env_names_the_file(self):
        os.environ[fas.SETTINGS_ENV] = "/x/y.json"
        try:
            self.assertEqual(str(fas.settings_path()), "/x/y.json")
        finally:
            del os.environ[fas.SETTINGS_ENV]


class Digest(unittest.TestCase):
    def setUp(self):
        self.settings = _settings(digest=str(Path(tempfile.mkdtemp()) / "sub" / "landed.jsonl"))
        self.row = {"repo": "acme/skills", "pr": "https://example.org/pr/1", "rule": "link issues",
                    "origin": "skill gap", "why": "a session left a bare reference", "revert": "git revert abc"}

    def test_add_then_list(self):
        fas.digest_add(dict(self.row, reviewers=["a-model", "contradictor"]), settings=self.settings)
        rows = fas.digest_rows(settings=self.settings)
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["v"], rows[0]["decided_by"], rows[0]["reviewers"]),
                         (1, "review", ["a-model", "contradictor"]))
        self.assertEqual(len(fas.digest_rows(settings=self.settings, days=1)), 1)
        self.assertEqual(len(fas.digest_rows(settings=self.settings, days=0)), 0)

    def test_incomplete_row_is_refused(self):
        with self.assertRaises(ValueError):
            fas.digest_add(dict(self.row, revert=""), settings=self.settings)

    def test_cli_add(self):
        out = io.StringIO()
        args = ["digest", "add", "--decided-by", "expiry"]
        for k, v in self.row.items():
            args += ["--" + k, v]
        self.assertEqual(fas.cli(args, settings=self.settings, stdout=out), 0)
        self.assertEqual(json.loads(out.getvalue())["decided_by"], "expiry")

    def test_missing_digest_lists_nothing(self):
        self.assertEqual(fas.digest_rows(settings=self.settings), [])


class Held(unittest.TestCase):
    def fake_gh(self, prs, code=0):
        calls = []

        def run(cmd, **kw):
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, code, json.dumps(prs), "boom")
        return run, calls

    def test_only_prs_older_than_hold_days(self):
        old = (fas._now() - fas.timedelta(days=9)).strftime("%Y-%m-%dT%H:%M:%SZ")
        new = (fas._now() - fas.timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        prs = [{"url": "u1", "title": "t1", "repository": {"nameWithOwner": "a/b"}, "createdAt": new},
               {"url": "u2", "title": "t2", "repository": {"nameWithOwner": "a/c"}, "createdAt": old}]
        run, calls = self.fake_gh(prs)
        out = fas.held_overdue(settings=_settings(), run=run)
        self.assertEqual([p["url"] for p in out], ["u2"])
        self.assertEqual(out[0]["age_days"], 9)
        self.assertIn("write-back:held", calls[0])
        self.assertIn("@me", calls[0])

    def test_gh_failure_raises(self):
        run, _ = self.fake_gh([], code=1)
        with self.assertRaises(RuntimeError):
            fas.held_overdue(settings=_settings(), run=run)


def _git_at_least(major, minor):
    try:
        found = re.search(r"(\d+)\.(\d+)", subprocess.run(["git", "--version"], capture_output=True, text=True).stdout)
    except OSError:
        return False
    return bool(found) and (int(found.group(1)), int(found.group(2))) >= (major, minor)


class Retire(unittest.TestCase):
    def setUp(self):
        d = Path(tempfile.mkdtemp())
        self.settings = _settings(digest=str(d / "landed.jsonl"), event_log=str(d / "events.jsonl"))
        self.digest, self.log = d / "landed.jsonl", d / "events.jsonl"
        self.said, self.asked = [], []  # what retire says; the hosts ssh -G was asked about
        patcher = mock.patch.object(fas, "_say", self.said.append)  # what retire says goes here, not to stderr
        patcher.start()
        self.addCleanup(patcher.stop)

    def ago(self, days, *, local=False):
        when = fas._now() - fas.timedelta(days=days)
        return _local_naive(when) if local else when.strftime("%Y-%m-%dT%H:%M:%SZ")

    def write(self, path, rows):
        path.write_text("".join(json.dumps(r) + "\n" for r in rows) + "not json\n")

    def git_repo(self, commits, *, remote="git@github.com:acme/_private.git"):
        """A checkout with ``commits`` (message, days ago) and ``remote`` as its origin."""
        repo = Path(tempfile.mkdtemp())
        env = dict(os.environ, GIT_AUTHOR_NAME="a", GIT_AUTHOR_EMAIL="a@example.com", GIT_COMMITTER_NAME="a",
                   GIT_COMMITTER_EMAIL="a@example.com", GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        git = lambda *a, **kw: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True,  # noqa: E731
                                              text=True, env=dict(env, **kw))
        git("init", "-q")
        if remote:
            git("remote", "add", "origin", remote)
        for message, days in commits:
            when = (fas._now() - fas.timedelta(days=days)).astimezone(fas.timezone(fas.timedelta(hours=-5)))
            stamp = when.strftime("%Y-%m-%dT%H:%M:%S%z")
            git("commit", "-q", "--allow-empty", "--cleanup=verbatim", "-m", message, GIT_AUTHOR_DATE=stamp,
                GIT_COMMITTER_DATE=stamp)
        self.git = git
        return repo

    def test_old_write_backs_with_the_triggers_since(self):
        self.write(self.digest, [
            {"at": self.ago(100), "repo": "acme/skills", "pr": "u-old", "rule": "link issues", "origin": "skill gap"},
            {"at": self.ago(100), "repo": "acme/skills", "pr": "u-old", "rule": "link issues", "origin": "again"},
            {"at": self.ago(10), "repo": "acme/skills", "pr": "u-new", "rule": "recent", "origin": "x"},
            {"at": self.ago(-3), "repo": "acme/skills", "pr": "u-future", "rule": "f", "origin": "x"},
            {"repo": "acme/skills", "pr": "u-no-at", "rule": "f", "origin": "x"},
            {"at": 5, "repo": "acme/skills", "pr": "u-bad-at", "rule": "f", "origin": "x"},
            [1, 2], None, "a string",
        ])
        self.write(self.log, [
            {"ts": self.ago(120, local=True), "event": "trigger-prompt", "cwd": "/w/skills"},  # before it landed
            {"ts": self.ago(50, local=True), "event": "trigger-prompt", "strength": "strong", "cwd": "/w/skills"},
            {"ts": self.ago(40, local=True), "event": "trigger-prompt", "strength": "weak", "cwd": "/w/skills"},
            {"ts": self.ago(30, local=True), "event": "trigger-fix-commit", "cwd": "/w/other"},
            {"ts": self.ago(20, local=True), "event": "writeback-seen", "cwd": "/w/skills"},
        ])
        out = fas.retirement_candidates(settings=self.settings)
        self.assertEqual([(r["url"], r["source"], r["triggers_since"], r["origin"]) for r in out],
                         [("u-old", "digest", 2, "skill gap")])
        self.assertEqual(out[0]["age_days"], 100)
        self.assertEqual(fas.retirement_candidates(settings=dict(self.settings, retire_days=5))[-1]["url"], "u-new")

    @unittest.skipUnless(hasattr(time, "tzset"), "needs time.tzset")
    def test_the_cutoff_and_the_trigger_count_use_the_log_s_local_time(self):
        for tz in ("UTC", "America/New_York", "Asia/Kolkata"):
            with self.subTest(tz=tz), mock.patch.dict(os.environ, {"TZ": tz}):
                time.tzset()
                try:
                    self.write(self.digest, [
                        {"at": self.ago(90), "repo": "a/b", "pr": "u-90", "rule": "r", "origin": "o"},
                        {"at": self.ago(89), "repo": "a/b", "pr": "u-89", "rule": "r", "origin": "o"},
                    ])
                    landed = fas._now() - fas.timedelta(days=90)
                    self.write(self.log, [
                        {"ts": _local_naive(landed - fas.timedelta(minutes=1)), "event": "trigger-prompt"},
                        {"ts": _local_naive(landed + fas.timedelta(minutes=1)), "event": "trigger-prompt"},
                    ])
                    out = fas.retirement_candidates(settings=self.settings)
                    self.assertEqual([(r["url"], r["triggers_since"]) for r in out], [("u-90", 1)])
                finally:
                    os.environ.pop("TZ", None)
                    time.tzset()

    @unittest.skipUnless(hasattr(time, "tzset"), "needs time.tzset")
    def test_lines_of_both_versions_are_counted_at_their_own_time(self):
        with mock.patch.dict(os.environ, {"TZ": "Asia/Kolkata"}):
            time.tzset()
            try:
                landed = fas._now() - fas.timedelta(days=100)
                self.write(self.digest, [{"at": self.ago(100), "repo": "a/b", "pr": "u", "rule": "r", "origin": "o"}])
                before, after = landed - fas.timedelta(hours=1), landed + fas.timedelta(hours=1)
                utc = "%Y-%m-%dT%H:%M:%SZ"
                self.write(self.log, [{"ts": ts, "event": "trigger-fix-commit"} for ts in (
                    before.strftime(utc), after.strftime(utc), _local_naive(before), _local_naive(after),
                    "", "soon", None, 5, "0001-01-01T00:00:00", "9999-12-31T23:59:59-10:00")])
                (row,) = fas.retirement_candidates(settings=self.settings)
            finally:
                os.environ.pop("TZ", None)
                time.tzset()
        self.assertEqual(row["triggers_since"], 2)

    def test_a_rule_exactly_retire_days_old_is_listed_and_a_trigger_at_its_landing_counts(self):
        fixed = fas.datetime(2026, 12, 1, 12, 0, 0, tzinfo=fas.timezone.utc)
        with mock.patch.object(fas, "_now", return_value=fixed):
            at = fixed - fas.timedelta(days=90)
            self.write(self.digest, [{"at": at.strftime("%Y-%m-%dT%H:%M:%SZ"), "repo": "a/b", "pr": "u", "rule": "r",
                                      "origin": "o"}])
            self.write(self.log, [{"ts": _local_naive(at), "event": "trigger-prompt"}])
            (row,) = fas.retirement_candidates(settings=self.settings)
        self.assertEqual((row["url"], row["triggers_since"]), ("u", 1))

    def test_origin_commits_are_read_from_local_checkouts_and_only_true_origin_lines_count(self):
        repo = self.git_repo([
            ("Write back the link rule\r\n\r\nOrigin: a bare reference in a reply\r\n", 200),
            ("Push to origin: main\n\nmentions Origin: in the middle of a line", 200),
            ("Lower case\n\norigin: not the marker", 200),
            ("Indented\n\n  Origin: quoted, not the marker", 200),
            ("Too recent\n\nOrigin: young", 10),
            ("Second rule\n\nsee Origin: mid-line\norigin: lower case\nOrigin: the marker line", 150),
        ])
        out = fas.retirement_candidates(settings=self.settings, repos=[str(repo)])
        self.assertEqual([(r["repo"], r["rule"], r["origin"], r["age_days"]) for r in out],
                         [("acme/_private", "Write back the link rule", "a bare reference in a reply", 200),
                          ("acme/_private", "Second rule", "the marker line", 150)])
        self.assertTrue(out[0]["at"].endswith("Z"))
        self.assertRegex(out[0]["url"], r"^https://github\.com/acme/_private/commit/[0-9a-f]{40}$")
        self.assertEqual(fas.retirement_candidates(settings=self.settings), [])  # no checkout named: none read

    def test_the_trigger_count_reads_the_log_as_the_hook_writes_it(self):
        for tz in ("UTC", "America/New_York", "Asia/Kolkata"):
            with self.subTest(tz=tz), mock.patch.dict(os.environ, {"TZ": tz}):
                time.tzset()
                try:
                    self.log.unlink(missing_ok=True) if self.log.exists() else None
                    real = fas._now()
                    fas.log({"cwd": "/w"}, "trigger-fix-commit", log_file=self.log)  # before the rule landed
                    landed = (real + fas.timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
                    self.write(self.digest, [{"at": landed, "repo": "a/b", "pr": "u", "rule": "r", "origin": "o"}])
                    with mock.patch.object(fas, "_now", return_value=real + fas.timedelta(days=91)):
                        (row,) = fas.retirement_candidates(settings=self.settings)
                    self.assertEqual(row["triggers_since"], 0)
                finally:
                    os.environ.pop("TZ", None)
                    time.tzset()

    def test_a_commit_that_lands_a_digest_row_counts_once_and_merges_are_skipped(self):
        repo = self.git_repo([("Link issues in replies (#5)\n\nOrigin: a bare reference", 120),
                              ("Same subject as the digest\n\nOrigin: o", 120)])
        self.git("checkout", "-q", "-b", "side")
        self.git("commit", "-q", "--allow-empty", "-m", "side work")
        self.git("checkout", "-q", "-")
        self.git("merge", "-q", "--no-ff", "side", "-m", "Merge side\n\nOrigin: in a merge body",
                 GIT_AUTHOR_DATE="2026-01-01T00:00:00+0000", GIT_COMMITTER_DATE="2026-01-01T00:00:00+0000")
        self.write(self.digest, [
            {"at": self.ago(120), "repo": "acme/_private", "pr": "https://github.com/acme/_private/pull/5",
             "rule": "link issues", "origin": "o"},
            {"at": self.ago(120), "repo": "acme/_private", "pr": "u2", "rule": "Same subject as the digest",
             "origin": "o"},
            {"at": self.ago(120), "repo": "a/b", "pr": ["not", "a", "string"], "rule": "odd", "origin": "o"},
            {"at": self.ago(120), "repo": "a/b", "rule": ["odd"], "origin": "o"},
        ])
        out = fas.retirement_candidates(settings=self.settings, repos=[str(repo)])
        self.assertEqual(sorted(r["source"] for r in out), ["digest"] * 4)

    def test_a_git_setting_or_variable_never_changes_what_is_read(self):
        other = self.git_repo([("Other\n\nOrigin: elsewhere", 100)], remote="https://github.com/acme/other")
        repo = self.git_repo([("Rule\n\nOrigin: o", 100)])
        self.git("config", "grep.patternType", "fixed")  # in repo, the checkout made last
        with mock.patch.dict(os.environ, {"GIT_DIR": str(other / ".git")}):
            (row,) = fas.retirement_candidates(settings=self.settings, repos=[str(repo)])
        self.assertEqual((row["repo"], row["origin"]), ("acme/_private", "o"))
        (repo / "sub").mkdir()
        with self.assertRaisesRegex(RuntimeError, "not the top folder"):
            fas.retirement_candidates(settings=self.settings, repos=[str(repo / "sub")])

    def test_the_default_branch_is_read_and_a_shallow_clone_is_refused(self):
        repo = self.git_repo([("Old rule\n\nOrigin: landed", 100), ("Newer\n\nOrigin: also landed", 95)])
        clones = Path(tempfile.mkdtemp())
        env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="a",
                   GIT_AUTHOR_EMAIL="a@example.com", GIT_COMMITTER_NAME="a", GIT_COMMITTER_EMAIL="a@example.com",
                   GIT_AUTHOR_DATE="2026-01-01T00:00:00+0000", GIT_COMMITTER_DATE="2026-01-01T00:00:00+0000")
        sh = lambda *a: subprocess.run(["git", *a], check=True, capture_output=True, env=env)  # noqa: E731
        sh("clone", "-q", str(repo), str(clones / "full"))
        sh("-C", str(clones / "full"), "checkout", "-q", "-b", "feature")
        sh("-C", str(clones / "full"), "commit", "-q", "--allow-empty", "-m", "Not landed\n\nOrigin: a feature branch")
        rows = fas.retirement_candidates(settings=self.settings, repos=[str(clones / "full")])
        self.assertEqual(sorted(r["origin"] for r in rows), ["also landed", "landed"])
        sh("clone", "-q", "--depth", "1", "file://" + str(repo), str(clones / "shallow"))
        with self.assertRaisesRegex(RuntimeError, "shallow"):
            fas.retirement_candidates(settings=self.settings, repos=[str(clones / "shallow")])

    @unittest.skipUnless(shutil.which("ssh-keygen") and _git_at_least(2, 34), "needs ssh-keygen and git 2.34+ to sign")
    def test_a_signed_commit_is_read_when_the_log_shows_signatures(self):
        repo, keys = self.git_repo([]), Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, keys, True)
        key = keys / "signing-key"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True,
                       stdin=subprocess.DEVNULL, timeout=60)
        (keys / "allowed").write_text("a@example.com " + (keys / "signing-key.pub").read_text())
        for k, v in (("gpg.format", "ssh"), ("user.signingkey", str(key)), ("log.showSignature", "true"),
                     ("gpg.ssh.allowedSignersFile", str(keys / "allowed"))):
            self.git("config", k, v)
        stamp = "2026-01-01T10:00:00+0000"
        self.git("commit", "-q", "-S", "--allow-empty", "-m", "Signed rule\n\nOrigin: signed",
                 GIT_AUTHOR_DATE=stamp, GIT_COMMITTER_DATE=stamp)
        self.assertIn("ignature", self.git("log", "-1").stdout)  # the log does print signature notes here
        (row,) = fas.retirement_candidates(settings=self.settings, repos=[str(repo)])
        self.assertEqual(row["origin"], "signed")

    def test_paths_with_spaces_and_two_rules_in_one_pr(self):
        repo = self.git_repo([("Rule\n\nOrigin: o", 100)])
        spaced = Path(tempfile.mkdtemp()) / "with space"
        repo.rename(spaced)
        (row,) = fas.retirement_candidates(settings=self.settings, repos=[str(spaced)])
        self.assertEqual(row["origin"], "o")
        self.write(self.digest, [{"at": self.ago(100 - i), "repo": "a/b", "pr": "u", "rule": r, "origin": "o"}
                                 for i, r in enumerate(("rule one", "rule two", "rule two"))])  # a retried add
        self.assertEqual([r["rule"] for r in fas.retirement_candidates(settings=self.settings)],
                         ["rule one", "rule two"])
        self.assertIsNone(fas._GITHUB_REMOTE.search("https://evil.example/notgithub.com/o/n"))
        self.assertEqual(fas._GITHUB_REMOTE.search("https://x:t@github.com/o/n.git").group(1), "o/n")

    def test_a_path_with_a_tilde_is_expanded(self):
        repo = self.git_repo([("Rule\n\nOrigin: o", 100)])
        with mock.patch.dict(os.environ, {"HOME": str(repo.parent)}):
            (row,) = fas.retirement_candidates(settings=self.settings, repos=["~/" + repo.name])
        self.assertEqual(row["origin"], "o")

    def test_bad_inputs_are_an_exit_code_not_a_traceback(self):
        def no_git(cmd, **kw):
            raise FileNotFoundError("git")
        self.write(self.log, [[1, 2], {"ts": self.ago(1, local=True), "event": "trigger-fix-commit"}])
        cases = [(["retire", "--repo", "/x"], self.settings, no_git),
                 (["retire"], dict(self.settings, retire_repos=[None]), subprocess.run),
                 (["retire", "--repo", ""], self.settings, subprocess.run),
                 (["retire"], dict(self.settings, retire_days=10 ** 9), subprocess.run)]
        for argv, settings, run in cases:
            with self.subTest(argv=argv), mock.patch.object(sys, "stderr", io.StringIO()) as err:
                self.assertEqual(fas.cli(argv, settings=settings, run=run, stdout=io.StringIO()), 2)
                self.assertIn("retire: ", err.getvalue())
        self.assertEqual(fas.retirement_candidates(settings=self.settings), [])  # a list in the log is skipped

    def test_a_checkout_off_github_is_named_by_its_path(self):
        repo = self.git_repo([("Rule\n\nOrigin: o", 100)], remote=None)
        (row,) = fas.retirement_candidates(settings=self.settings, repos=[str(repo)])
        self.assertEqual(row["repo"], os.path.realpath(repo))  # the real path: a temp folder may sit behind a symlink
        self.assertRegex(row["url"], r"^[0-9a-f]{40}$")

    def test_a_checkout_that_cannot_be_read_is_an_error_not_an_empty_list(self):
        missing = str(Path(tempfile.mkdtemp()) / "gone")
        with self.assertRaises(RuntimeError):
            fas.retirement_candidates(settings=self.settings, repos=[missing])
        err = io.StringIO()
        with mock.patch.object(sys, "stderr", err):
            self.assertEqual(fas.cli(["retire", "--repo", missing], settings=self.settings, stdout=io.StringIO()), 2)
        self.assertIn("retire: ", err.getvalue())
        self.assertIn("not the top folder", err.getvalue())

    # --- #121: the branch read, one commit per digest row, remotes, and what the mutants missed ---

    def stamp(self, days):
        return (fas._now() - fas.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S+0000")

    def commit(self, message, days, *, author_days=None):
        self.git("commit", "-q", "--allow-empty", "--cleanup=verbatim", "-m", message,
                 GIT_AUTHOR_DATE=self.stamp(days if author_days is None else author_days),
                 GIT_COMMITTER_DATE=self.stamp(days))

    def retire(self, repo, **kw):
        said = []
        rows = fas.retirement_candidates(settings=self.settings, repos=[str(repo)], say=said.append, **kw)
        return rows, said

    def test_without_origin_head_main_or_master_is_read_and_said(self):
        repo = self.git_repo([("Landed\n\nOrigin: on master", 100)])  # git init + remote add: no origin/HEAD
        self.git("checkout", "-q", "-b", "feature")
        self.commit("Not landed\n\nOrigin: on a feature branch", 100)
        rows, said = self.retire(repo)
        self.assertEqual([r["origin"] for r in rows], ["on master"])
        self.assertEqual(len(said), 1)
        self.assertIn("master is read", said[0])
        self.assertNotIn("set-head", said[0])  # a local branch: no origin to set a head for
        self.git("branch", "-q", "-m", "master", "trunk")  # neither main nor master: the current branch
        rows, said = self.retire(repo)
        self.assertEqual(sorted(r["origin"] for r in rows), ["on a feature branch", "on master"])
        self.assertIn("(HEAD)", said[0])

    def test_a_fetched_remote_branch_comes_before_a_local_one(self):
        upstream = self.git_repo([("Landed\n\nOrigin: pushed", 100)])
        repo = self.git_repo([], remote=str(upstream))
        self.git("fetch", "-q", "origin")
        self.git("update-ref", "--no-deref", "-d", "refs/remotes/origin/HEAD")  # as a fetch leaves it before git 2.48
        self.git("checkout", "-q", "-B", "master", "origin/master")
        self.commit("Unpushed\n\nOrigin: only here", 100)
        rows, said = self.retire(repo)
        self.assertEqual([r["origin"] for r in rows], ["pushed"])
        self.assertIn("origin/master is read", said[0])
        self.assertIn("set-head", said[0])
        self.git("remote", "set-head", "origin", "master")
        self.assertEqual(self.retire(repo)[1], [])  # origin/HEAD: nothing to say

    def test_a_digest_row_takes_one_commit_the_closest_in_time(self):
        repo = self.git_repo([("Link issues\n\nOrigin: first time", 150), ("Link issues\n\nOrigin: again", 100)])
        row = {"at": self.ago(149), "repo": "acme/_private", "pr": "u", "rule": "Link issues", "origin": "o"}
        self.write(self.digest, [row, row])  # a retried add counts once
        rows, _ = self.retire(repo)
        self.assertEqual(sorted((r["source"], r["origin"]) for r in rows), [("commit", "again"), ("digest", "o")])

    def test_a_young_commit_still_lands_its_row(self):
        repo = self.git_repo([("Link issues\n\nOrigin: long ago", 200), ("Link issues\n\nOrigin: lately", 10)])
        self.write(self.digest, [{"at": self.ago(10), "repo": "acme/_private", "pr": "u", "rule": "Link issues",
                                  "origin": "o"}])
        rows, _ = self.retire(repo)
        self.assertEqual([(r["source"], r["origin"]) for r in rows], [("commit", "long ago")])

    def test_rows_and_commits_pair_by_time_whatever_the_order_of_the_rows(self):
        repo = self.git_repo([("Rule\n\nOrigin: a", 280), ("Rule\n\nOrigin: b", 225), ("Rule\n\nOrigin: c", 160)])
        rows = [{"at": self.ago(d), "repo": "acme/_private", "pr": f"u{d}", "rule": "Rule", "origin": "o"}
                for d in (220, 226)]
        left = []
        for order in (rows, rows[::-1]):
            self.write(self.digest, order)
            left.append([r["origin"] for r in self.retire(repo)[0] if r["source"] == "commit"])
        self.assertEqual(left[0], left[1])
        self.assertEqual(len(left[0]), 1)

    def ssh_says(self, hosts):
        """A ``run`` that answers ``ssh -G <alias>`` from ``hosts`` and runs everything else."""
        def run(cmd, **kw):
            if cmd[:2] == ["ssh", "-G"]:
                self.assertEqual((cmd[2], kw.get("timeout")), ("--", 10))
                self.asked.append(cmd[3])
                return subprocess.CompletedProcess(cmd, 0, f"user git\nhostname {hosts.get(cmd[3], cmd[3])}\n", "")
            return subprocess.run(cmd, **kw)
        return run

    def test_a_host_alias_and_another_case_still_match_the_digest(self):
        row = {"at": self.ago(100), "repo": "acme/_private", "pr": "u", "rule": "Rule", "origin": "o"}
        self.write(self.digest, [row])
        run = self.ssh_says({"github-work": "GitHub.com", "gh443": "ssh.github.com"})
        for remote in ("git@github-work:acme/_private.git", "git@github.com:Acme/_Private.git",
                       "ssh://git@github-work:22/acme/_private.git", "github-work:acme/_private",
                       "https://GitHub.com/acme/_private", "ssh://git@ssh.github.com:443/acme/_private.git",
                       "git@gh443:acme/_private.git", "ssh://git@github.com:22/acme/_private",
                       "git+ssh://git@github.com/acme/_private", "https://user:tok@github.com/acme/_private.git/",
                       "github.com:acme/_private", "git@ssh.github.com:acme/_private", "git@github.com:/acme/_private",
                       "git://github.com/acme/_private", "http://github.com/acme/_private",
                       "ssh+git://git@github.com/acme/_private"):
            with self.subTest(remote=remote):
                repo = self.git_repo([("Rule\n\nOrigin: o", 100)], remote=remote)
                self.asked = []
                rows, _ = self.retire(repo, run=run)
                self.assertEqual([r["source"] for r in rows], ["digest"])
                self.assertFalse({"github.com", "ssh.github.com"} & set(self.asked))  # known by name, never asked

    def test_a_host_that_is_not_github_is_named_by_its_path(self):
        run = self.ssh_says({"gitserver": "git.example.org"})
        for remote in ("git@gitserver:acme/_private.git", "git@gitlab.com:acme/_private.git", "C:repos/n",
                       "ssh://host/~user/repo", "/srv/git/acme/_private.git", "https://gitlab.com/acme/_private.git",
                       "https://evil.org/github.com/acme/_private.git", "ssh://git@evil.org/github.com/acme/_private",
                       "file:///srv/github.com/acme/_private.git", "/srv/mirrors/github.com/acme/_private.git",
                       "git@notgithub.com:acme/_private.git", "git@ssh.github.com.evil.org:acme/_private.git",
                       "github.com/acme/_private", "git@github.com/acme/_private", "file://github.com/acme/_private",
                       "evil.org:x@github.com:acme/_private", "https://evil.invalid#@github.com/acme/_private",
                       "https://evil.org?@github.com/acme/_private"):
            with self.subTest(remote=remote):
                repo = self.git_repo([("Rule\n\nOrigin: o", 100)], remote=remote)
                (row,), said = self.retire(repo, run=run)
                self.assertEqual(row["repo"], os.path.realpath(repo))
                self.assertRegex(row["url"], r"^[0-9a-f]{40}$")  # never a made-up GitHub page
                alias = [line for line in said if "is not GitHub's" in line]
                self.assertEqual(bool(alias), remote.startswith("git@gitserver"))  # only an alias is worth a line

    def test_ssh_that_cannot_run_means_not_github(self):
        for error in (FileNotFoundError("ssh"), subprocess.TimeoutExpired("ssh", 10)):
            def run(cmd, **kw):
                if cmd[0] == "ssh":
                    raise error
                return subprocess.run(cmd, **kw)
            said = []
            self.assertIsNone(fas._github_repo("git@github-work:o/n.git", run=run, say=said.append))
            self.assertIn("ssh -G did not say", said[0])
            self.assertEqual(fas._github_repo("git@github.com:o/n.git", run=run), "o/n")
        failed = subprocess.CompletedProcess([], 255, "hostname github.com\n", "")
        self.assertIsNone(fas._github_repo("git@gh:o/n.git", run=lambda cmd, **kw: failed))

    def test_a_commit_message_that_is_not_utf8_hides_nothing(self):
        repo = self.git_repo([("Rule\n\nOrigin: o", 100)])
        # written as an object: ``git commit`` would convert latin-1 to UTF-8 itself
        tree, head = self.git("rev-parse", "HEAD^{tree}").stdout.strip(), self.git("rev-parse", "HEAD").stdout.strip()
        stamp = int((fas._now() - fas.timedelta(days=100)).timestamp())
        raw = (f"tree {tree}\nparent {head}\nauthor a <a@example.com> {stamp} -0500\n"
               f"committer a <a@example.com> {stamp} -0500\n\n").encode() + "Caf\xe9 r\xe8gle\n\nOrigin: \xe9t\xe9\n".encode("latin-1")
        sha = subprocess.run(["git", "-C", str(repo), "hash-object", "-t", "commit", "-w", "--stdin"], input=raw,
                             capture_output=True, check=True).stdout.decode().strip()
        self.git("update-ref", "HEAD", sha)
        rows, _ = self.retire(repo)
        self.assertEqual(len(rows), 2)
        self.assertIn("Caf\ufffd", "".join(r["rule"] for r in rows))  # replaced, never fatal

    def test_the_origin_search_matches_bytes_whatever_the_locale(self):
        # macOS's regex finds nothing in a latin-1 message under a UTF-8 locale (#142): the log runs in C
        seen = []

        def run(cmd, **kw):
            seen.append((cmd, kw.get("env", {})))
            return subprocess.run(cmd, **kw)

        repo = self.git_repo([("Rule\n\nOrigin: o", 100)])
        with mock.patch.dict(os.environ, {"LC_ALL": "en_US.UTF-8", "LANG": "en_US.UTF-8"}):
            fas.origin_commits(repos=[str(repo)], run=run, say=lambda m: None)
        logs = [env for cmd, env in seen if "log" in cmd and "--grep" in cmd]
        self.assertEqual([env.get("LC_ALL") for env in logs], ["C"])
        others = [env for cmd, env in seen if "--grep" not in cmd]
        self.assertTrue(others and all(env.get("LC_ALL") == "en_US.UTF-8" for env in others))

    def test_a_remote_with_credentials_is_said_without_them(self):
        run = self.ssh_says({"gitserver": "git.example.org"})
        for remote, shown in (("ssh://user:" + SECRET + "@gitserver/acme/_private.git", "ssh://gitserver/acme/_private.git"),
                              ("ssh://user:" + SECRET + "@gitserver:2222/acme/_private", "ssh://gitserver:2222/acme/_private")):
            with self.subTest(remote=remote):
                said = []
                self.assertIsNone(fas._github_repo(remote, run=run, say=said.append))
                self.assertTrue(said and said[0].startswith(shown + ":"), said)
                self.assertNotIn(SECRET, said[0])

    def test_a_nul_in_a_path_is_a_clear_refusal_and_a_programming_error_is_not_swallowed(self):
        err = io.StringIO()
        with mock.patch.object(sys, "stderr", err):
            self.assertEqual(fas.cli(["retire", "--repo", "a\0b"], settings=self.settings, stdout=io.StringIO()), 2)
        self.assertIn("not a checkout path", err.getvalue())
        with mock.patch.object(fas, "retirement_candidates", side_effect=ValueError("a bug")):
            with self.assertRaises(ValueError):
                fas.cli(["retire"], settings=self.settings, stdout=io.StringIO())

    def test_a_password_holding_an_at_sign_is_not_said_in_part(self):
        run = self.ssh_says({"gitserver": "git.example.org"})
        said = []
        fas._github_repo("ssh://user:p@ss@gitserver/acme/_private", run=run, say=said.append)
        self.assertFalse([m for m in said if "p@ss" in m or "ss@" in m])
        self.assertEqual(fas._without_user("ssh://user:p@ss@gitserver/acme/_private"), "ssh://gitserver/acme/_private")
        self.assertEqual(fas._without_user("SSH://tok@host/o/r"), "SSH://host/o/r")

    def test_a_digest_byte_that_is_not_utf8_or_a_nul_in_the_log_path_is_no_traceback(self):
        self.digest.write_bytes(b'{"at": "2020-01-01T00:00:00Z", "repo": "a/b", "pr": "u", "rule": "caf\xe9", "origin": "o"}\n')
        out = io.StringIO()
        self.assertEqual(fas.cli(["retire"], settings=self.settings, stdout=out), 0)
        self.assertIn("caf\\ufffd", out.getvalue())
        nul = dict(self.settings, event_log="a\0b")
        with mock.patch.dict(os.environ, {"FIX_AT_SOURCE_LOG": ""}):
            self.assertEqual(fas.cli(["retire"], settings=nul, stdout=io.StringIO()), 0)

    def test_a_checkout_under_a_folder_name_that_is_not_utf8_is_read(self):
        if sys.platform == "darwin":  # APFS refuses such names
            self.skipTest("file names must be UTF-8 here")
        base = Path(tempfile.mkdtemp())
        odd = os.path.join(os.fsencode(base), b"caf\xe9")
        repo = self.git_repo([("Rule\n\nOrigin: o", 100)])
        os.rename(os.fsencode(repo), odd)
        rows, _ = self.retire(os.fsdecode(odd))
        self.assertEqual([r["origin"] for r in rows], ["o"])

    def test_an_alias_is_resolved_once(self):
        self.asked = []
        run = self.ssh_says({"github-work": "github.com"})
        repos = [self.git_repo([("Rule\n\nOrigin: o", 100 + n)], remote="git@github-work:acme/_private.git")
                 for n in range(2)]
        fas.retirement_candidates(settings=self.settings, repos=[str(r) for r in repos], run=run)
        self.assertEqual(self.asked, ["github-work"])

    def test_two_checkouts_of_one_repository_list_a_commit_once(self):
        repo = self.git_repo([("Rule\n\nOrigin: o", 100)])
        clones = Path(tempfile.mkdtemp())
        subprocess.run(["git", "clone", "-q", str(repo), str(clones / "copy")], check=True, capture_output=True,
                       env=dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1"))
        subprocess.run(["git", "-C", str(clones / "copy"), "remote", "set-url", "origin", "git@github.com:Acme/_Private.git"],
                       check=True, capture_output=True)
        rows = fas.retirement_candidates(settings=self.settings, repos=[str(repo), str(clones / "copy")])
        self.assertEqual(len(rows), 1)
        self.write(self.digest, [{"at": self.ago(100), "repo": "acme/_private", "pr": "u", "rule": "Rule", "origin": "o"}])
        rows = fas.retirement_candidates(settings=self.settings, repos=[str(repo), str(clones / "copy")])
        self.assertEqual([r["source"] for r in rows], ["digest"])  # the row lands the commit, both copies of it

    def test_a_fork_read_first_or_last_never_lists_a_landed_commit(self):
        upstream = self.git_repo([("Rule\n\nOrigin: o", 100)])
        clones = Path(tempfile.mkdtemp())
        subprocess.run(["git", "clone", "-q", str(upstream), str(clones / "fork")], check=True, capture_output=True,
                       env=dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1"))
        subprocess.run(["git", "-C", str(clones / "fork"), "remote", "set-url", "origin", "git@github.com:someone/_private"],
                       check=True, capture_output=True)
        self.write(self.digest, [{"at": self.ago(100), "repo": "Acme/_Private", "pr": "u", "rule": "Rule", "origin": "o"}])
        for order in ([str(clones / "fork"), str(upstream)], [str(upstream), str(clones / "fork")]):
            rows = fas.retirement_candidates(settings=self.settings, repos=order)
            self.assertEqual([r["source"] for r in rows], ["digest"], order)

    def test_two_checkouts_of_one_repository_pair_like_one(self):
        repo = self.git_repo([("Rule\n\nOrigin: a", 200), ("Rule\n\nOrigin: b", 100)])
        clones = Path(tempfile.mkdtemp())
        subprocess.run(["git", "clone", "-q", str(repo), str(clones / "copy")], check=True, capture_output=True,
                       env=dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1"))
        subprocess.run(["git", "-C", str(clones / "copy"), "remote", "set-url", "origin", "git@github.com:acme/_private"],
                       check=True, capture_output=True)
        self.write(self.digest, [{"at": self.ago(d), "repo": "acme/_private", "pr": f"u{d}", "rule": "Rule", "origin": "o"}
                                 for d in (210, 190)])
        rows = fas.retirement_candidates(settings=self.settings, repos=[str(repo), str(clones / "copy")])
        self.assertEqual([r["source"] for r in rows], ["digest", "digest"])  # as with one checkout

    def test_two_checkouts_whose_remotes_differ_in_case_pair_like_one(self):
        repo = self.git_repo([("Rule\n\nOrigin: a", 200), ("Rule\n\nOrigin: b", 100)], remote="git@github.com:Acme/_Private")
        clones = Path(tempfile.mkdtemp())
        subprocess.run(["git", "clone", "-q", str(repo), str(clones / "copy")], check=True, capture_output=True,
                       env=dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1"))
        subprocess.run(["git", "-C", str(clones / "copy"), "remote", "set-url", "origin", "git@github.com:acme/_private"],
                       check=True, capture_output=True)
        self.write(self.digest, [{"at": self.ago(d), "repo": "acme/_private", "pr": f"u{d}", "rule": "Rule", "origin": "o"}
                                 for d in (210, 190)])
        rows = fas.retirement_candidates(settings=self.settings, repos=[str(repo), str(clones / "copy")])
        self.assertEqual([r["source"] for r in rows], ["digest", "digest"])

    def test_pairs_do_not_depend_on_the_order_of_the_rows(self):
        repo = self.git_repo([("Rule\n\nOrigin: a", 120), ("Rule\n\nOrigin: b", 100), ("Rule\n\nOrigin: c", 70)])
        rows = [{"at": self.ago(d), "repo": "acme/_private", "pr": f"u{d}", "rule": "Rule", "origin": "o"} for d in (110, 90)]
        left = []
        for order in (rows, rows[::-1]):
            self.write(self.digest, order)
            left.append([r["origin"] for r in self.retire(repo)[0] if r["source"] == "commit"])
        self.assertEqual(left[0], left[1])

    def test_a_mirror_commit_with_no_row_is_listed_under_its_github_name(self):
        upstream = self.git_repo([("Rule\n\nOrigin: o", 100)], remote="/srv/git/acme/_private.git")
        clones = Path(tempfile.mkdtemp())
        subprocess.run(["git", "clone", "-q", str(upstream), str(clones / "gh")], check=True, capture_output=True,
                       env=dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1"))
        subprocess.run(["git", "-C", str(clones / "gh"), "remote", "set-url", "origin", "git@github.com:zz/_private"],
                       check=True, capture_output=True)
        for order in ([str(upstream), str(clones / "gh")], [str(clones / "gh"), str(upstream)]):
            rows = fas.retirement_candidates(settings=self.settings, repos=order)
            self.assertEqual([r["repo"] for r in rows], ["zz/_private"], order)

    def test_many_rows_and_commits_of_one_rule_pair_in_time(self):
        commits = [{"at": f"2026-01-01T00:{m:02d}:{s:02d}Z", "repo": "o/r", "url": f"https://github.com/o/r/commit/{m:02d}{s:02d}",
                    "rule": "Rule"} for m in range(30) for s in range(40)]
        rows = [dict(c, url=f"u{n}", pr=f"u{n}") for n, c in enumerate(commits)]
        other = [dict(c, rule=f"Other {n}", url=c["url"] + "0") for n, c in enumerate(commits)]
        start = time.monotonic()
        self.assertEqual(fas._not_landing(commits + other, rows), other)
        self.assertLess(time.monotonic() - start, 30)

    def test_a_fork_commit_with_no_row_is_listed_under_one_name_whatever_the_order(self):
        upstream = self.git_repo([("Rule\n\nOrigin: o", 100)])
        clones = Path(tempfile.mkdtemp())
        subprocess.run(["git", "clone", "-q", str(upstream), str(clones / "fork")], check=True, capture_output=True,
                       env=dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1"))
        subprocess.run(["git", "-C", str(clones / "fork"), "remote", "set-url", "origin", "git@github.com:zed/_private"],
                       check=True, capture_output=True)
        for order in ([str(clones / "fork"), str(upstream)], [str(upstream), str(clones / "fork")]):
            rows = fas.retirement_candidates(settings=self.settings, repos=order)
            self.assertEqual([r["repo"] for r in rows], ["acme/_private"], order)

    def test_a_repository_path_that_cannot_be_one_is_an_error_line(self):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(sys, "stderr", err):
            code = fas.cli(["retire", "--repo", "a\0b"], settings=self.settings, stdout=out)
        self.assertEqual(code, 2)

    def test_two_checkouts_off_github_list_a_commit_once(self):
        upstream = self.git_repo([("Rule\n\nOrigin: o", 100)], remote="/srv/git/acme/_private.git")
        clones = Path(tempfile.mkdtemp())
        for name in ("b", "c"):
            subprocess.run(["git", "clone", "-q", str(upstream), str(clones / name)], check=True, capture_output=True,
                           env=dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1"))
        rows = fas.retirement_candidates(settings=self.settings, repos=[str(clones / "b"), str(clones / "c")])
        self.assertEqual(len(rows), 1)

    def test_a_row_with_no_time_pairs_after_the_timed_ones(self):
        repo = self.git_repo([("Rule\n\nOrigin: a", 200), ("Rule\n\nOrigin: b", 100)])
        timed = {"at": self.ago(100), "repo": "acme/_private", "pr": "u1", "rule": "Rule", "origin": "o"}
        untimed = dict(timed, at=None, pr="u2")
        self.write(self.digest, [untimed, timed])
        commits = lambda: [r for r in self.retire(repo)[0] if r["source"] == "commit"]  # noqa: E731
        self.assertEqual(commits(), [])  # each row took one: the timed row its closest, the untimed the other
        self.write(self.digest, [untimed])
        self.assertEqual(len(commits()), 1)

    def test_a_local_branch_named_origin_head_is_not_read(self):
        upstream = self.git_repo([("Landed\n\nOrigin: pushed", 100)])
        clones = Path(tempfile.mkdtemp())
        env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="a",
                   GIT_AUTHOR_EMAIL="a@example.com", GIT_COMMITTER_NAME="a", GIT_COMMITTER_EMAIL="a@example.com",
                   GIT_AUTHOR_DATE=self.stamp(100), GIT_COMMITTER_DATE=self.stamp(100))
        sh = lambda *a: subprocess.run(["git", "-C", str(clones / "c"), *a], check=True, capture_output=True, env=env)  # noqa: E731
        subprocess.run(["git", "clone", "-q", str(upstream), str(clones / "c")], check=True, capture_output=True, env=env)
        sh("checkout", "-q", "-b", "origin/HEAD")
        sh("commit", "-q", "--allow-empty", "-m", "Side\n\nOrigin: not landed")
        rows, said = self.retire(clones / "c")
        self.assertEqual(([r["origin"] for r in rows], said), (["pushed"], []))

    def test_an_empty_checkout_is_skipped_and_said(self):
        empty = self.git_repo([])
        full = self.git_repo([("Rule\n\nOrigin: o", 100)])
        said = []
        rows = fas.retirement_candidates(settings=self.settings, repos=[str(empty), str(full)], say=said.append)
        self.assertEqual([r["origin"] for r in rows], ["o"])
        self.assertTrue(any("skipped" in line for line in said))

    def test_a_repository_that_is_not_text_matches_nothing(self):
        self.assertFalse(fas._same_rule({"repo": None, "rule": "r"}, {"repo": "None", "rule": "r"}))
        self.assertFalse(fas._same_rule({"repo": "a/b", "rule": "r"}, {"repo": ["a/b"], "rule": "r"}))

    def test_the_landing_time_is_the_committer_date(self):
        repo = self.git_repo([])
        self.commit("Rebased late\n\nOrigin: authored long ago", 10, author_days=200)
        self.commit("Picked old\n\nOrigin: authored lately", 150, author_days=5)
        rows, _ = self.retire(repo)
        self.assertEqual([(r["origin"], r["age_days"]) for r in rows], [("authored lately", 150)])

    def test_a_same_subject_in_another_repository_is_not_a_landing(self):
        repo = self.git_repo([("Rule\n\nOrigin: o", 100)])
        self.write(self.digest, [{"at": self.ago(100), "repo": "acme/other", "pr": "u", "rule": "Rule", "origin": "o"}])
        rows, _ = self.retire(repo)
        self.assertEqual(sorted(r["source"] for r in rows), ["commit", "digest"])

    def test_a_bare_origin_line_names_no_origin(self):
        repo = self.git_repo([("Bare\n\nOrigin:", 100), ("Spaces\n\nOrigin:   ", 100), ("Real\n\nOrigin: o", 100)])
        rows, _ = self.retire(repo)
        self.assertEqual([r["rule"] for r in rows], ["Real"])

    def test_retire_repos_is_the_default_and_repo_replaces_it(self):
        named = self.git_repo([("A\n\nOrigin: from settings", 100)])
        given = self.git_repo([("B\n\nOrigin: from the flag", 100)])
        settings = dict(self.settings, retire_repos=[str(named)])
        out = io.StringIO()
        fas.cli(["retire"], settings=settings, stdout=out)
        self.assertEqual([json.loads(x)["origin"] for x in out.getvalue().splitlines()], ["from settings"])
        out = io.StringIO()
        fas.cli(["retire", "--repo", str(given)], settings=settings, stdout=out)
        self.assertEqual([json.loads(x)["origin"] for x in out.getvalue().splitlines()], ["from the flag"])

    def test_the_command_only_reads(self):
        self.write(self.digest, [{"at": self.ago(100), "repo": "a/b", "pr": "u", "rule": "r", "origin": "o"}])
        before = self.digest.read_text()
        out = io.StringIO()
        self.assertEqual(fas.cli(["retire"], settings=self.settings, stdout=out), 0)
        self.assertEqual(json.loads(out.getvalue())["url"], "u")
        self.assertEqual(self.digest.read_text(), before)
        self.assertFalse(self.log.exists())

    def test_retire_days_and_retire_repos_are_settings(self):
        self.assertEqual(fas.DEFAULTS["retire_days"], 90)
        self.assertFalse(fas._valid("retire_days", "90"))
        self.assertEqual(fas.DEFAULTS["retire_repos"], [])
        self.assertFalse(fas._valid("retire_repos", "~/repo"))


class Cli(unittest.TestCase):
    def run_hook(self, payload, *args):
        return subprocess.run([sys.executable, str(HERE / "fix_at_source.py"), *args], input=payload,
                              capture_output=True, text=True,
                              env={"FIX_AT_SOURCE_STATE_DIR": tempfile.mkdtemp(),
                                   "FIX_AT_SOURCE_SETTINGS": "/nonexistent/fix-at-source.json",
                                   "FIX_AT_SOURCE_LOG": str(Path(tempfile.mkdtemp()) / "e.jsonl")})

    def test_settings_command(self):
        r = self.run_hook("", "settings")
        report = json.loads(r.stdout)
        self.assertEqual((r.returncode, report["_file_exists"], report["adversary"]), (0, False, "contradictor"))

    def test_garbage_input_exits_zero_silently(self):
        r = self.run_hook("not json")
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    def test_prompt_round_trip(self):
        r = self.run_hook(json.dumps({"hook_event_name": "UserPromptSubmit", "session_id": "s",
                                      "prompt": "From now on, link issues."}))
        self.assertEqual(r.returncode, 0)
        self.assertIn("fix-at-source", json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"])


class RetireLeftovers(unittest.TestCase):
    """#137: what the review of #134's fix left."""

    def resolve(self, url):
        """``_github_repo`` with an ssh that knows no alias: the hosts asked, and the lines said."""
        asked, said = [], []

        def run(cmd, **kw):
            asked.append(cmd[-1])
            # an alias for another host, so _github_repo says a line about it
            return subprocess.CompletedProcess(cmd, 0, stdout="hostname elsewhere.example\n", stderr="")

        fas._github_repo(url, run=run, hosts={}, say=said.append)
        return asked, said

    def test_an_scp_remote_is_cut_through_its_last_at_since_a_path_reads_like_a_password(self):
        # by design (fail closed): "gitserver:o@x" and "u:pw@host" have one shape
        self.assertEqual(fas._without_user("git@gitserver:o@x/r.git"), "x/r.git")
        for url, out in (("u:pw@host/r", "host/r"), ("u@x:pw@host/r", "host/r"),
                         ("user:pw@gitserver:o/r.git", "gitserver:o/r.git"), ("a@b@gitserver:o/r.git", "gitserver:o/r.git"),
                         ("gitserver:o/r.git", "gitserver:o/r.git")):
            with self.subTest(url=url):
                self.assertEqual(fas._without_user(url), out)

    def test_ssh_g_never_gets_a_password_fragment(self):
        asked, said = self.resolve("ssh://u:p@ss@gitserver/o/r.git")
        self.assertEqual(asked, ["gitserver"])
        self.assertEqual(said, ["ssh://gitserver/o/r.git: ssh host gitserver is not GitHub's (elsewhere.example), "
                                "so its commits match no row"])

    def test_say_never_gets_a_user_part_for_any_remote_form(self):
        for url in ("git@gitserver:o/r.git", "ssh://git@gitserver/o/r.git", "ssh://u:p@ss@gitserver:2222/o/r.git",
                    "deploy@gitserver:o/r.git", "ssh://deploy:p@ss@gitserver/o/r", "deploy:secret@gitserver:o/r.git",
                    "deploy@git@gitserver:o/r.git", "deploy:secret@host/r", "deploy@x:secret@host/r"):
            with self.subTest(url=url):
                asked, said = self.resolve(url)
                self.assertEqual(len(said), 1)
                self.assertNotIn("@", asked[0])
                for line in said:
                    self.assertNotRegex(line, r"(?:deploy|git|u)(?::[^@\s]*)?@|secret|:p@|p@ss")

    def test_an_empty_path_setting_is_ignored_and_reported(self):
        f = Path(tempfile.mkdtemp()) / "s.json"
        f.write_text(json.dumps({"event_log": "", "digest": "  ", "skill": "", "held_author": ""}))
        s = fas.load_settings(f)
        self.assertEqual((s["event_log"], s["digest"], s["skill"]),
                         (fas.DEFAULTS["event_log"], fas.DEFAULTS["digest"], fas.DEFAULTS["skill"]))
        self.assertEqual(s["held_author"], "")  # "" means every author there, and stays
        self.assertEqual(fas.invalid_settings(f), ["digest", "event_log", "skill"])
        f.write_text(json.dumps({"digest": "a\u0000b"}))
        self.assertEqual(fas.invalid_settings(f), ["digest"])

    def test_a_run_leaves_no_folder_behind(self):
        """Collected but not run: no folder is made. Run: its own is gone, a day-old one of a
        killed run too, and a recent one (another run's) stays."""
        parent = Path(tempfile.mkdtemp())
        left = lambda: sorted(p.name for p in parent.glob(_RUN_TMP_PREFIX + "*"))
        script = str(Path(__file__).resolve())
        env = {**os.environ, "TMPDIR": str(parent), "TEMP": str(parent), "TMP": str(parent)}
        env.pop("PYTEST_ADDOPTS", None)  # with a --basetemp in it, the inner run would wipe the outer's
        only_import = "import runpy, sys; runpy.run_path(sys.argv[1])"
        subprocess.run([sys.executable, "-c", only_import, script], env=env, check=True)
        self.assertEqual(left(), [])
        for name, age in (("killed", 2 * _LEFT_BEHIND_S), ("running", 60)):
            folder = parent / (_RUN_TMP_PREFIX + name)
            (folder / "repo").mkdir(parents=True)
            os.utime(folder, (time.time() - age,) * 2)
        name = "test_no_host_means_no_ssh_g"
        runs = [[script, f"{type(self).__name__}.{name}"]]
        if importlib.util.find_spec("pytest"):  # CI's runner; the hook itself needs none
            runs.append(["-m", "pytest", "-q", "-p", "no:cacheprovider", f"{script}::{type(self).__name__}::{name}"])
        for run in runs:
            with self.subTest(run=run[0]):
                subprocess.run([sys.executable, *run], env=env, check=True, capture_output=True)
                self.assertEqual(left(), [_RUN_TMP_PREFIX + "running"])

    def test_no_host_means_no_ssh_g(self):
        asked, said = self.resolve("ssh://u@x@/o/r")
        self.assertEqual((asked, said), ([], []))


def _bash_call(command, uuid, call):
    entry = _assistant_bash(command, uuid)
    entry["message"]["content"][0]["id"] = call
    return entry


def _result(call, content="", *, error=False, **result):
    """A tool result as Claude Code writes it: a dict for a command that ended well, a string
    for one that failed or never ran."""
    return {"type": "user", "uuid": "r-" + call,
            "toolUseResult": "Error: " + content if error else dict({"stdout": content, "stderr": ""}, **result),
            "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": call, "content": content, "is_error": error}]}}


class StopReadsResults(unittest.TestCase):
    """my_skills#352 row 1: a fix commit whose call never ran does not arm the Stop check."""

    def pending(self, command, *args, **kw):
        return fas.pending_trigger(_transcript([_bash_call(command, "a1", "c1"), _result("c1", *args, **kw)]))

    def test_a_commit_that_never_ran_does_not_arm(self):
        for command, content, error in (
            (FIX_COMMITS[0], "PreToolUse:Bash hook error: this commit is held", True),
            (FIX_COMMITS[0], "Permission to use Bash has been denied", True),
            (FIX_COMMITS[0] + " && git push", "<tool_use_error>Blocked</tool_use_error>", True),
        ):
            with self.subTest(command=command, content=content):
                self.assertIsNone(self.pending(command, content, error=error))

    def test_whatever_is_not_proof_keeps_it_armed(self):
        quiet = 'git commit -q -m "fix: x"'
        for command, content, kw in (
            (quiet, "", {}),
            (FIX_COMMITS[0], "[main 1a2b3c4] fix: keep focus\n 1 file changed", {}),
            (FIX_COMMITS[0] + " | tail -1", " 1 file changed, 2 insertions(+)", {}),
            (FIX_COMMITS[0], "", {"backgroundTaskId": "b1"}),
            # The commit was made, and that is why git status says there is nothing left.
            (quiet + " && git status", "nothing to commit, working tree clean", {}),
            (quiet + "\ngit push", "Exit code 1\nerror: failed to push some refs to 'x'", {"error": True}),
            (quiet + "; ls nowhere", "Exit code 1\nfatal: whatever", {"error": True}),
            # A pre-commit hook reformatted, and the second try was made.
            (quiet + " || " + quiet, "ruff.....................Failed", {}),
            # What a command before the commit printed is not the commit's refusal.
            ("git status; git add -A; " + quiet, "no changes added to commit", {}),
            ("git status && git add -A && " + quiet, "nothing added to commit but untracked files present", {}),
            ("git status | head; " + FIX_COMMITS[0] + " >/dev/null", "nothing to commit, working tree clean", {}),
            ('git commit -q -m "chore: y"; git add -A && ' + quiet, "no changes added to commit", {}),
            ("./check; git add -A && " + quiet, "ruff.....................Failed", {}),
            # A failed call may have made it: the status is a trap's, a pipe's, or a second try's.
            (quiet, "Exit code 1\nnothing to commit, working tree clean", {"error": True}),
            ("if " + quiet + "; then echo ok; fi; git add -A; " + quiet, "Exit code 1", {"error": True}),
            ("set -e; trap 'git stash pop' EXIT; " + quiet, "Exit code 1", {"error": True}),
            (quiet + " | grep x", "Exit code 1", {"error": True}),
            (quiet, "Exit code 143\nCommand timed out", {"error": True}),
            (quiet + " && pytest", "<tool_use_error>Cancelled: parallel tool call</tool_use_error>", {"error": True}),
        ):
            with self.subTest(command=command, content=content):
                self.assertEqual(self.pending(command, content, **kw), "a1")

    def test_a_call_with_no_result_yet_arms(self):
        self.assertEqual(fas.pending_trigger(_transcript([_bash_call(FIX_COMMITS[0], "a1", "c1")])), "a1")

    def test_a_failed_commit_leaves_the_correction_before_it_pending(self):
        refused = "PreToolUse:Bash hook error: held"
        t = _transcript([_user(CORRECTIONS[0], "u1"), _bash_call(FIX_COMMITS[0], "a1", "c1"),
                         _result("c1", refused, error=True)])
        self.assertEqual(fas.pending_trigger(t), "u1")
        t = _transcript([_user(CORRECTIONS[0], "u1"), _assistant_text("Write-back: none: local", "a0"),
                         _bash_call(FIX_COMMITS[0], "a1", "c1"), _result("c1", refused, error=True)])
        self.assertEqual({k: fas.scan(t)[k] for k in ("pending", "resolved")}, {"pending": None, "resolved": "u1"})

    def test_a_result_of_another_call_says_nothing_about_the_commit(self):
        t = _transcript([_bash_call(FIX_COMMITS[0], "a1", "c1"), _bash_call("ls", "a2", "c2"),
                         _result("c2", "PreToolUse:Bash hook error: x", error=True), _result("c1", "")])
        self.assertEqual(fas.pending_trigger(t), "a1")

    def test_an_entry_of_another_shape_never_raises(self):
        for call in (["c1"], {"a": 1}, 7, None):
            odd = _bash_call(FIX_COMMITS[0], "a1", call)
            for content in (None, 5, {"a": 1}, ["x", None]):
                result = {"type": "user", "uuid": "r", "message": {"content": [
                    {"type": "tool_result", "tool_use_id": call, "content": content, "is_error": True}]}}
                with self.subTest(call=call, content=content):
                    self.assertEqual(fas.pending_trigger(_transcript([odd, result])), "a1")

    def test_a_long_output_is_read_fast(self):
        start = time.monotonic()
        for text in ("." * 50000, "[" * 50000, "[a " * 20000, " " * 50000):
            self.pending(FIX_COMMITS[0], "Exit code 1\n" + text, error=True)
            fas._commit_succeeded({"tool_input": {"command": 'git commit -q -m "fix: x"'},
                                   "tool_response": {"stdout": text, "stderr": text}})
        self.assertLess(time.monotonic() - start, 2.0)

    def test_a_result_given_as_blocks_is_read(self):
        result = _result("c1", error=True)
        del result["toolUseResult"]
        result["message"]["content"][0]["content"] = [{"type": "text", "text": "Permission denied by a rule"}, None]
        self.assertIsNone(fas.pending_trigger(_transcript([_bash_call(FIX_COMMITS[0], "a1", "c1"), result])))


class LastReviewOf169(unittest.TestCase):
    """equerry#171: an unknown wording, an odd entry or a rare shell form keeps the check armed."""

    def pending(self, *results):
        return fas.pending_trigger(_transcript([_bash_call(FIX_COMMITS[0], "a1", "c1"), *results]))

    def test_only_a_known_refusal_says_that_a_call_never_ran(self):
        for text, armed in (
            ("<tool_use_error>Blocked: sleep 60</tool_use_error>", None),
            ("<tool_use_error>InputValidationError: Bash failed due to x</tool_use_error>", None),
            ("<tool_use_error>Sibling tool call errored</tool_use_error>", "a1"),
            ("<tool_use_error>Error calling tool (Bash): x</tool_use_error>", "a1"),
            ("<tool_use_error></tool_use_error>", "a1"),
        ):
            with self.subTest(text=text):
                self.assertEqual(self.pending(_result("c1", text, error=True)), armed)

    def test_a_call_with_any_other_result_ran(self):
        refused = _result("c1", "PreToolUse:Bash hook error: x", error=True)
        made = _result("c1", "[main 1a2b3c4] fix: x")
        self.assertEqual(self.pending(refused, made), "a1")
        self.assertEqual(self.pending(made, refused), "a1")

    def test_an_entry_of_no_known_shape_is_passed_over(self):
        user, assistant = {"type": "user", "uuid": "r"}, {"type": "assistant", "uuid": "r"}
        bash = {"type": "tool_use", "name": "Bash", "id": "c2"}
        for entry in (
            ["user"], "user", {**user, "message": "commit"}, {**user, "message": 7, "isMeta": True},
            {**user, "message": ["x"], "turnOrigin": "hook"}, {**assistant, "message": "commit"},
            {**assistant, "message": {"content": [{"type": "text", "text": None}, {"type": "text", "text": 5}, "user"]}},
            {**assistant, "message": {"content": [{**bash, "input": "commit"}]}},
            {**assistant, "message": {"content": [{**bash, "input": {"command": ["commit"]}}]}},
            {**assistant, "message": {"content": [{**bash, "input": {"command": {"commit": 1}}}]}},
        ):
            with self.subTest(entry=entry):
                self.assertEqual(self.pending(entry), "a1")
        t = _transcript([_bash_call(FIX_COMMITS[0], "a1", "c1")])
        with open(t, "a", encoding="utf-8") as f:
            f.write('{"user": ' + "[" * 100_000 + "\n")
        self.assertEqual(fas.pending_trigger(t), "a1")

    def test_a_subshell_in_a_substitution_is_no_arithmetic(self):
        commit = 'git commit -m "fix: x"'
        for command in (
            "x=$((echo 1) # it's\n); " + commit,
            "x=$((echo 1) # it's\n); " + 'git commit -m "fix: it\'s"',
            'echo "$((echo 1) | cat)"; ' + commit,
            "x=$((" + commit + ") 2>&1)",
            "x=$((1 + 2; " + commit,
        ):
            with self.subTest(command=command):
                self.assertTrue(fas.is_fix_commit(command))
        for command in ("x=$((1<<3)); " + commit, 'echo "$(( (1<<3) ))"; ' + commit, "x=$((a[(1)]<<(2))); " + commit):
            with self.subTest(command=command):
                self.assertTrue(fas.is_fix_commit(command))

    def test_a_shift_after_a_bracket_of_its_own_hides_nothing(self):
        for command in (
            "x=$(( $(case a in a) echo 1;; esac) << n ))",
            'x="$(( $(case a in a) echo 1;; esac) << n ))"',
            "x=$(( `case a in a) echo 1;; esac` << n ))",
            "x=$(( $(echo 1 # )\n) << n ))",
            "x=$(( ${v%)*} << n ))",
            'x="$(( ${v//)/} << n ))"',
            "x=$(( 1 << n ) )",
            "x=${ ((1<<n)); }",
        ):
            with self.subTest(command=command):
                self.assertTrue(fas.is_fix_commit(command + '\ngit commit -m "fix: x"'))

    def test_the_program_of_a_commit_is_the_word_that_ends_in_git(self):
        for program, commit in (
            ("git", True), ("/usr/bin/git", True), ("$(brew)/git", True), ("a/" * 80 + "git", True),
            ("x" * 300 + "/git", True), ("X=1 ./git", True), ("lazygit", False), ("/bin/xgit", False), ("git/x", False),
        ):
            with self.subTest(program=program[:20]):
                self.assertEqual(fas.is_fix_commit(program + ' commit -m "fix: x"'), commit)

    def test_a_command_in_braces_after_a_dollar_is_read(self):
        commit = 'git commit -m "fix: x"'
        for command in ("x=${ true; " + commit + "; }", "x=${ " + commit + "; }", "x=${| " + commit + "; }",
                        'git commit --author ${ echo a; } -m "fix: x"'):
            with self.subTest(command=command):
                self.assertTrue(fas.is_fix_commit(command))
        self.assertFalse(fas.is_fix_commit("x=${y:-a; " + commit + "}"))

    def test_brackets_that_never_close_are_read_fast(self):
        start = time.monotonic()
        for unit in ("(", "(((", "((a/", "$((", "$((a) ", "$(( ", '"$((', "${ ", "${", "$(git -c ",
                     "$(" * 127 + "/"):
            fas.is_fix_commit(unit * (24000 // len(unit)) + " commit")
        self.assertLess(time.monotonic() - start, 3.0)


class ShellForms(unittest.TestCase):
    """my_skills#352 rows 2 and 3."""

    def test_a_commit_after_case_parameter_and_arithmetic_forms_is_seen(self):
        for before in ("x=$(case $a in a) echo 1;; b) echo 2;; esac); ",
                       'x="$(case $a in\n (a) echo 1;;\n b|c) echo 2;;\nesac)" && ',
                       "if case $a in a) true;; esac; then ",
                       "case $a in a) ", "case $a in (a) ",
                       "y=${x// #/}; ", "y=${x//;/ }\n", 'y=${x:-"a}b"}; ', 'y=${x:-$(date; echo ")")}; ',
                       'n=$(( ${#a} + "(" )); ', "n=$(( '(' ))\n", 'echo "$(( "(" ))" && '):
            with self.subTest(before=before):
                self.assertTrue(fas.is_fix_commit(before + 'git commit -m "fix: x"'))

    def test_a_mention_inside_a_parameter_expansion_is_not_a_commit(self):
        for command in ('echo ${x:-git commit -m "fix: x"}', "echo ${x//;git commit -m fix/}"):
            with self.subTest(command=command):
                self.assertFalse(fas.is_fix_commit(command))

    def test_an_opener_or_a_flag_inside_quotes_starts_no_message(self):
        for command in ('git commit --trailer "x: a <<B c"\nfix the build',
                        "git commit -F msg --trailer 'a: <<B'\nfix it", 'git commit --trailer "x -m fix it"'):
            with self.subTest(command=command):
                self.assertFalse(fas.is_fix_commit(command))
        self.assertTrue(fas.is_fix_commit('git commit --trailer "x: a <<B c" -m "fix: x"'))

    def test_the_new_forms_stay_fast(self):
        for command in ("${" * 50000, "case a in a) " * 20000, "$((" * 30000, "$(('" * 20000, "{ " * 40000):
            start = time.monotonic()
            fas.is_fix_commit(command + " commit")
            self.assertLess(time.monotonic() - start, 2.0)


class LeftByTheReviewOf172(unittest.TestCase):
    """equerry#173: a command in quoted braces, one reading per event, and odd transcript entries."""

    COMMIT = 'git commit -m "fix: x"'

    def test_a_command_in_braces_inside_double_quotes_is_read(self):
        """Each of these commits in bash 5.3."""
        for inside in ("${ %s; }", "${|%s; }", "${\n%s\n}", "${ (%s) }", "${ if true; then %s; fi }",
                       "a ${ { %s; } } b", "${ { echo a; }; %s; }", '${ echo "}"; %s; }', "${ echo a }; %s; }",
                       "${ case a in a) %s;; esac }", "${ echo ${HOME#*/}; %s; }", "${ echo $(date); %s; }",
                       "$(echo ${ %s; })", "${ f() { :; }; %s; }", "${ if { :; }; then %s; fi; }", "${ coproc { :; }; %s; }",
                       "${ y=${ a; }; %s; }", "${ a=$((1<<n))\n%s; }", "${ echo {; %s; }"):
            command = 'x="' + inside % self.COMMIT + '"'
            with self.subTest(command=command):
                self.assertTrue(fas.is_fix_commit(command))
        self.assertTrue(fas.is_fix_commit('n=$((1<<k))\nx="${ %s; }"' % self.COMMIT))

    def test_what_comes_after_such_a_string_is_still_read(self):
        for before in ('x="${ echo hi; }"', 'x="${ echo { ; }"', 'x="${ echo a }"', 'x="${ { a; }; }" y="b"',
                       'x="${ for i in 1; do echo; done }"', 'echo "${ a; } it\'s"', 'x="${ a"', 'x="${ (a) } ${ b; }"'):
            with self.subTest(before=before):
                command = before + "; " + self.COMMIT
                self.assertTrue(fas.is_fix_commit(command))
                if not before.endswith(('${ a"', 'a }"')):  # never closed: what follows is a part of it, in this reading
                    self.assertTrue(fas._calls_in(command, as_shell=True, in_quotes=True))
        for closed in ("${ if true; then a; fi }", "${ case x in x) a;; esac }", "${ (a) }", "${ a;   }", "${ a; x}; }"):
            with self.subTest(closed=closed):  # the end is found, so a quoted commit after it is text
                command = 'x="%s git commit -m fix: "' % closed
                self.assertEqual(fas._calls_in(command, as_shell=True, in_quotes=True), [])

    def test_a_call_reached_from_two_starts_is_the_one_that_has_the_message(self):
        """Each commits in bash 5.3: the slash of a path reaches the same git from the "(" and from inside."""
        for command, quiet in (('(/usr/bin/git commit --date=`echo a | cat` -m "fix: x")', False),
                               ('$(/usr/bin/git commit --date=`echo a | cat` -m "fix: x")', False),
                               ('(/usr/bin/git commit --date=`echo a; echo b` -qm "fix: x")', True),
                               ('(/usr/bin/git commit -m "fix: x" --date=`echo now; true` -q -a)', True),
                               ('$(/usr/bin/git commit -m "fix: x" --date=`echo now | cat` -q -a)', True)):
            with self.subTest(command=command):
                self.assertTrue(fas.is_fix_commit(command))
                self.assertEqual(fas._quiet_commit(command), quiet)

    def test_a_quoted_mention_beside_such_a_command_is_no_commit(self):
        for command in ("""x="${ echo hi; } git commit -m 'fix: x'" """, """x="${ echo 'git commit -m fix'; }" """,
                        """x="${y:-a; git commit -m 'fix: x'; }" """, """echo "a { git commit -m 'fix: x'; }" """):
            with self.subTest(command=command):
                self.assertFalse(fas.is_fix_commit(command))

    def test_a_quiet_commit_there_keeps_its_own_flags(self):
        self.assertTrue(fas._quiet_commit('x="${ git commit -qm "fix: x"; }"'))
        self.assertFalse(fas._quiet_commit('x="${ git commit -m "fix: x"; }" -q'))

    def test_one_event_reads_its_command_once(self):
        read, lex = [], fas._lex

        def counted(command, **reading):
            read.append(reading)
            return lex(command, **reading)
        with tempfile.TemporaryDirectory() as d, mock.patch.object(fas, "_lex", counted):
            for stdout, spoke in (("", True), ("[main 1a2b3c4] fix: x", True)):
                read.clear()
                out = fas.handle({"hook_event_name": "PostToolUse", "tool_name": "Bash", "session_id": "s" + stdout[1:5],
                                  "tool_input": {"command": 'git commit -q -m "fix: x"'},
                                  "tool_response": {"stdout": stdout, "stderr": ""}},
                                 settings=fas.load_settings(), state_dir=d, log_file=os.path.join(d, "log"))
                self.assertEqual(bool(out), spoke)
                self.assertEqual(read, [{}])

    def test_a_long_crafted_command_is_passed_over_fast(self):
        for opener in ("$((", "${ ", '"${ '):
            command = opener + "--message <<a " * (60_000 // 14) + " commit"
            start = time.monotonic()
            self.assertFalse(fas.is_fix_commit(command))
            self.assertLess(time.monotonic() - start, 1.0)
        for command in ('"${ ' + "x=${ " * 12_000 + " commit", "x=${ " * 12_000 + " commit", "x=1 " * 15_000 + " commit"):
            start = time.monotonic()
            self.assertFalse(fas.is_fix_commit(command))
            self.assertLess(time.monotonic() - start, 3.0)

    def test_a_trigger_whose_uuid_is_no_string_still_blocks_once(self):
        for odd in (7, ["a"], {"a": 1}, True, "a" * 5000):
            for entry in (_bash_call(FIX_COMMITS[0], odd, "c1"), _user("From now on, fix it at the source.", odd)):
                with self.subTest(odd=odd, kind=entry["type"]), tempfile.TemporaryDirectory() as d:
                    event = {"hook_event_name": "Stop", "session_id": "s", "transcript_path": _transcript([entry]),
                             "last_assistant_message": "Done."}
                    said = [fas.handle(event, settings=fas.load_settings(), state_dir=d, log_file=os.path.join(d, "log"))
                            for _ in range(2)]
                    self.assertEqual([bool(s) for s in said], [True, False])

    def test_two_long_uuids_are_two_triggers(self):
        with tempfile.TemporaryDirectory() as d:
            for uuid in ("0b1c2d3e-4f50-6172-8394-a5b6c7d8e9f0", "0b1c2d3e-4f50-6172-8394-a5b6c7d8e9f1"):
                self.assertTrue(fas._claim({"session_id": "s"}, "stop-" + uuid, state_dir=d))
                self.assertFalse(fas._claim({"session_id": "s"}, "stop-" + uuid, state_dir=d))

    def test_a_commit_behind_many_assignments_is_seen(self):
        self.assertTrue(fas.is_fix_commit("X=1 " * 90 + self.COMMIT))

    def test_a_malformed_block_hides_no_block_beside_it(self):
        commit = {"type": "tool_use", "name": "Bash", "id": "c1", "input": {"command": FIX_COMMITS[0]}}
        marker = {"type": "text", "text": "Write-back: none: local"}
        odd = ({"type": "tool_use", "name": "Bash", "input": "commit"}, {"type": "tool_use", "name": "Bash", "input": {"command": 5}},
               {"type": "tool_use", "name": "Bash", "input": ["commit"]}, {"type": "text", "text": {"a": 1}}, 5, None)

        def entry(kind, *blocks):
            return {"type": kind, "uuid": "a1", "message": {"role": kind, "content": list(blocks)}}
        for bad in odd:
            with self.subTest(bad=bad):
                self.assertEqual(fas.pending_trigger(_transcript([entry("assistant", bad, commit)])), "a1")
                self.assertEqual(fas.pending_trigger(_transcript([entry("assistant", commit, bad, marker)])), None)
        typed = {"type": "text", "text": "From now on, fix it at the source."}
        self.assertEqual(fas.pending_trigger(_transcript([entry("user", {"type": "text", "text": 5}, typed)])), "a1")
        refused = {"type": "tool_result", "tool_use_id": "c1", "is_error": True, "content": "PreToolUse:Bash hook error: x"}
        self.assertEqual(fas.pending_trigger(_transcript(
            [entry("assistant", commit), entry("user", {"type": "tool_result", "tool_use_id": ["c1"], "content": 5}, refused)])), None)


if __name__ == "__main__":
    unittest.main()
