"""A made-up client's team: made in one command, valid, found by its code name, and checked."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from equerry import client, projects, walls

NEW = {"code": "larkspur", "principal": "ada-example", "repo": "example-org/acme-port"}


@pytest.fixture
def made(tmp_path):
    folder = tmp_path / "projects" / "acme-port"
    folder.mkdir(parents=True)
    return folder, client.new(folder, **NEW, names=["acme"], sessions=["acme-lead"])


def test_new_writes_a_team_led_by_its_main_agent(made):
    folder, out = made
    assert json.loads((folder / ".claude/settings.json").read_text())["agent"] == "team-lead"
    assert (folder / ".claude/agents/delivery-manager.md").is_file()
    assert yaml.safe_load((folder / ".claude/agents/team-lead.md").read_text().split("---")[1])["name"] == "team-lead"
    assert projects.load_card(folder / "project.yaml")["name"] == "larkspur"
    assert walls.load_wall(folder / walls.WALL_FILE).sessions == ("acme-lead",)
    for team in client.DFLT_TEAMS:
        assert (folder / "teams" / team / "engagement.md").is_file()
        assert (folder / ".claude/agents" / f"{team}-lead.md").resolve().is_file()
        assert (folder / ".claude/skills" / f"equerry-{team}" / "SKILL.md").is_file()
    left = [p for p in folder.rglob("*") if p.is_file() and not p.is_symlink() and "{{" in p.read_text()]
    assert not left, "a field was not filled"


def test_new_keeps_what_is_there(tmp_path):
    (tmp_path / "PLAN.md").write_text("mine")
    out = client.new(tmp_path, **NEW)
    assert "PLAN.md" in out["kept"] and (tmp_path / "PLAN.md").read_text() == "mine"
    assert client.new(tmp_path, **NEW)["written"] == []


def test_a_bad_code_name_writes_nothing(tmp_path):
    with pytest.raises(projects.ProjectError):
        client.new(tmp_path, **{**NEW, "code": "Not A Slug"})
    assert not list(tmp_path.iterdir())


def test_check_reports_dead_links_and_missing_experts(made):
    folder, _ = made
    page = folder / "TEAM.md"
    page.write_text(page.read_text().replace("experts-org: OWNER", "experts-org: example-experts")
                    + "\n[gone](docs/gone.md) [old](https://github.com/example-experts/old/blob/main/README.md) old-code\n")

    def gh(*args):
        if args[:2] == ("repo", "list"):
            return True, "old\nold-code\nvb\n"
        return ("example-experts/old/" not in args[1], "HTTP 404")

    got = client.check(folder, gh=gh)["problems"]
    assert got == ["dead link: docs/gone.md", "dead link: https://github.com/example-experts/old/blob/main/README.md",
                   "expert not on the page: example-experts/vb"]


def test_check_finds_what_crossed_into_a_shared_repository(made):
    folder, _ = made
    card = folder / "project.yaml"
    card.write_text(card.read_text() + "shared:\n  - {repo: example-org/for-them, never: ['LATER\\.md', 'secret plan']}\n")

    def clone(repo, into):
        def git(*args):
            subprocess.run(["git", "-C", into, "-c", "user.name=a", "-c", "user.email=a@example.org", *args], check=True, capture_output=True)
        git("init", "-q")
        for name, text in {"ok.md": "fine", "sub/notes.md": "see the Secret Plan"}.items():
            (Path(into) / name).parent.mkdir(exist_ok=True)
            (Path(into) / name).write_text(text)
        git("add", "-A")
        git("commit", "-qm", "Fine")
        git("commit", "-q", "--allow-empty", "-m", "From LATER.md")
        (Path(into) / "sub" / "gone.md").write_text("secret plan")
        git("add", "-A")
        git("commit", "-qm", "Add")
        git("rm", "-q", "sub/gone.md")
        git("commit", "-qm", "Remove")
        (Path(into) / "sub" / "secret plan.md").write_text("x")

    got = client.check(folder, gh=lambda *a: (True, ""), clone=clone)["problems"]
    assert got[:2] == ["example-org/for-them: sub/notes.md holds something that must not be there",
                       "example-org/for-them: a file name in sub must not be there"]
    assert sum("the message of commit" in g for g in got) == 1
    assert sum("it stays in the history" in g for g in got) == 2  # the first commit, and what was removed since
    assert "LATER" not in str(got[:5]) and "secret" not in str(got).lower() and len(got) == 6


def test_a_name_with_signs_in_it_is_hidden_as_written(tmp_path):
    client.new(tmp_path / "x", code="larkspur", principal="ada", repo="example/x", names=["C++ Corp"], link=False)
    assert walls.neutralise("for C++ Corp", walls.load([tmp_path], strict=True)) == "for larkspur"


def test_check_reports_a_section_that_is_gone(made):
    page = made[0] / "TEAM.md"
    page.write_text(page.read_text() + "\n[a](LATER.md#keeping-this-page-true) [b](LATER.md#gone)\n")
    got = client.check(made[0], gh=lambda *a: (True, ""))["problems"]
    assert "no such section: LATER.md#gone" in got and len(got) == 2


def test_check_reports_a_followed_page_that_is_gone(made):
    (made[0] / "LATER.md").unlink()
    got = client.check(made[0], gh=lambda *a: (True, ""))["problems"]
    assert "followed page missing: LATER.md" in got and "dead link: LATER.md" in got


def test_check_says_when_the_experts_are_not_named(made):
    assert client.check(made[0], gh=lambda *a: (True, ""))["problems"] == [
        "TEAM.md does not say which organisation holds the experts (experts-org)"]


def _registry(tmp_path, **more):
    folder = tmp_path / "host" / "projects"
    folder.mkdir(parents=True, exist_ok=True)
    entry = {"schema": "equerry/project-entry/v1", "name": "larkspur", "confidential": True, "status": "active", **more}
    (folder / "larkspur.yaml").write_text(yaml.safe_dump(entry))
    return folder


def test_a_confidential_entry_says_only_its_code_name_and_resolves(made, tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("PP", raising=False)
    registry = _registry(tmp_path)
    assert projects.main(["resolve", str(registry), "Larkspur"]) == 0
    assert json.loads(capsys.readouterr().out)["path"] == str(made[0])
    assert projects.main(["list", str(registry)]) == 0
    assert "acme" not in capsys.readouterr().out
    made[0].joinpath("project.yaml").unlink()
    assert projects.main(["resolve", str(registry), "larkspur"]) == 1


@pytest.mark.parametrize("leak", [{"repo": "o/acme"}, {"path": "$PP/acme"}, {"summary": "acme"}, {"aliases": ["acme"]}])
def test_a_confidential_entry_may_say_nothing_else(tmp_path, leak):
    with pytest.raises(projects.ProjectError):
        projects.load_registry(_registry(tmp_path, **leak))


def _said(text, **more):
    return {"type": "user", "message": {"content": text}, **more}


def _call(agent):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "input": {"subagent_type": agent}}]}}


@pytest.mark.parametrize("entries,asks", [
    ([_said("let us also test a sale")], True),
    ([_said("let us also test a sale"), _call("legal-lead")], True),
    ([_said("let us also test a sale"), _call("delivery-manager")], False),
    ([_said("one"), _call("delivery-manager"), _said("two")], True),
    ([_said("one"), _call("delivery-manager"), _said("<task-notification>done</task-notification>")], False),
    ([_said([{"type": "text", "text": "one"}]), _said([{"type": "tool_result", "content": "x"}])], True),
    ([], False),
])
def test_the_stop_hook_asks_once_for_what_was_said(made, tmp_path, entries, asks):
    transcript = tmp_path / "t.jsonl"
    transcript.write_text("".join(json.dumps(e) + "\n" for e in entries) + "not json\n")

    def stop(**more):
        out = subprocess.run([sys.executable, str(made[0] / ".claude/hooks/file_before_stop.py")], text=True,
                             input=json.dumps({"transcript_path": str(transcript), **more}), capture_output=True)
        assert out.returncode == 0 and not out.stderr
        return bool(out.stdout) and json.loads(out.stdout)["decision"] == "block"

    assert stop() is asks
    assert stop(stop_hook_active=True) is False
