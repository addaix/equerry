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
from equerry.kit.update import accept, decline, mark_verified, rollback, run_update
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


@pytest.mark.parametrize("tag", ["1", "2"])
def test_an_edit_made_through_the_link_is_held_after_an_uninstall(tmp_path, tag):
    home, v1 = make_home(tmp_path), make_source(tmp_path / "v1", tag="1")
    run_adopt(home=home, source=v1)
    (home / SKILL / "SKILL.md").write_text("---\nname: fix-at-source\ndescription: mine\n---\nMine.\n")
    (home / HOOK).write_text("import sys\nsys.exit(0)  # mine\n")
    run_uninstall(home=home)
    v2 = make_source(tmp_path / "v2", tag="2", version="1.0.1")
    run_adopt(home=home, source=v1 if tag == "1" else v2)
    assert set(_held(home)) == {"skill:fix-at-source", "hook:fix_at_source.py"}
    run_update(home=home, source=v2, yes=True)
    assert "Mine." in (home / SKILL / "SKILL.md").read_text() and "# mine" in (home / HOOK).read_text()


def test_a_copy_kept_through_two_uninstalls_is_still_the_kit_s(tmp_path):
    """Generation 0 of the second install holds the first one's version, which its own release does not know."""
    home = make_home(tmp_path)
    for n in ("1", "2", "3"):
        run_adopt(home=home, source=make_source(tmp_path / f"v{n}", tag=n, version=f"1.0.{n}"))
        assert _held(home) == [] and _healthy(home)
        run_uninstall(home=home)


def test_an_event_the_person_removed_stays_removed(tmp_path):
    home = make_home(tmp_path)
    run_adopt(home=home, source=make_source(tmp_path / "v1", tag="1"))
    v2 = make_source(tmp_path / "v2", tag="2", version="1.0.1", events=("SubagentStop",))
    run_update(home=home, source=v2, yes=True)
    accept("release", home=home)
    run_update(home=home, source=v2, yes=True)
    path = home / ".claude/settings.json"
    settings = json.loads(path.read_text())
    del settings["hooks"]["SubagentStop"]
    path.write_text(json.dumps(settings))
    run_uninstall(home=home)
    run_adopt(home=home, source=v2)
    assert _held(home) == ["settings:hooks"] and "SubagentStop" not in json.loads(path.read_text())["hooks"]


def test_a_key_of_the_person_s_own_beside_a_hook_is_kept(tmp_path):
    home = make_home(tmp_path)
    run_adopt(home=home, source=make_source(tmp_path / "v1", tag="1"))
    run_uninstall(home=home)
    path = home / ".claude/settings.json"
    settings = json.loads(path.read_text())
    settings["hooks"]["Stop"][0]["note"] = "mine"
    path.write_text(json.dumps(settings))
    run_adopt(home=home, source=make_source(tmp_path / "v2", tag="2", version="1.0.1", events=("SubagentStop",)))
    assert json.loads(path.read_text())["hooks"]["Stop"][0]["note"] == "mine"


@pytest.mark.parametrize("left", ["x", [], 7, {"files": None}, {"files": [1, {}]}, {"entries": [1]}, {"entries": [[{}]]},
                                  {"entries": [[{"event": "Stop", "hook": {"command": 1}}]]}, {"blocks": "x"}])
def test_a_record_of_another_form_stops_no_adopt(tmp_path, left):
    home, v1 = make_home(tmp_path), make_source(tmp_path / "v1", tag="1")
    st.edit_state(st.layout(home), lambda s: s.update(left=left))
    assert run_adopt(home=home, source=v1).status == "applied" and _held(home) == [] and _healthy(home)


def test_a_link_to_another_drive_is_a_full_one(tmp_path, monkeypatch):
    def relpath(*_):
        raise ValueError("path is on another drive")
    (tmp_path / "b").mkdir()
    monkeypatch.setattr(os.path, "relpath", relpath)
    link_placer(tmp_path / "a" / "link", tmp_path / "b")
    assert os.readlink(tmp_path / "a" / "link") == str(tmp_path / "b")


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
    assert _healthy(home) and (skills / "extra").is_symlink()  # the version before ships it
    mark_verified(st.layout(home), 1)
    run_update(home=home, source=v2, yes=True)
    assert not (skills / "extra").is_symlink() and (skills / "mine").is_symlink() and _healthy(home)
    assert [r["item"] for r in st.read_ledger(st.layout(home)) if r["action"] == "no-longer-shipped"] == ["skill:extra"]


