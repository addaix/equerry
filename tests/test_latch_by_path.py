"""A folder made again at a desk's path takes over its latch (#75); one file still resets it."""

import json
import shutil

import pytest

from equerry.consent import GATE_FILE, GateError, desk_gate, gate_latch_path


@pytest.fixture(autouse=True)
def _state(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))


def _desk(root, setting=None):
    root.mkdir(exist_ok=True)
    layers = {"host": {"publish": setting}} if setting else {}
    (root / GATE_FILE).write_text(json.dumps({"table": "default", "layers": layers}))
    return root


def _recreate(tmp_path, root):
    root.rename(tmp_path / "aside")  # kept, so the new folder cannot reuse its inode
    return _desk(root)


def test_a_folder_made_again_at_the_same_path_is_still_held(tmp_path):
    root = _desk(tmp_path / "desk", "off")
    desk_gate(root)
    _recreate(tmp_path, root)
    with pytest.raises(GateError, match="looser"):
        desk_gate(root)
    with pytest.raises(GateError, match="looser"):  # and stays held
        desk_gate(root)


def test_removing_the_named_file_resets_even_before_any_accepted_read(tmp_path):
    root = _desk(tmp_path / "desk", "off")
    desk_gate(root)
    _recreate(tmp_path, root)
    with pytest.raises(GateError):
        desk_gate(root)
    gate_latch_path(root).unlink()
    assert desk_gate(root) is not None


def test_a_missing_gate_in_a_recreated_folder_is_an_error_and_can_be_reset(tmp_path):
    root = _desk(tmp_path / "desk", "off")
    desk_gate(root)
    root.rename(tmp_path / "aside")
    root.mkdir()
    with pytest.raises(GateError, match="missing"):
        desk_gate(root)
    gate_latch_path(root).unlink()
    assert desk_gate(root) is None


def test_a_link_to_a_fresh_folder_in_the_desks_place_is_still_held(tmp_path):
    root = _desk(tmp_path / "desk", "off")
    desk_gate(root)
    root.rename(tmp_path / "aside")
    root.symlink_to(_desk(tmp_path / "fresh"), target_is_directory=True)
    with pytest.raises(GateError, match="looser"):
        desk_gate(root)


def test_a_moved_folder_keeps_its_latch_under_the_same_name(tmp_path):
    root = _desk(tmp_path / "desk", "off")
    desk_gate(root)
    name = gate_latch_path(root)
    root.rename(tmp_path / "moved")
    moved = _desk(tmp_path / "moved")
    assert gate_latch_path(moved) == name  # older versions read the same file
    with pytest.raises(GateError, match="looser"):
        desk_gate(moved)


def test_a_damaged_latch_of_the_earlier_folder_never_fails_open(tmp_path):
    root = _desk(tmp_path / "desk", "off")
    desk_gate(root)
    old = gate_latch_path(root)
    _recreate(tmp_path, root)
    old.write_text("{")
    with pytest.raises(GateError, match="unreadable"):
        desk_gate(root)
    shutil.rmtree(tmp_path / "aside")


def test_a_state_folder_that_cannot_be_written_still_holds_the_desk(tmp_path, monkeypatch):
    from equerry import consent

    root = _desk(tmp_path / "desk", "off")
    desk_gate(root)
    (root / GATE_FILE).unlink()
    (root / "gate.required").unlink()

    def refuse(*args, **kwargs):
        raise PermissionError("read-only")

    monkeypatch.setattr(consent, "file_lock", refuse)
    with pytest.raises(GateError, match="missing"):
        desk_gate(root)


def _note_of(root):
    from equerry.consent import _path_notes

    return _path_notes(root, gate_latch_path(root))[0]


def test_an_unreadable_path_note_never_fails_open(tmp_path):
    root = _desk(tmp_path / "desk", "off")
    desk_gate(root)
    note = _note_of(root)
    note.unlink()
    note.mkdir()  # a note that cannot be read as text
    (root / GATE_FILE).unlink()
    (root / "gate.required").unlink()
    with pytest.raises(GateError):
        desk_gate(root)
    note.rmdir()


