"""Cases at the edges of an install: a home folder that is a link, an install put back or cut short,
an item no longer shipped. Every home here is a temporary folder."""

import contextlib
import json
import os
import shutil

import pytest

from equerry.kit import state as st, update as update_module
from equerry.kit.adopt import run_adopt, run_uninstall
from equerry.kit.checks import run_checks
from equerry.kit.hashing import tree_hash
from equerry.kit.place import link_placer, switch_link
from equerry.kit.update import accept, run_update
from kit_support import block_text, copy_install, make_home, make_source

SKILL, HOOK = ".claude/skills/fix-at-source", ".claude/hooks/fix_at_source.py"


def _held(home):
    return [h["item"] for h in st.load_state(st.layout(home))["held"]]


def _healthy(home):
    return run_checks(home=home, base=st.layout(home).current) == []


# --- a folder on the way that is a link -------------------------------------------------------

def _linked(home, tmp, what):
    """``home`` with ``what`` of it elsewhere, behind a link."""
    real = tmp / "elsewhere" / "deep" / "er" / what.replace("/", "_")
    real.parent.mkdir(parents=True)
    path = home / what
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        shutil.move(str(path), str(real))
    else:
        real.mkdir()
    path.symlink_to(real, target_is_directory=True)


@pytest.mark.parametrize("what", [".claude", ".claude/skills", ".claude/hooks", ".local", ".local/share", ".local/share/equerry-kit"])
@pytest.mark.parametrize("copied", [True, False])
def test_an_install_works_where_a_folder_is_a_link(tmp_path, what, copied):
    home, v1 = make_home(tmp_path), make_source(tmp_path / "v1", tag="1")
    if copied:
        copy_install(home, v1)
    _linked(home, tmp_path, what)
    assert run_adopt(home=home, source=v1).status == "applied"
    assert _held(home) == [] and _healthy(home)
    assert "Body 1" in (home / SKILL / "SKILL.md").read_text() and (home / HOOK).is_file()
    v2 = make_source(tmp_path / "v2", tag="2", version="1.0.1")
    assert run_update(home=home, source=v2, yes=True).status == "applied"
    assert _held(home) == [] and _healthy(home) and (home / what).is_symlink()
    assert "Body 2" in (home / SKILL / "SKILL.md").read_text()
    before = os.readlink(home / SKILL)
    run_update(home=home, source=v2, yes=True)
    assert os.readlink(home / SKILL) == before  # settled
    run_uninstall(home=home)
    assert not (home / SKILL).is_symlink() and (home / SKILL / "SKILL.md").is_file()


def test_links_an_earlier_version_made_there_are_made_again(tmp_path):
    home, v1 = make_home(tmp_path), make_source(tmp_path / "v1", tag="1")
    _linked(home, tmp_path, ".claude")
    run_adopt(home=home, source=v1)
    lay = st.layout(home)
    for live in (home / SKILL, home / HOOK):
        value = os.path.relpath(lay.current / live.relative_to(home / ".claude"), live.parent)
        live.unlink()
        live.symlink_to(value)
        assert not live.exists()
    run_update(home=home, source=v1, yes=True)
    assert _held(home) == [] and _healthy(home)


