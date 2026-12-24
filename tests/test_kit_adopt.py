"""adopt: take over a copy-install (pristine or edited) and uninstall: put plain copies back."""

import json
import os
import shutil
from pathlib import Path

import pytest

from equerry.kit import regions, state as st
from equerry.kit.adopt import run_adopt, run_uninstall
from equerry.kit.checks import run_checks
from equerry.kit.update import accept, run_update
from kit_support import block_text, commit, copy_install, git, make_home, make_source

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


# --- adopt after uninstall: a new install ------------------------------------------------------

def _skill(home):
    return home / ".claude/skills/fix-at-source"


def test_adopt_after_uninstall_installs_again(world):
    repo, v1, home = world
    copy_install(home, v1)
    run_adopt(home=home, source=repo)
    run_uninstall(home=home)
    assert run_adopt(home=home, source=repo).status == "applied"
    lay = st.layout(home)
    assert _skill(home).is_symlink() and (home / ".claude/hooks/fix_at_source.py").is_symlink()
    assert "@~/" in (home / ".claude/CLAUDE.md").read_text()
    assert len(json.loads((home / ".claude/settings.json").read_text())["hooks"]["SessionStart"]) == 1
    state = st.load_state(lay)
    assert (state["held"], state["paused"], state["uninstalled"], state["kit_code_verified"]) == ([], False, False, [0])
    assert run_checks(home=home, base=lay.current) == []
    assert run_adopt(home=home, source=repo).status == "up-to-date"  # and only once


def test_adopt_after_uninstall_takes_the_release_it_is_given(world, tmp_path):
    """Not generation 0 of the install before: that one goes to the trash, with everything beside it."""
    repo, _, home = world
    run_adopt(home=home, source=repo)
    assert run_update(home=home, source=make_source(tmp_path / "v3", tag="3", version="1.0.3"), yes=True).status == "applied"
    run_uninstall(home=home)
    make_source(repo, tag="4", version="1.0.4")
    commit(repo, "v4")
    (home / ".claude/hooks/fix_at_source.py").unlink()  # absent: installed from the release given
    assert run_adopt(home=home, source=repo).status == "applied"
    lay = st.layout(home)
    assert st.generation_numbers(lay) == [0] and st.load_state(lay)["release"]["version"] == "1.0.4"
    assert "# 4" in (home / ".claude/hooks/fix_at_source.py").read_text()
    [old] = [p for p in lay.trash_dir.iterdir() if "-uninstalled-" in p.name]
    assert st.generation_numbers(st.Layout(home)) == [0] and sorted(p.name for p in (old / "generations").iterdir()) == ["0", "1"]


def test_what_was_edited_after_uninstall_is_held_not_replaced(world):
    repo, v1, home = world
    copy_install(home, v1)
    run_adopt(home=home, source=repo)
    run_uninstall(home=home)
    mine = "---\nname: fix-at-source\ndescription: mine\n---\nMine.\n"
    (_skill(home) / "SKILL.md").write_text(mine)
    run_adopt(home=home, source=repo)
    assert not _skill(home).is_symlink() and (_skill(home) / "SKILL.md").read_text() == mine
    assert [h["item"] for h in st.load_state(st.layout(home))["held"]] == ["skill:fix-at-source"]


def test_a_block_edited_before_uninstall_still_imports_a_file_that_exists(world):
    """uninstall keeps an edited block, whose import names a file of ``current``: it exists all along."""
    repo, _, home = world
    run_adopt(home=home, source=repo)
    path = home / ".claude/CLAUDE.md"
    path.write_text(path.read_text().replace("@~/", "My note.\n@~/"))
    before = path.read_text()

    def imported():
        [line] = [line for line in path.read_text().splitlines() if line.startswith("@~/")]
        return home / line.removeprefix("@~/")

    run_uninstall(home=home)
    assert path.read_text() == before and imported().is_file()
    run_adopt(home=home, source=repo)
    assert path.read_text() == before and imported().is_file()
    assert [h["item"] for h in st.load_state(st.layout(home))["held"]] == ["instruction:fix-at-source"]


def test_an_adopt_that_cannot_read_its_source_changes_nothing_after_uninstall(world, tmp_path):
    repo, _, home = world
    run_adopt(home=home, source=repo)
    run_uninstall(home=home)
    lay = st.layout(home)
    before = st.load_state(lay)
    assert run_adopt(home=home, source=tmp_path / "nothing-here").status == "error"
    assert st.load_state(lay) == before and st.generation_numbers(lay) == [0]


def test_an_adopt_after_uninstall_that_crashed_is_resumed(world, monkeypatch):
    repo, _, home = world
    run_adopt(home=home, source=repo)
    run_uninstall(home=home)

    def crash(*args, **kw):
        raise KeyboardInterrupt
    with monkeypatch.context() as patch:
        patch.setattr("equerry.kit.adopt._finish", crash)
        with pytest.raises(KeyboardInterrupt):
            run_adopt(home=home, source=repo)
    assert run_adopt(home=home, source=repo).status == "applied"
    assert _skill(home).is_symlink() and st.load_state(st.layout(home))["held"] == []


