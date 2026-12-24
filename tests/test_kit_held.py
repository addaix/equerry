"""A held item after an update: what waits for the person's yes is what the live release ships."""

import pytest

from equerry.kit import state as st, update as up
from equerry.kit.adopt import run_adopt, run_uninstall
from equerry.kit.data import bootstrap
from equerry.kit.update import accept, rollback, run_update
from kit_support import block_text, copy_install, make_home, make_source

MINE = "---\nname: fix-at-source\ndescription: mine\n---\nMine.\n"
MY_HOOK = "import sys\nsys.exit(0)  # mine\n"


def _paths(home):
    claude = home / ".claude"
    return {"skill:fix-at-source": claude / "skills/fix-at-source/SKILL.md",
            "hook:fix_at_source.py": claude / "hooks/fix_at_source.py",
            "instruction:fix-at-source": claude / "CLAUDE.md"}


@pytest.fixture
def edited(tmp_path):
    """A home that edited its skill, its hook and its block before adopt, then took an update."""
    v1 = make_source(tmp_path / "v1", tag="1")
    home = make_home(tmp_path)
    copy_install(home, v1, block=block_text("1").replace("The rule", "My own rule"))
    _paths(home)["skill:fix-at-source"].write_text(MINE)
    _paths(home)["hook:fix_at_source.py"].write_text(MY_HOOK)
    run_adopt(home=home, source=v1)
    assert set(_held(home)) == set(_paths(home))
    before = {i: p.read_text() for i, p in _paths(home).items()}
    assert _update(home, tmp_path, 2).status == "applied"
    return home, tmp_path, before


def _update(home, tmp, n):
    return run_update(home=home, source=make_source(tmp / f"v{n}", tag=str(n), version=f"1.0.{n}"), yes=True)


def _held(home):
    return {h["item"]: h for h in st.load_state(st.layout(home))["held"]}


def _current(home):
    return st.link_generation(st.layout(home).current)


def test_an_update_stages_the_held_items_again_and_touches_nothing_the_person_wrote(edited):
    home, _, before = edited
    assert {i: p.read_text() for i, p in _paths(home).items()} == before
    assert not any(p.is_symlink() for p in _paths(home).values())
    held = _held(home)
    assert set(held) == set(before) and {h["generation"] for h in held.values()} == {1}
    skill = home / held["skill:fix-at-source"]["pending"] / "SKILL.md"
    assert "The rule, 2." in skill.read_text()  # what status names is what accept would install


@pytest.mark.parametrize("item, new", [("skill:fix-at-source", "The rule, 2."), ("hook:fix_at_source.py", "# 2"),
                                       ("instruction:fix-at-source", "@~/.local/share/equerry-kit")])
def test_accept_after_an_update_installs_the_live_release_and_keeps_theirs_in_the_trash(edited, item, new):
    home, _, before = edited
    outcome = accept(item, home=home)
    assert outcome.status == "applied", outcome
    after = {i: p.read_text() for i, p in _paths(home).items()}
    assert new in after.pop(item) and after == {i: t for i, t in before.items() if i != item}
    assert item not in _held(home)
    trash = [p.read_text() for p in st.layout(home).trash_dir.rglob("*") if p.is_file()]
    kept = "My own rule" if item.startswith("instruction") else before[item]
    assert any(kept in text for text in trash)
    generation = st.layout(home).generation(1)
    assert not (generation / "skills/fix-at-source/fix-at-source").exists()  # put in place, not inside itself


@pytest.mark.parametrize("back", ["rollback", "bootstrap", "uninstall"])
def test_what_was_accepted_after_an_update_is_there_in_the_generation_before(edited, back):
    home, _, _ = edited
    for item in ("skill:fix-at-source", "hook:fix_at_source.py"):
        assert accept(item, home=home).status == "applied"
    if back == "rollback":
        rollback(home=home)
    elif back == "bootstrap":
        assert bootstrap.roll_back(home, why="its first run failed")
    if back == "uninstall":
        run_uninstall(home=home)
        assert not any(p.is_symlink() for p in _paths(home).values())
    else:
        assert _current(home) == 0 and "The rule, 1." in _paths(home)["skill:fix-at-source"].read_text()
    assert all(p.is_file() for p in _paths(home).values())