@pytest.mark.parametrize("verified", [False, True])
def test_going_back_finds_the_item_a_later_release_dropped(dropped, verified):
    home, v2 = dropped
    extra = home / ".claude/skills/extra/SKILL.md"
    run_update(home=home, source=v2, yes=True)
    if verified:
        mark_verified(st.layout(home), 1)
        run_update(home=home, source=v2, yes=True)
    assert extra.parent.is_symlink() != verified
    assert rollback(home=home).status == "rolled-back" and extra.is_file() and _healthy(home)


def test_going_back_holds_the_release_even_when_a_link_cannot_be_made(dropped, monkeypatch):
    home, v2 = dropped
    run_update(home=home, source=v2, yes=True)
    mark_verified(st.layout(home), 1)
    run_update(home=home, source=v2, yes=True)

    def full(*_, **__):
        raise OSError(28, "No space left on device")
    with monkeypatch.context() as m:
        m.setattr(update_module, "place_links", full)
        assert rollback(home=home).status == "rolled-back"
    assert [h.split(" ")[0] for h in _held(home)] == ["release:1.0.1"]
    assert run_update(home=home, source=v2, yes=True).status == "held"
    assert (home / ".claude/skills/extra/SKILL.md").is_file()


def test_going_back_leaves_what_was_declined_and_what_was_uninstalled(dropped):
    home, v2 = dropped
    run_update(home=home, source=v2, yes=True)
    (home / HOOK).unlink()
    decline("hook:fix_at_source.py", home=home)
    assert rollback(home=home).status == "rolled-back" and not (home / HOOK).is_symlink()
    run_uninstall(home=home)
    shutil.move(str(home / SKILL), str(home / "moved"))
    assert rollback(home=home).status == "error" and not (home / SKILL).exists()


def test_links_of_the_person_s_own_into_the_data_folder_stay(dropped):
    home, v2 = dropped
    lay = st.layout(home)
    skills, hooks = home / ".claude/skills", home / ".claude/hooks"
    (skills / "pinned").symlink_to(lay.generation(0) / "skills/gone")
    (skills / "own").symlink_to(lay.data_dir / "mine/own")
    (skills / "alias").symlink_to(os.path.relpath(lay.current / "skills/extra", skills))
    (hooks / "live.py").symlink_to(lay.current / "hooks/fix_at_source.py")
    (hooks / "old.py").symlink_to(os.path.relpath(lay.current / "hooks/old.py", hooks))
    for _ in range(2):
        run_update(home=home, source=v2, yes=True)
        mark_verified(lay, 1)
    assert all((skills / n).is_symlink() for n in ("pinned", "own", "alias")) and (hooks / "live.py").is_symlink()
    assert not (skills / "extra").is_symlink() and not (hooks / "old.py").is_symlink()


def test_an_adopt_leaves_no_such_link_either(dropped):
    home, v2 = dropped
    run_uninstall(home=home)
    lay, live = st.layout(home), home / ".claude/skills/extra"
    shutil.move(str(live), str(home / "moved"))
    live.symlink_to(os.path.relpath(lay.current / "skills/extra", live.parent))
    run_adopt(home=home, source=v2)
    assert not live.is_symlink() and _healthy(home)


def test_uninstall_leaves_no_such_link_either(dropped):
    home, v2 = dropped
    run_update(home=home, source=v2, yes=True)
    assert (home / ".claude/skills/extra").is_symlink()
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


def _interrupt(monkeypatch, home, source, at="_finish"):
    def stop(*_, **__):
        raise KeyboardInterrupt
    with monkeypatch.context() as m, pytest.raises(KeyboardInterrupt):
        m.setattr(f"equerry.kit.adopt.{at}", stop)
        run_adopt(home=home, source=source)


def test_an_edit_through_the_link_of_an_interrupted_adopt_is_held(tmp_path, monkeypatch):
    home = make_home(tmp_path)
    _interrupt(monkeypatch, home, make_source(tmp_path / "v1", tag="1"))
    assert (home / HOOK).is_symlink()
    (home / HOOK).write_text("import sys\nsys.exit(0)  # mine\n")
    run_adopt(home=home, source=make_source(tmp_path / "v2", tag="2", version="1.0.1"))
    assert _held(home) == ["hook:fix_at_source.py"] and "# mine" in (home / HOOK).read_text()
    assert "Body 2" in (home / SKILL / "SKILL.md").read_text() and _healthy(home)