def test_after_uninstall_nothing_updates_what_is_no_longer_installed(world, tmp_path):
    repo, _, home = world
    run_adopt(home=home, source=repo)
    run_uninstall(home=home)
    lay = st.layout(home)
    before = {p: p.read_bytes() for p in (home / ".claude").rglob("*") if p.is_file()}
    outcome = run_update(home=home, source=make_source(tmp_path / "v3", tag="3", version="1.0.3"), yes=True)
    assert outcome.status == "not-installed" and "adopt" in outcome.message
    assert {p: p.read_bytes() for p in (home / ".claude").rglob("*") if p.is_file()} == before
    assert st.generation_numbers(lay) == [0]


def test_uninstall_leaves_no_link_to_a_skill_only_the_live_version_has(world, tmp_path, monkeypatch):
    repo, _, home = world
    run_adopt(home=home, source=repo)
    monkeypatch.setattr("equerry.kit.release.SHIPPED_SKILLS", ("fix-at-source", "equerry-project", "extra"))
    wide = make_source(tmp_path / "v3", tag="3", version="1.0.3", extra_skill="extra")
    run_update(home=home, source=wide, yes=True)
    accept("1.0.3", home=home)
    assert run_update(home=home, source=wide, yes=True).status == "applied"
    run_uninstall(home=home)
    extra = home / ".claude/skills/extra"
    assert not extra.is_symlink() and (extra / "SKILL.md").is_file()


def test_adopt_after_uninstall_follows_the_repository_that_was_saved(world, monkeypatch):
    repo, _, home = world
    run_adopt(home=home, url=str(repo), ref=git(repo, "branch", "--show-current").strip())
    saved = {k: st.load_state(st.layout(home))[k] for k in ("source_url", "channel")}
    run_uninstall(home=home)
    assert run_adopt(home=home).status == "applied"
    assert {k: st.load_state(st.layout(home))[k] for k in ("source_url", "channel")} == saved


@pytest.mark.parametrize("before", ["edited", "absent"])
def test_what_was_written_while_an_adopt_was_interrupted_is_held(world, monkeypatch, before):
    """Generation 0 is built, nothing is placed yet; the person writes; the adopt is run again."""
    repo, v1, home = world
    if before == "edited":
        copy_install(home, v1)

    def crash(*args, **kw):
        raise KeyboardInterrupt
    with monkeypatch.context() as patch:
        patch.setattr("equerry.kit.adopt.place_release", crash)
        with pytest.raises(KeyboardInterrupt):
            run_adopt(home=home, source=repo)
    mine = {_skill(home) / "SKILL.md": "---\nname: fix-at-source\ndescription: mine\n---\nMine.\n",
            home / ".claude/hooks/fix_at_source.py": "import sys\nsys.exit(0)  # mine\n"}
    for path, text in mine.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    assert run_adopt(home=home, source=repo).status == "applied"
    assert {p: p.read_text() for p in mine} == mine
    held = {h["item"] for h in st.load_state(st.layout(home))["held"]}
    assert held == {"skill:fix-at-source", "hook:fix_at_source.py"}
    for item in held:
        assert accept(item, home=home).status == "applied"
    assert _skill(home).is_symlink()


@pytest.mark.parametrize("at", ["while copying", "after the link went"])
def test_an_uninstall_that_was_interrupted_is_finished_by_the_next(world, at):
    repo, _, home = world
    run_adopt(home=home, source=repo)
    half = _skill(home).with_name(".fix-at-source.restoring")
    if at == "while copying":
        half.mkdir()
    else:
        shutil.copytree(_skill(home), half)
        _skill(home).unlink()
    assert run_uninstall(home=home).status == "applied"
    assert not _skill(home).is_symlink() and (_skill(home) / "SKILL.md").is_file() and not half.exists()


def test_adopt_after_uninstall_keeps_the_way_the_block_was_written(world):
    repo, _, home = world
    run_adopt(home=home, source=repo, block_mode="inline")
    run_uninstall(home=home)
    run_adopt(home=home, source=repo)
    assert st.load_state(st.layout(home))["block_mode"] == "inline"
    assert "@~/" not in (home / ".claude/CLAUDE.md").read_text()


def test_an_install_uninstalled_by_an_earlier_version_is_told_what_to_do(world):
    repo, _, home = world
    run_adopt(home=home, source=repo)
    run_uninstall(home=home)
    st.edit_state(st.layout(home), lambda s: s.update(uninstalled=False))  # what it left
    assert "uninstall" in run_adopt(home=home, source=repo).message
    run_uninstall(home=home)
    assert run_adopt(home=home, source=repo).status == "applied"