def test_accept_after_a_rollback_installs_what_is_live(edited):
    home, _, _ = edited
    rollback(home=home)
    outcome = accept("skill:fix-at-source", home=home)
    assert outcome.status == "applied", outcome
    assert "The rule, 1." in _paths(home)["skill:fix-at-source"].read_text()


def test_nothing_is_accepted_into_an_uninstalled_home(edited):
    home, _, before = edited
    run_uninstall(home=home)
    outcome = accept("skill:fix-at-source", home=home)
    assert outcome.status == "error" and "adopt" in outcome.message
    assert _paths(home)["skill:fix-at-source"].read_text() == before["skill:fix-at-source"]


def test_a_decline_made_while_items_are_staged_again_stands(edited, monkeypatch):
    home, tmp, _ = edited
    real = up.copy_pending

    def meanwhile(lay, comp, number):
        if comp["id"] == "skill:fix-at-source" and "skill:fix-at-source" in _held(home):
            up.decline("skill:fix-at-source", home=home)
        return real(lay, comp, number)
    monkeypatch.setattr(up, "copy_pending", meanwhile)
    assert _update(home, tmp, 3).status == "applied"
    assert "skill:fix-at-source" not in _held(home)
    assert _held(home)["hook:fix_at_source.py"]["generation"] == 2


def test_an_accept_after_many_updates_still_works(edited):
    """The generation the item was first held at is long in the trash."""
    home, tmp, _ = edited
    for n in range(3, 7):
        assert _update(home, tmp, n).status == "applied"
    assert accept("skill:fix-at-source", home=home).status == "applied"
    assert "The rule, 6." in _paths(home)["skill:fix-at-source"].read_text()


def test_an_item_held_before_this_version_is_staged_again_by_the_next_run(edited):
    home, tmp, before = edited
    lay = st.layout(home)
    st.edit_state(lay, lambda s: [h.update(generation=0) for h in s["held"]])  # what an update used to leave
    assert _update(home, tmp, 2).status == "up-to-date"
    assert {i: p.read_text() for i, p in _paths(home).items()} == before
    assert accept("skill:fix-at-source", home=home).status == "applied"


def test_after_a_rollback_the_next_run_stages_what_is_live(edited):
    home, tmp, _ = edited
    rollback(home=home)
    assert _current(home) == 0
    assert _update(home, tmp, 2).status == "held"
    assert {h["generation"] for i, h in _held(home).items() if not i.startswith("release:")} == {0}
    assert accept("skill:fix-at-source", home=home).status == "applied"
    assert "The rule, 1." in _paths(home)["skill:fix-at-source"].read_text()


def test_a_declined_item_is_not_staged_again(edited):
    from equerry.kit.update import decline
    home, tmp, before = edited
    decline("skill:fix-at-source", home=home)
    assert _update(home, tmp, 3).status == "applied"
    assert "skill:fix-at-source" not in _held(home)
    assert _paths(home)["skill:fix-at-source"].read_text() == before["skill:fix-at-source"]


def test_a_held_item_the_new_release_no_longer_ships_waits_for_nothing(tmp_path, monkeypatch):
    names = ("fix-at-source", "equerry-project", "extra")
    monkeypatch.setattr("equerry.kit.release.SHIPPED_SKILLS", names)
    v1 = make_source(tmp_path / "v1", tag="1", extra_skill="extra")
    home = make_home(tmp_path)
    copy_install(home, v1)
    mine = home / ".claude/skills/extra/SKILL.md"
    mine.parent.mkdir()
    mine.write_text(MINE)
    run_adopt(home=home, source=v1)
    assert set(_held(home)) == {"skill:extra"}
    monkeypatch.setattr("equerry.kit.release.SHIPPED_SKILLS", names[:2])
    assert _update(home, tmp_path, 2).status == "applied"
    assert _held(home) == {} and mine.read_text() == MINE

    # shipped again: held again, whatever theirs looks like, and the release is applied
    mine.write_text("not even frontmatter\n")
    monkeypatch.setattr("equerry.kit.release.SHIPPED_SKILLS", names)
    v3 = make_source(tmp_path / "v3", tag="3", version="1.0.3", extra_skill="extra")
    assert run_update(home=home, source=v3, yes=True).status == "applied"
    assert set(_held(home)) == {"skill:extra"} and mine.read_text() == "not even frontmatter\n"
    assert up.session_health(st.layout(home), health=up.run_checks) == []