def test_a_link_to_nothing_in_an_edited_skill_stops_no_adopt(tmp_path, monkeypatch):
    home = make_home(tmp_path)
    _interrupt(monkeypatch, home, make_source(tmp_path / "v1", tag="1"))
    (home / SKILL / "SKILL.md").write_text("---\nname: fix-at-source\ndescription: mine\n---\nMine.\n")
    (home / SKILL / ".#SKILL.md").symlink_to("someone@somewhere.123")
    v2 = make_source(tmp_path / "v2", tag="2", version="1.0.1")
    assert run_adopt(home=home, source=v2).status == "applied" and _held(home) == ["skill:fix-at-source"]
    assert "Mine." in (home / SKILL / "SKILL.md").read_text()
    assert run_uninstall(home=home).status == "applied"


def test_a_link_to_nothing_in_a_skill_stops_no_staging(tmp_path, monkeypatch):
    home, v1 = make_home(tmp_path), make_source(tmp_path / "v1", tag="1")
    _interrupt(monkeypatch, home, v1)
    live = home / SKILL
    (live / ".#SKILL.md").symlink_to("someone@somewhere.123")
    live.unlink()
    live.mkdir()
    (live / "SKILL.md").write_text("---\nname: fix-at-source\ndescription: mine\n---\nMine.\n")
    assert run_adopt(home=home, source=v1).status == "applied" and _held(home) == ["skill:fix-at-source"]


def test_a_link_to_nothing_in_a_copied_skill_stops_no_adopt(tmp_path):
    home, v1 = make_home(tmp_path), make_source(tmp_path / "v1", tag="1")
    copy_install(home, v1)
    (home / SKILL / ".#SKILL.md").symlink_to("someone@somewhere.123")
    assert run_adopt(home=home, source=v1).status == "applied"
    assert "Body 1" in (home / SKILL / "SKILL.md").read_text()


@pytest.mark.parametrize("state", ["", "{", "[]", '{"declined": null}'])
def test_going_back_waits_for_a_whole_state(tmp_path, state):
    home, lay = make_home(tmp_path), st.layout(tmp_path / "home")
    run_adopt(home=home, source=make_source(tmp_path / "v1", tag="1"))
    run_update(home=home, source=make_source(tmp_path / "v2", tag="2", version="1.0.1"), yes=True)
    lay.state_file.write_text(state)
    with pytest.raises(st.DamagedState):  # it could not be written down that this release is held
        rollback(home=home)
    assert st.link_generation(lay.current) == 1


def test_an_edit_in_a_generation_whose_manifest_is_damaged_is_held(tmp_path, monkeypatch):
    home = make_home(tmp_path)
    _interrupt(monkeypatch, home, make_source(tmp_path / "v1", tag="1"))
    (home / HOOK).write_text("import sys\nsys.exit(0)  # mine\n")
    (st.layout(home).generation(0) / "release.json").write_text("{")
    run_adopt(home=home, source=make_source(tmp_path / "v2", tag="2", version="1.0.1"))
    assert "hook:fix_at_source.py" in _held(home) and "# mine" in (home / HOOK).read_text()


@pytest.mark.parametrize("entries", [None, [], "x", {"settings:hooks": "x"}, {"settings:hooks": [1]}])
def test_entries_of_another_form_are_a_damaged_state(tmp_path, entries):
    home, v1 = make_home(tmp_path), make_source(tmp_path / "v1", tag="1")
    run_adopt(home=home, source=v1)
    run_uninstall(home=home)
    path = st.layout(home).state_file
    path.write_text(json.dumps({**json.loads(path.read_text()), "entries": entries}))
    with pytest.raises(st.DamagedState, match="`entries`"):  # a damaged state is named, not guessed at
        run_adopt(home=home, source=v1)


@pytest.mark.parametrize("finished", [False, True])
def test_an_uninstall_without_its_live_generation_says_what_to_do(tmp_path, monkeypatch, finished):
    home, v1 = make_home(tmp_path), make_source(tmp_path / "v1", tag="1")
    _interrupt(monkeypatch, home, v1)
    if finished:
        run_adopt(home=home, source=v1)
    lay = st.layout(home)
    lay.generation(0).rename(tmp_path / "away")
    said = run_uninstall(home=home)
    assert said.status == "error" and ("put it back" if finished else "run `adopt` first") in said.message
    (tmp_path / "away").rename(lay.generation(0))
    assert run_uninstall(home=home).status == "applied"


def test_an_adopt_interrupted_twice_still_knows_the_first_version(tmp_path, monkeypatch):
    home = make_home(tmp_path)
    run_adopt(home=home, source=make_source(tmp_path / "v1", tag="1"))
    run_uninstall(home=home)
    for n in ("2", "3"):
        _interrupt(monkeypatch, home, make_source(tmp_path / f"v{n}", tag=n, version=f"1.0.{n}"), at="place_release")
    run_adopt(home=home, source=make_source(tmp_path / "v4", tag="4", version="1.0.4"))
    assert _held(home) == [] and _healthy(home)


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