def test_a_damaged_earlier_latch_names_the_file_to_remove(tmp_path):
    root = _desk(tmp_path / "desk", "off")
    desk_gate(root)
    old = gate_latch_path(root)
    _recreate(tmp_path, root)
    old.write_text("{")
    with pytest.raises(GateError) as caught:
        desk_gate(root)
    assert str(old) in str(caught.value)
    old.unlink()  # the recovery the message gives
    desk_gate(root)
    shutil.rmtree(tmp_path / "aside")


# A reset sticks through every spelling of the path (#88), and only at that path.


def _two_spellings(tmp_path):
    """A desk under a linked parent: read through the link and through the real path."""
    (tmp_path / "real").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "real", target_is_directory=True)
    return tmp_path / "link" / "desk", tmp_path / "real" / "desk"


def _held_then_recreated(tmp_path):
    linked, real = _two_spellings(tmp_path)
    _desk(real, "off")
    desk_gate(linked)  # notes under both spellings
    desk_gate(real)
    real.rename(tmp_path / "aside")
    _desk(real)  # looser: no layer
    with pytest.raises(GateError, match="looser"):
        desk_gate(real)  # takes over through the real spelling only
    return linked, real


def test_a_reset_sticks_through_every_spelling_of_the_path(tmp_path):
    linked, real = _held_then_recreated(tmp_path)
    gate_latch_path(real).unlink()  # the reset, once
    assert desk_gate(linked) is not None  # the other spelling's note no longer brings the earlier latch back
    assert desk_gate(real) is not None


def test_before_a_reset_every_spelling_is_still_held(tmp_path):
    linked, real = _held_then_recreated(tmp_path)
    with pytest.raises(GateError, match="looser"):
        desk_gate(linked)
    with pytest.raises(GateError, match="looser"):
        desk_gate(real)


def test_a_reset_sticks_after_several_recreations(tmp_path):
    linked, real = _two_spellings(tmp_path)
    _desk(real, "off")
    desk_gate(linked)
    for n in range(2):
        real.rename(tmp_path / f"aside{n}")
        _desk(real)
        with pytest.raises(GateError):
            desk_gate(real)
    gate_latch_path(real).unlink()
    assert desk_gate(linked) is not None and desk_gate(real) is not None


def test_a_moved_folder_in_use_keeps_its_own_latch(tmp_path):
    linked, real = _held_then_recreated(tmp_path)
    aside = tmp_path / "aside"
    desk_gate(aside)
    desk_gate(aside)  # the moved folder stays in use, with notes of its own
    gate_latch_path(real).unlink()
    assert desk_gate(linked) is not None and desk_gate(real) is not None
    (aside / GATE_FILE).write_text(json.dumps({"table": "default", "layers": {}}))
    with pytest.raises(GateError, match="looser"):
        desk_gate(aside)


def _strict_desk_moved_aside(tmp_path):
    """A strict desk moved to ``aside`` and read there; a fresh folder at its old path takes its latch over."""
    p = _desk(tmp_path / "desk", "off")
    desk_gate(p)
    aside = tmp_path / "aside"
    p.rename(aside)
    desk_gate(aside)
    _desk(p)
    with pytest.raises(GateError, match="looser"):
        desk_gate(p)
    return p, aside


def test_resetting_one_desk_does_not_release_a_moved_one(tmp_path):
    p, aside = _strict_desk_moved_aside(tmp_path)
    gate_latch_path(p).unlink()  # a reset of the desk at p only
    assert desk_gate(p) is not None
    aside.rename(tmp_path / "aside-old")  # the moved folder replaced at its new path
    _desk(aside)
    with pytest.raises(GateError, match="looser"):
        desk_gate(aside)