def test_a_link_keeps_its_short_target_where_no_folder_is_a_link(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    switch_link(tmp_path / "a" / "link", tmp_path / "b")
    assert os.readlink(tmp_path / "a" / "link") == os.path.join("..", "b")
    ino = os.lstat(tmp_path / "a" / "link").st_ino
    link_placer(tmp_path / "a" / "link", tmp_path / "b")
    assert os.lstat(tmp_path / "a" / "link").st_ino == ino  # left alone


# --- adopt after uninstall ----------------------------------------------------------------------

def test_what_uninstall_put_back_is_not_the_person_s_edit(tmp_path):
    """The next source has no history, so nothing in it names the version before; it also asks for one event more."""
    home = make_home(tmp_path)
    run_adopt(home=home, source=make_source(tmp_path / "v1", tag="1"))
    run_uninstall(home=home)
    v2 = make_source(tmp_path / "v2", tag="2", version="1.0.1", events=("SubagentStop",))
    assert run_adopt(home=home, source=v2).status == "applied"
    assert _held(home) == [] and _healthy(home)
    events = json.loads((home / ".claude/settings.json").read_text())["hooks"]
    assert "SubagentStop" in events and len(events["Stop"]) == 1
    assert "left" not in st.load_state(st.layout(home))


def test_what_was_edited_after_uninstall_is_still_held(tmp_path):
    home = make_home(tmp_path)
    run_adopt(home=home, source=make_source(tmp_path / "v1", tag="1"))
    run_uninstall(home=home)
    (home / HOOK).write_text("import sys\nsys.exit(0)  # mine\n")
    path = home / ".claude/settings.json"
    settings = json.loads(path.read_text())
    settings["hooks"]["Stop"][0]["hooks"][0]["timeout"] = 99
    path.write_text(json.dumps(settings))
    run_adopt(home=home, source=make_source(tmp_path / "v2", tag="2", version="1.0.1", events=("SubagentStop",)))
    assert set(_held(home)) == {"hook:fix_at_source.py", "settings:hooks"}
    assert "# mine" in (home / HOOK).read_text() and json.loads(path.read_text())["hooks"]["Stop"][0]["hooks"][0]["timeout"] == 99


def test_entries_removed_after_uninstall_come_back_with_the_next_adopt(tmp_path):
    home, v1 = make_home(tmp_path), make_source(tmp_path / "v1", tag="1")
    run_adopt(home=home, source=v1)
    run_uninstall(home=home)
    (home / ".claude/settings.json").write_text("{}")
    run_adopt(home=home, source=v1)
    assert _held(home) == [] and _healthy(home)


# --- an item no longer shipped --------------------------------------------------------------------

@pytest.fixture
def dropped(tmp_path, monkeypatch):
    """An install whose live release no longer ships the skill ``extra``."""
    from equerry.kit import release
    home, shipped = make_home(tmp_path), release.SHIPPED_SKILLS
    monkeypatch.setattr(release, "SHIPPED_SKILLS", (*shipped, "extra"))
    run_adopt(home=home, source=make_source(tmp_path / "v1", tag="1"))
    assert (home / ".claude/skills/extra/SKILL.md").is_file()
    monkeypatch.setattr(release, "SHIPPED_SKILLS", shipped)
    return home, make_source(tmp_path / "v2", tag="2", version="1.0.1")


def test_the_link_of_an_item_no_longer_shipped_goes(dropped):
    home, v2 = dropped
    skills = home / ".claude/skills"
    (skills / "mine").symlink_to(home / "nowhere")  # a dangling link of the person's own stays
    assert run_update(home=home, source=v2, yes=True).status == "applied"
    assert not (skills / "extra").is_symlink() and (skills / "mine").is_symlink() and _healthy(home)
    assert "no-longer-shipped" in [r["action"] for r in st.read_ledger(st.layout(home))]


def test_uninstall_leaves_no_such_link_either(dropped):
    home, v2 = dropped
    run_update(home=home, source=v2, yes=True)
    lay = st.layout(home)
    (home / ".claude/skills/extra").symlink_to(os.path.relpath(lay.current / "skills/extra", home / ".claude/skills"))
    run_uninstall(home=home)
    assert not (home / ".claude/skills/extra").is_symlink()


# --- an adopt that was interrupted ------------------------------------------------------------------

@pytest.mark.parametrize("at", ["place_release", "_finish"])
@pytest.mark.parametrize("mode", ["import", "inline"])
@pytest.mark.parametrize("copied", [True, False])
def test_an_interrupted_adopt_resumed_with_another_release_is_that_release(tmp_path, monkeypatch, at, mode, copied):
    home, v1 = make_home(tmp_path), make_source(tmp_path / "v1", tag="1")
    v2 = make_source(tmp_path / "v2", tag="2", version="1.0.1", events=("SubagentStop",))
    if copied:
        copy_install(home, v1)

    def crash(*args, **kw):
        raise KeyboardInterrupt
    with monkeypatch.context() as patch:
        patch.setattr(f"equerry.kit.adopt.{at}", crash)
        with pytest.raises(KeyboardInterrupt):
            run_adopt(home=home, source=v1, block_mode=mode)
    assert run_adopt(home=home, source=v2, block_mode=mode).status == "applied"
    lay = st.layout(home)
    assert _held(home) == [] and _healthy(home)
    assert json.loads((lay.generation(0) / "release.json").read_text())["version"] == "1.0.1"
    assert "SubagentStop" in json.loads((home / ".claude/settings.json").read_text())["hooks"]
    if at == "_finish" or not copied:  # else the person's copy, of the version before, is what was adopted
        assert "Body 2" in (home / SKILL / "SKILL.md").read_text() and "# 2" in (home / HOOK).read_text()
        rule = home / ".claude/CLAUDE.md" if mode == "inline" else lay.current / "claude-md/fix-at-source.md"
        assert "version 2" in rule.read_text()
    assert run_update(home=home, source=v2, yes=True).status in ("applied", "up-to-date")
    assert "Body 2" in (home / SKILL / "SKILL.md").read_text() and _held(home) == []


def test_an_edit_before_such_an_adopt_stays_the_person_s(tmp_path, monkeypatch):
    home, v1 = make_home(tmp_path), make_source(tmp_path / "v1", tag="1")
    copy_install(home, v1, block=block_text("1").replace("The rule", "My rule"))

    def crash(*args, **kw):
        raise KeyboardInterrupt
    with monkeypatch.context() as patch:
        patch.setattr("equerry.kit.adopt._finish", crash)
        with pytest.raises(KeyboardInterrupt):
            run_adopt(home=home, source=v1)
    run_adopt(home=home, source=make_source(tmp_path / "v2", tag="2", version="1.0.1"))
    assert _held(home) == ["instruction:fix-at-source"] and "My rule" in (home / ".claude/CLAUDE.md").read_text()


# --- a staged copy ----------------------------------------------------------------------------------

def test_a_staged_copy_is_there_whole_or_not_at_all(tmp_path, monkeypatch):
    home, v1 = make_home(tmp_path), make_source(tmp_path / "v1", tag="1")
    run_adopt(home=home, source=v1)
    (home / SKILL).unlink()
    (home / SKILL).mkdir()
    (home / SKILL / "SKILL.md").write_text("---\nname: fix-at-source\ndescription: mine\n---\nMine.\n")
    tried = []

    def full_disk(src, dst, *args, **kw):
        tried.append(dst)
        os.makedirs(dst)
        open(os.path.join(dst, "SKILL.md"), "w").close()
        raise OSError(28, "No space left on device")
    v2 = make_source(tmp_path / "v2", tag="2", version="1.0.1")
    with monkeypatch.context() as patch:
        patch.setattr(update_module.shutil, "copytree", full_disk)
        with contextlib.suppress(OSError):
            run_update(home=home, source=v2, yes=True)
    assert tried
    run_update(home=home, source=v2, yes=True)
    lay = st.layout(home)
    [held] = [h for h in st.load_state(lay)["held"] if h["item"] == "skill:fix-at-source"]
    staged = home / held["pending"]
    assert tree_hash(staged) == tree_hash(staged.parents[2] / "skills/fix-at-source")
    assert [p.name for p in staged.parent.iterdir()] == ["fix-at-source"]
    assert accept("skill:fix-at-source", home=home).status == "applied" and _healthy(home)


def test_a_staged_copy_that_was_cut_short_is_made_again(tmp_path):
    home, v1 = make_home(tmp_path), make_source(tmp_path / "v1", tag="1")
    copy_install(home, v1)
    run_adopt(home=home, source=v1)
    lay = st.layout(home)
    comp = next(c for c in json.loads((lay.generation(0) / "release.json").read_text())["components"] if c["id"] == "skill:fix-at-source")
    staged = update_module.copy_pending(lay, comp, 0)
    whole = tree_hash(staged)
    (staged / "references/settings.md").unlink()
    assert tree_hash(update_module.copy_pending(lay, comp, 0)) == whole
