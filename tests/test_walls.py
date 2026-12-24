"""The wall: who is refused, who is not, and names coming out of shared pages. All names invented."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from equerry import walls

SCRIPT = Path(walls.__file__).with_name("wall.py")


@pytest.fixture
def world(tmp_path):
    """Two projects, one walled, a second walled folder elsewhere, and two live sessions."""
    home = tmp_path / "home"
    pp = tmp_path / "pp"
    port, other, extra = pp / "projects" / "acme-port", pp / "projects" / "garden", tmp_path / "clients" / "acme"
    for folder in (port / ".claude", other, extra, home / ".claude" / "sessions", home / ".config"):
        folder.mkdir(parents=True)
    (port / "PLAN.md").write_text("plan")
    (port / walls.WALL_FILE).write_text(json.dumps({
        "schema": walls.SCHEMA, "code": "larkspur", "folders": [str(extra)], "repos": ["example/acme-port"],
        "sessions": ["acme-lead"], "names": ["acme"]}))
    for sid, name in (("s-in", "acme-lead"), ("s-out", "gardener")):
        (home / ".claude" / "sessions" / f"{sid}.json").write_text(json.dumps({"sessionId": sid, "name": name}))
    config = home / "walls.json"
    config.write_text(json.dumps({"roots": [str(pp / "projects")]}))

    def ask(tool, args, *, session="s-out", started_in=other, cwd=None):
        env = {k: v for k, v in os.environ.items() if k != "PP"}
        out = subprocess.run(
            [sys.executable, str(SCRIPT), "hook"], text=True, capture_output=True,
            input=json.dumps({"session_id": session, "cwd": str(cwd or started_in), "tool_name": tool, "tool_input": args}),
            env={**env, "HOME": str(home), "CLAUDE_PROJECT_DIR": str(started_in), walls.CONFIG_ENV: str(config)})
        assert out.returncode == 0
        return json.loads(out.stdout)["hookSpecificOutput"] if out.stdout.strip() else None

    ask.pp, ask.port, ask.other, ask.extra, ask.config, ask.home = pp, port, other, extra, config, home
    return ask


def _calls(w):
    return [
        ("Read", {"file_path": str(w.port / "PLAN.md")}),
        ("Read", {"file_path": str(w.port / "PLAN.md").upper()} if sys.platform == "darwin" else {"file_path": str(w.port)}),
        ("Read", {"file_path": str(w.extra / "a.txt")}),
        ("Write", {"file_path": str(w.port / "new.md"), "content": "x"}),
        ("Grep", {"pattern": "x", "path": str(w.port)}),
        ("Bash", {"command": f"cat {w.port}/PLAN.md"}),
        ("Bash", {"command": "cat ../acme-port/PLAN.md | head"}),
        ("Bash", {"command": f"cd '{w.port}' && ls"}),
        ("Bash", {"command": "cd .. && cd acme-port && cat PLAN.md"}),
        ("Bash", {"command": 'rg x "$PP/projects/acme-port"'}),
        ("Bash", {"command": "rg --file=${PP}/projects/acme-port/PLAN.md x"}),
        ("Bash", {"command": "gh api repos/Example/acme-port/contents/PLAN.md"}),
        ("WebFetch", {"url": "https://github.com/example/acme-port", "prompt": "x"}),
        ("mcp__forge__read_file", {"repo": "example/acme-port", "path": "PLAN.md"}),
    ]


def test_an_unrelated_session_is_refused_and_told_the_code_name_only(world):
    for tool, args in _calls(world):
        answer = world(tool, args)
        assert answer and answer["permissionDecision"] == "deny", (tool, args)
        assert "larkspur" in answer["permissionDecisionReason"]
        assert "acme" not in answer["permissionDecisionReason"].lower()


def test_the_projects_own_sessions_are_not_locked_out(world):
    for tool, args in _calls(world):
        assert world(tool, args, session="s-in") is None, (tool, args)  # by name, from another folder
        assert world(tool, args, session="unknown", started_in=world.port) is None  # started in the project
        assert world(tool, args, session="unknown", started_in=world.extra) is None  # in its other folder


def test_unrelated_work_is_not_touched(world):
    for tool, args in [
        ("Read", {"file_path": str(world.other / "notes.md")}),
        ("Bash", {"command": f"ls {world.pp}/projects/acme-portal"}),
        ("Bash", {"command": "gh repo view example/acme-portal && echo acme-port-2"}),
        ("Bash", {"command": f"cd {world.other} && git status"}),
        ("WebFetch", {"url": "https://example.org/acme-port", "prompt": "x"}),
    ]:
        assert world(tool, args) is None, (tool, args)


def test_being_in_the_folder_does_not_open_it(world):
    assert world("Bash", {"command": "ls"}, cwd=world.port)["permissionDecision"] == "deny"
    assert world("Grep", {"pattern": "x"}, cwd=world.port)["permissionDecision"] == "deny"
    assert world("Bash", {"command": f"cd {world.other} && git status"}, cwd=world.port) is None


def test_known_gap_a_search_from_above_is_not_seen(world):
    """Stated in docs/client-teams.md. If this starts to fail, correct the page."""
    assert world("Bash", {"command": f"rg plan {world.pp}"}) is None


def test_the_switch(world):
    env = {**os.environ, "HOME": str(world.home), walls.CONFIG_ENV: str(world.config)}
    call = ("Read", {"file_path": str(world.port / "PLAN.md")})
    for command, shut in (("off", False), ("on", True)):
        out = subprocess.run([sys.executable, str(SCRIPT), command], env=env, text=True, capture_output=True, check=True)
        assert "larkspur" in out.stdout and "acme" not in out.stdout
        assert bool(world(*call)) is shut


def test_a_broken_wall_or_input_lets_calls_through_and_says_so(world):
    (world.port / walls.WALL_FILE).write_text("{")
    assert world("Read", {"file_path": str(world.port / "PLAN.md")}) is None
    with pytest.raises(ValueError):
        walls.load([world.pp / "projects"], strict=True)


def test_install_registers_once_and_keeps_a_copy(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(walls.CONFIG_ENV, str(tmp_path / "c.json"))
    settings = tmp_path / "settings.json"
    settings.write_text('{"model": "x", "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": []}]}}')
    for _ in range(2):
        assert walls.main(["install", "--root", str(tmp_path), "--settings", str(settings)]) == 0
    doc = json.loads(settings.read_text())
    assert doc["model"] == "x" and len(doc["hooks"]["PreToolUse"]) == 2
    assert len(list(tmp_path.glob("settings.json.bak-walls-*"))) == 1
    assert "already registered" in capsys.readouterr().out


def test_neutralise_leaves_no_name_and_no_address():
    wall = walls.Wall("larkspur", (), repos=("example/tiller",), names=("acme", r"jo\s+field"))
    text = ("[example/ACME-port 9](https://github.com/example/acme-port/pull/9), https://x.org/acme?a=1 and "
            "[tool](https://x.org/tool) by Jo  Field in example/tiller; `cd ~/p/acme-port`")
    out = walls.neutralise(text, [wall])
    assert out == ("example/larkspur-port 9, (link withheld: larkspur) and [tool](https://x.org/tool) "
                   "by larkspur in larkspur; `cd ~/p/larkspur-port`")
    assert walls.neutralise(text, []) == text


@pytest.mark.skipif(not Path("/usr/bin/python3").exists(), reason="no system python3")
def test_it_runs_under_the_system_python(world):
    env = {**os.environ, "HOME": str(world.home), walls.CONFIG_ENV: str(world.config)}
    out = subprocess.run(["/usr/bin/python3", str(SCRIPT), "status"], env=env, text=True, capture_output=True)
    assert out.returncode == 0 and "larkspur" in out.stdout, out.stderr