def test_resetting_one_desk_leaves_a_moved_ones_replacement_gated(tmp_path):
    p, aside = _strict_desk_moved_aside(tmp_path)
    gate_latch_path(p).unlink()
    aside.rename(tmp_path / "aside-old")
    aside.mkdir()  # replaced before its gate.json synced
    with pytest.raises(GateError, match="missing"):
        desk_gate(aside)


def test_a_moved_folders_tightening_outlives_its_replacement(tmp_path):
    p = _desk(tmp_path / "desk")
    desk_gate(p)
    aside = tmp_path / "aside"
    p.rename(aside)
    desk_gate(aside)
    _desk(p)
    desk_gate(p)  # takes over the moved folder's latch
    _desk(aside, "off")
    desk_gate(aside)  # tightened at its new path
    aside.rename(tmp_path / "aside-old")
    _desk(aside)
    with pytest.raises(GateError, match="looser"):
        desk_gate(aside)


def test_a_moved_folder_in_use_is_not_tightened_by_its_old_path(tmp_path):
    p = _desk(tmp_path / "desk")
    desk_gate(p)
    aside = tmp_path / "aside"
    p.rename(aside)
    _desk(p)
    desk_gate(p)
    desk_gate(aside)
    desk_gate(aside)
    _desk(p, "off")
    desk_gate(p)  # tighten the desk at the old path only
    (aside / GATE_FILE).write_text(json.dumps({"table": "default", "layers": {}}))
    assert desk_gate(aside) is not None


def test_two_desks_that_swap_paths_stay_held(tmp_path):
    p, q = _desk(tmp_path / "p", "off"), _desk(tmp_path / "q")
    desk_gate(p), desk_gate(q)
    p.rename(tmp_path / "tmp")
    q.rename(p)
    (tmp_path / "tmp").rename(q)
    with pytest.raises(GateError):
        desk_gate(p)  # the loose desk, now at p, takes over the strict one's latch
    _desk(q, "off")
    desk_gate(q)
    _desk(p, "off")
    desk_gate(p)
    q.rename(tmp_path / "q-old")
    _desk(q)
    with pytest.raises(GateError, match="looser"):
        desk_gate(q)


def test_a_note_says_its_spelling_and_an_older_note_still_holds(tmp_path):
    root = _desk(tmp_path / "desk", "off")
    desk_gate(root)
    note = _note_of(root)
    assert note.read_text().split("\n")[:2] == [gate_latch_path(root).name, str(root)]
    note.write_text(gate_latch_path(root).name + "\n")  # as older versions wrote it
    _recreate(tmp_path, root)
    with pytest.raises(GateError, match="looser"):
        desk_gate(root)


def _link_retargeted(tmp_path, *, gate=True):
    """After a take-over at the real path, the link is pointed at another folder, and only the real path is reset."""
    linked, real = _held_then_recreated(tmp_path)
    (tmp_path / "other").mkdir()
    (tmp_path / "link").unlink()
    (tmp_path / "link").symlink_to(tmp_path / "other", target_is_directory=True)
    _desk(tmp_path / "other" / "desk") if gate else (tmp_path / "other" / "desk").mkdir()
    gate_latch_path(real).unlink()
    return linked


def test_a_reset_at_the_real_path_never_releases_what_a_retargeted_link_now_holds(tmp_path):
    with pytest.raises(GateError, match="looser"):
        desk_gate(_link_retargeted(tmp_path))


def test_a_retargeted_links_new_folder_without_its_gate_is_still_an_error(tmp_path):
    with pytest.raises(GateError, match="missing"):
        desk_gate(_link_retargeted(tmp_path, gate=False))


def test_a_link_replaced_by_a_real_folder_is_still_held(tmp_path):
    linked, real = _held_then_recreated(tmp_path)
    (tmp_path / "link").unlink()
    (tmp_path / "link").mkdir()
    _desk(linked)
    gate_latch_path(real).unlink()
    with pytest.raises(GateError, match="looser"):
        desk_gate(linked)
