"""adopt: take over a copy-install (pristine or edited) and uninstall: put plain copies back."""

import json
import os
from pathlib import Path

import pytest

from equerry.kit import regions, state as st
from equerry.kit.adopt import run_adopt, run_uninstall
from kit_support import block_text, commit, copy_install, make_home, make_source

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def world(tmp_path):
    """A shipping repository with history (v1 then v2), and a home holding the v1 copy-install."""
    repo = make_source(tmp_path / "repo", tag="1")
    commit(repo, "v1")
    v1 = make_source(tmp_path / "v1", tag="1")
    make_source(repo, tag="2", version="1.0.1")
    commit(repo, "v2")
    home = make_home(tmp_path)
    return repo, v1, home


def _hook_entries(home):
    settings = json.loads((home / ".claude/settings.json").read_text())
    return {k: v for k, v in settings["hooks"].items() if k != "SessionStart"}


def test_adopt_a_pristine_copy_install(world):
    repo, v1, home = world
    copy_install(home, v1)
    settings_before = _hook_entries(home)
    outcome = run_adopt(home=home, source=repo)
    assert outcome.status == "applied" and "held: none" in outcome.message
    lay = st.layout(home)
    skill = home / ".claude/skills/fix-at-source"
    assert skill.is_symlink() and (skill / "SKILL.md").is_file()
    assert "version 1" not in (skill / "SKILL.md").read_text() and "The rule, 1." in (skill / "SKILL.md").read_text()
    assert (home / ".claude/hooks/fix_at_source.py").is_symlink()
    assert os.path.realpath(skill).startswith(os.path.realpath(lay.generation(0)))
    assert st.link_generation(lay.current) == 0 and st.link_generation(lay.last_good) == 0
    assert _hook_entries(home) == settings_before  # the entries stay as they were
    claude_md = (home / ".claude/CLAUDE.md").read_text()
    assert claude_md.startswith("# My notes\n\nMine.") and "@~/.local/share/equerry-kit/sources/equerry/current/claude-md/fix-at-source.md" in claude_md
    assert "version 1" not in claude_md  # the text now lives in the generation
    assert lay.bootstrap.is_file() and os.access(lay.bootstrap, os.X_OK)
    start = json.loads((home / ".claude/settings.json").read_text())["hooks"]["SessionStart"]
    assert len(start) == 1 and str(lay.bootstrap) in start[0]["hooks"][0]["command"]
    state = st.load_state(lay)
    assert state["held"] == [] and sorted(state["accepted"]["skills"]) == ["equerry-project", "fix-at-source"]


def test_adopt_does_not_rewrite_settings_hooks_when_they_match(world):
    repo, v1, home = world
    copy_install(home, v1)
    before = json.loads((home / ".claude/settings.json").read_text())
    run_adopt(home=home, source=repo)
    after = json.loads((home / ".claude/settings.json").read_text())
    after["hooks"].pop("SessionStart")
    assert after == before


def test_adopt_an_old_block_without_an_end_marker(tmp_path):
    repo = make_source(tmp_path / "repo", tag="1", end_marker=False)
    commit(repo, "old")
    old = make_source(tmp_path / "old", tag="1", end_marker=False)
    make_source(repo, tag="2")
    commit(repo, "new")
    home = make_home(tmp_path)
    copy_install(home, old)
    assert "held: none" in run_adopt(home=home, source=repo).message
    text = (home / ".claude/CLAUDE.md").read_text()
    assert regions.count_regions(text, "fix-at-source block") == 1 and "<!-- /equerry: fix-at-source block -->" in text


def test_adopt_an_edited_block_keeps_it_stages_the_shipped_one_and_holds_the_item(world):
    repo, v1, home = world
    copy_install(home, v1, block=block_text("1").replace("The rule", "My own rule"))
    before = (home / ".claude/CLAUDE.md").read_text()
    outcome = run_adopt(home=home, source=repo)
    assert "instruction:fix-at-source" in outcome.message
    assert (home / ".claude/CLAUDE.md").read_text() == before
    lay = st.layout(home)
    pending = lay.generation(0) / "pending/claude-md/fix-at-source.md"
    assert "The rule, version 2." in pending.read_text()
    held = st.load_state(lay)["held"]
    assert [h["item"] for h in held] == ["instruction:fix-at-source"] and held[0]["pending"].endswith("fix-at-source.md")
    assert (home / ".claude/skills/fix-at-source").is_symlink()  # the other items were still adopted


def test_adopt_an_edited_skill_keeps_the_persons_file(world):
    repo, v1, home = world
    copy_install(home, v1)
    (home / ".claude/skills/fix-at-source/SKILL.md").write_text("---\nname: fix-at-source\ndescription: mine\n---\nMine.\n")
    run_adopt(home=home, source=repo)
    skill = home / ".claude/skills/fix-at-source"
    assert not skill.is_symlink() and "Mine." in (skill / "SKILL.md").read_text()
    lay = st.layout(home)
    assert (lay.generation(0) / "pending/skills/fix-at-source/SKILL.md").is_file()
    assert st.load_state(lay)["held"][0]["item"] == "skill:fix-at-source"


def test_adopt_into_an_empty_home_installs(world):
    repo, _, home = world
    run_adopt(home=home, source=repo)
    assert (home / ".claude/skills/fix-at-source/SKILL.md").is_file()
    assert (home / ".claude/CLAUDE.md").is_file() and (home / ".claude/settings.json").is_file()
    assert run_adopt(home=home, source=repo).status == "up-to-date"


def test_adopt_leaves_an_invalid_settings_file_alone(world):
    repo, v1, home = world
    copy_install(home, v1)
    (home / ".claude/settings.json").write_text("{ nope")
    run_adopt(home=home, source=repo)
    assert (home / ".claude/settings.json").read_text() == "{ nope"
    items = {h["item"] for h in st.load_state(st.layout(home))["held"]}
    assert {"settings:hooks", "settings:bootstrap"} <= items


def test_uninstall_puts_back_plain_copies(world):
    repo, v1, home = world
    copy_install(home, v1)
    run_adopt(home=home, source=repo)
    outcome = run_uninstall(home=home)
    assert outcome.status == "applied"
    skill, hook = home / ".claude/skills/fix-at-source", home / ".claude/hooks/fix_at_source.py"
    assert skill.is_dir() and not skill.is_symlink() and hook.is_file() and not hook.is_symlink()
    assert "The rule, 1." in (skill / "SKILL.md").read_text()  # generation 0 is what they had
    assert (home / ".claude/CLAUDE.md").read_text().strip() == "# My notes\n\nMine."
    assert "SessionStart" not in json.loads((home / ".claude/settings.json").read_text())["hooks"]
    assert st.layout(home).data_dir.is_dir()


def test_uninstall_keeps_a_block_the_person_edited(world):
    repo, v1, home = world
    run_adopt(home=home, source=repo)
    path = home / ".claude/CLAUDE.md"
    path.write_text(path.read_text().replace("@~/", "@~/ (my note) "))
    run_uninstall(home=home)
    assert "my note" in path.read_text()


def test_the_ledger_names_no_absolute_path_and_no_file_contents(world):
    repo, v1, home = world
    copy_install(home, v1, block=block_text("1").replace("The rule", "SECRET-EDIT"))
    run_adopt(home=home, source=repo)
    text = st.layout(home).ledger_file.read_text()
    assert str(home) not in text and "SECRET-EDIT" not in text and "Mine." not in text
