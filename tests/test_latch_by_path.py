"""A folder made again at a desk's path takes over its latch (#75); one file still resets it."""

import json
import os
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
    assert note.read_text().split("\n")[:2] == [gate_latch_path(root).name, str(root) + "\0"]  # written fresh: marked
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


# Latch notes (#99): upgraded installs, concurrent take-overs, '..' spellings, pruning.


def test_an_older_note_holds_once_more_after_a_reset_then_is_rewritten(tmp_path):
    from equerry.consent import _path_notes

    linked, real = _two_spellings(tmp_path)
    _desk(real, "off")
    desk_gate(linked)
    desk_gate(real)
    link_note = _path_notes(linked, gate_latch_path(linked))[0]
    link_note.write_text(gate_latch_path(real).name + "\n")  # as an earlier equerry wrote it: no spelling
    real.rename(tmp_path / "aside")
    _desk(real)  # looser: no layer
    with pytest.raises(GateError, match="looser"):
        desk_gate(real)  # takes over through the real spelling; the older note is left alone
    gate_latch_path(real).unlink()
    with pytest.raises(GateError, match="looser"):
        desk_gate(linked)  # the extra hold: fails closed, once
    assert link_note.read_text().split("\n")[:2] == [gate_latch_path(real).name, str(linked)]  # now says its spelling
    gate_latch_path(real).unlink()
    assert desk_gate(linked) is not None and desk_gate(real) is not None


@pytest.mark.skipif(os.name == "nt", reason="probes the lock with flock")
def test_a_take_over_reads_and_replaces_the_notes_under_one_lock(tmp_path, monkeypatch):
    import fcntl

    from equerry import consent

    linked, real = _held_then_recreated(tmp_path)
    sidecar = gate_latch_path(real).parent / "notes.lock"
    seen = []
    original = consent._note_spelling

    def probing_read(note, lines):  # between a note's read and its replace: can another process get in?
        with open(sidecar, "a") as other:
            try:
                fcntl.flock(other.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                seen.append("free")
                fcntl.flock(other.fileno(), fcntl.LOCK_UN)
            except BlockingIOError:
                seen.append("held")
        return original(note, lines)

    monkeypatch.setattr(consent, "_note_spelling", probing_read)
    real.rename(tmp_path / "aside2")
    _desk(real)
    with pytest.raises(GateError, match="looser"):
        desk_gate(real)
    assert seen and set(seen) == {"held"}


def test_every_note_is_written_or_pruned_holding_the_notes_lock(tmp_path, monkeypatch):
    from contextlib import contextmanager

    from equerry import consent

    depth, writes, prunes = [0], [], []
    real_lock, real_replace, real_inert = consent._notes_lock, consent._replace, consent._inert

    @contextmanager
    def counted(gates):
        with real_lock(gates):
            depth[0] += 1
            try:
                yield
            finally:
                depth[0] -= 1

    def replace(path, text):
        if path.name.startswith("path-"):
            writes.append(depth[0])
        real_replace(path, text)

    def inert(*args):
        prunes.append(depth[0])
        return real_inert(*args)

    _inert_note_left(tmp_path)
    monkeypatch.setattr(consent, "_notes_lock", counted)
    monkeypatch.setattr(consent, "_replace", replace)
    monkeypatch.setattr(consent, "_inert", inert)
    _held_then_recreated(tmp_path)  # notes written by a first read, then by a take-over and its redirect
    assert len(writes) >= 3 and all(writes) and prunes and all(prunes)


def test_a_note_that_cannot_be_pruned_never_stops_a_take_over(tmp_path, monkeypatch):
    note = _inert_note_left(tmp_path)

    def refuse(self, missing_ok=False):
        if self == note:
            raise PermissionError(self)
        return real_unlink(self, missing_ok=missing_ok)

    real_unlink = type(note).unlink
    monkeypatch.setattr(type(note), "unlink", refuse)
    _a_take_over(tmp_path / "other")  # raises nothing
    assert note.exists()


def test_a_dotdot_spelling_is_its_own_and_never_shares_a_note_with_the_desk_beside_the_link(tmp_path):
    from equerry.consent import _spellings

    (tmp_path / "a").mkdir()
    (tmp_path / "b" / "inner").mkdir(parents=True)
    (tmp_path / "a" / "link").symlink_to(tmp_path / "b" / "inner", target_is_directory=True)
    beside_link = _desk(tmp_path / "a" / "desk", "off")  # lexically, link/../desk
    desk_gate(beside_link)
    reached = _desk(tmp_path / "b" / "desk")  # where link/../desk really is: an unrelated, looser desk
    dotdot = tmp_path / "a" / "link" / ".." / "desk"
    assert _spellings(dotdot) == [str(dotdot), str(reached)]
    assert desk_gate(dotdot) is not None  # its first read: the note at the collapsed key is the desk beside the link's own (#120)
    assert json.loads(gate_latch_path(reached).read_text())["loosest"]["publish"] != "off"
    (reached / GATE_FILE).write_text(json.dumps({"table": "default", "layers": {"host": {"publish": "off"}}}))
    desk_gate(dotdot)
    reached.rename(tmp_path / "aside")
    _desk(reached)  # made again, looser
    with pytest.raises(GateError, match="looser"):
        desk_gate(dotdot)  # still held, through its own spellings
    (beside_link / GATE_FILE).write_text(json.dumps({"table": "default", "layers": {}}))
    with pytest.raises(GateError, match="looser"):
        desk_gate(beside_link)  # and the desk beside the link keeps its own hold


def test_a_dotdot_spelling_stays_held_when_the_desk_is_swapped_for_a_link(tmp_path):
    d = _desk(tmp_path / "desk", "off")
    (d / "sub").mkdir()
    written = tmp_path / "desk" / "sub" / ".."
    desk_gate(written)
    d.rename(tmp_path / "aside")
    fresh = _desk(tmp_path / "fresh")
    (fresh / "sub").mkdir()
    (tmp_path / "desk").symlink_to(fresh, target_is_directory=True)
    with pytest.raises(GateError, match="looser"):
        desk_gate(written)


def test_a_dotdot_spelling_stays_held_when_a_link_in_it_is_retargeted(tmp_path):
    (tmp_path / "x" / "y").mkdir(parents=True)
    (tmp_path / "z" / "y").mkdir(parents=True)
    _desk(tmp_path / "x" / "desk", "off")
    (tmp_path / "hop").symlink_to(tmp_path / "x" / "y", target_is_directory=True)
    written = tmp_path / "hop" / ".." / "desk"
    desk_gate(written)
    _desk(tmp_path / "z" / "desk")  # looser
    (tmp_path / "hop").unlink()
    (tmp_path / "hop").symlink_to(tmp_path / "z" / "y", target_is_directory=True)
    with pytest.raises(GateError, match="looser"):
        desk_gate(written)


def test_a_dotdot_spellings_note_from_an_earlier_version_still_holds_after_a_retarget(tmp_path):
    from equerry.consent import _note_of

    (tmp_path / "x" / "y").mkdir(parents=True)
    (tmp_path / "z" / "y").mkdir(parents=True)
    held = _desk(tmp_path / "x" / "desk", "off")
    (tmp_path / "hop").symlink_to(tmp_path / "x" / "y", target_is_directory=True)
    written = tmp_path / "hop" / ".." / "desk"
    desk_gate(held)
    latch = gate_latch_path(held)
    collapsed = os.path.abspath(written)  # where earlier versions kept the note of this spelling
    _note_of(collapsed, latch).write_text(f"{latch.name}\n{collapsed}\n")
    _desk(tmp_path / "z" / "desk")  # looser
    (tmp_path / "hop").unlink()
    (tmp_path / "hop").symlink_to(tmp_path / "z" / "y", target_is_directory=True)
    with pytest.raises(GateError, match="looser"):
        desk_gate(written)


def test_an_earlier_versions_note_that_looks_like_the_collapsed_folders_own_still_holds(tmp_path):
    from equerry.consent import _note_of

    (tmp_path / "inner").mkdir()
    (tmp_path / "z" / "y").mkdir(parents=True)
    folder = _desk(tmp_path / "desk", "off")
    (tmp_path / "hop").symlink_to(tmp_path / "inner", target_is_directory=True)
    written = tmp_path / "hop" / ".." / "desk"  # reaches tmp/desk, its own collapsed path
    desk_gate(folder)
    latch = gate_latch_path(folder)
    for spelling in (os.path.abspath(written), os.path.realpath(written)):  # what an earlier version left
        _note_of(spelling, latch).write_text(f"{latch.name}\n{spelling}\n")
    _desk(tmp_path / "z" / "desk")  # looser
    (tmp_path / "hop").unlink()
    (tmp_path / "hop").symlink_to(tmp_path / "z" / "y", target_is_directory=True)
    with pytest.raises(GateError, match="looser"):
        desk_gate(written)


def _dotdot_beside(tmp_path):
    """``hop/../desk``, with ``hop`` a link to ``z/y``: it reaches ``z/desk`` (looser), and its
    collapsed path ``desk`` holds another folder, a stricter desk."""
    (tmp_path / "z" / "y").mkdir(parents=True)
    (tmp_path / "hop").symlink_to(tmp_path / "z" / "y", target_is_directory=True)
    return tmp_path / "hop" / ".." / "desk", _desk(tmp_path / "desk", "off"), _desk(tmp_path / "z" / "desk")


def test_a_dotdot_spellings_first_read_never_takes_an_unrelated_desks_latch(tmp_path):
    written, beside, reached = _dotdot_beside(tmp_path)
    desk_gate(beside)  # this version notes it: its note at the collapsed key is marked as its own
    desk_gate(reached)
    before = gate_latch_path(reached).read_text()
    assert desk_gate(written) is not None  # the first read through '..' (#120)
    assert gate_latch_path(reached).read_text() == before  # this desk's latch is unchanged
    assert desk_gate(written) is not None and desk_gate(reached) is not None
    (beside / GATE_FILE).write_text(json.dumps({"table": "default", "layers": {}}))
    with pytest.raises(GateError, match="looser"):
        desk_gate(beside)  # and the stricter desk keeps its own hold


def test_a_note_an_earlier_version_may_have_written_stays_unmarked_when_rewritten(tmp_path):
    from equerry.consent import _note_of

    (tmp_path / "inner").mkdir()
    (tmp_path / "z" / "y").mkdir(parents=True)
    folder = _desk(tmp_path / "desk", "off")
    (tmp_path / "hop").symlink_to(tmp_path / "inner", target_is_directory=True)
    written = tmp_path / "hop" / ".." / "desk"  # reaches tmp/desk, its own collapsed path
    desk_gate(folder)
    latch = gate_latch_path(folder)
    collapsed = os.path.abspath(written)
    note = _note_of(collapsed, latch)
    note.write_text(f"{latch.name}\n")  # an earlier version's note there, maybe written for the '..' spelling
    desk_gate(folder)  # this version rewrites it with its spelling
    assert note.read_text() == f"{latch.name}\n{collapsed}\n"  # and leaves it unmarked
    _desk(tmp_path / "z" / "desk")  # looser
    (tmp_path / "hop").unlink()
    (tmp_path / "hop").symlink_to(tmp_path / "z" / "y", target_is_directory=True)
    with pytest.raises(GateError, match="looser"):
        desk_gate(written)  # so it still holds the '..' spelling


def test_a_redirect_keeps_a_notes_mark_or_its_lack_of_one(tmp_path):
    from equerry.consent import _path_notes

    for marked in (True, False):
        base = tmp_path / str(marked)
        base.mkdir()
        linked, real = _two_spellings(base)
        _desk(real, "off")
        desk_gate(linked)
        link_note = _path_notes(linked, gate_latch_path(linked))[0]
        old = gate_latch_path(real).name
        if not marked:
            link_note.write_text(f"{old}\n{linked}\n")  # as an earlier version left it
        real.rename(base / "aside")
        _desk(real, "off")
        desk_gate(real)  # a take-over: the link's note is redirected
        lines = link_note.read_text().split("\n")
        assert lines[:3] == [gate_latch_path(real).name, str(linked) + ("\0" if marked else ""), old]


def test_a_marked_note_that_names_no_latch_at_the_collapsed_key_is_still_damage(tmp_path):
    from equerry.consent import _note_of

    written, beside, _ = _dotdot_beside(tmp_path)
    desk_gate(beside)
    collapsed = os.path.abspath(written)
    _note_of(collapsed, gate_latch_path(beside)).write_text(f"garbage\n{collapsed}\0\n")
    with pytest.raises(GateError):
        desk_gate(written)


def test_a_mark_whose_spelling_does_not_match_the_key_is_no_mark(tmp_path):
    from equerry.consent import _note_of

    written, beside, _ = _dotdot_beside(tmp_path)
    desk_gate(beside)
    latch = gate_latch_path(beside)
    _note_of(os.path.abspath(written), latch).write_text(f"{latch.name}\n{tmp_path / 'elsewhere'}\0\n")
    with pytest.raises(GateError, match="looser"):
        desk_gate(written)  # read as an older note: it holds


def test_a_folder_replaced_at_the_collapsed_path_keeps_its_notes_mark(tmp_path):
    from equerry.consent import _note_of

    written, beside, _ = _dotdot_beside(tmp_path)
    desk_gate(beside)
    for reset in (False, True):  # a take-over redirects the note; after a reset, the read rewrites it
        if reset:
            gate_latch_path(beside).unlink()
        beside.rename(tmp_path / f"aside-{reset}")
        _desk(beside, "off")
        desk_gate(beside)
    note = _note_of(os.path.abspath(written), gate_latch_path(beside))
    assert note.read_text().split("\n")[:2] == [gate_latch_path(beside).name, os.path.abspath(written) + "\0"]
    assert desk_gate(written) is not None  # still skipped on the '..' spelling's first read


def test_once_a_dotdot_spelling_has_its_own_note_the_collapsed_key_is_not_read(tmp_path):
    from equerry.consent import _note_of

    written, beside, _ = _dotdot_beside(tmp_path)
    assert desk_gate(written) is not None  # its own note now
    desk_gate(beside)
    latch = gate_latch_path(beside)
    collapsed = os.path.abspath(written)
    _note_of(collapsed, latch).write_text(f"{latch.name}\n{collapsed}\n")  # unmarked, as an earlier version wrote it
    assert desk_gate(written) is not None


def test_a_dangling_link_as_a_note_is_damage(tmp_path):
    root = _desk(tmp_path / "desk", "off")
    desk_gate(root)
    note = _note_of(root)
    note.unlink()
    note.symlink_to(tmp_path / "nowhere")
    _recreate(tmp_path, root)
    with pytest.raises(GateError):
        desk_gate(root)


def test_an_absolute_desk_path_needs_no_working_folder(tmp_path, monkeypatch):
    root = _desk(tmp_path / "desk", "off")
    gone = tmp_path / "cwd-gone"
    gone.mkdir()
    monkeypatch.chdir(gone)
    gone.rmdir()
    (root / "sub").mkdir()
    assert desk_gate(root) is not None
    assert desk_gate(root / "sub" / "..") is not None


def _inert_note_left(tmp_path):
    """A desk read, then reset and removed: its note names a latch that is gone, at an empty path."""
    gone = _desk(tmp_path / "gone", "off")
    desk_gate(gone)
    note = _note_of(gone)
    gate_latch_path(gone).unlink()
    gone.rename(tmp_path / "gone-aside")  # nothing at its path; its inode stays taken, so no new folder reuses the latch name
    return note


def _a_take_over(base):
    """Some desk under ``base`` made again at its path, which runs a take-over."""
    base.mkdir(exist_ok=True)
    root = _desk(base / "desk", "off")
    desk_gate(root)
    root.rename(base / "aside")
    _desk(root, "off")
    desk_gate(root)


def test_a_take_over_prunes_notes_that_can_hold_nothing(tmp_path):
    note = _inert_note_left(tmp_path)
    assert note.exists()
    _a_take_over(tmp_path / "other")
    assert not note.exists()


def test_pruning_keeps_every_note_that_can_still_hold(tmp_path):
    from equerry.consent import _note_of as note_of

    gone_at_empty_path = _inert_note_left(tmp_path)
    in_use = _desk(tmp_path / "in-use", "off")
    desk_gate(in_use)
    latch_kept = _note_of(in_use)  # its latch is there
    reset_only = _desk(tmp_path / "reset", "off")
    desk_gate(reset_only)
    path_kept = _note_of(reset_only)
    gate_latch_path(reset_only).unlink()  # its folder is still there
    older = gone_at_empty_path.with_name("path-" + "0" * 32 + ".at")
    older.write_text(gate_latch_path(reset_only).name + "\n")  # says no spelling
    damaged = gone_at_empty_path.with_name("path-" + "1" * 32 + ".at")
    damaged.write_text("not a latch\n")
    spelling = str(tmp_path / "nowhere")
    before_kept = note_of(spelling, gate_latch_path(in_use))  # redirected; the latch it held before is there
    before_kept.write_text(f"0-0.json\n{spelling}\n{gate_latch_path(in_use).name}\n")
    _a_take_over(tmp_path / "other")
    assert not gone_at_empty_path.exists()
    assert all(n.exists() for n in (latch_kept, path_kept, older, damaged, before_kept))


def test_a_dotdot_spellings_first_read_after_a_link_swap_is_held_by_the_desks_own_note(tmp_path):
    strict = _desk(tmp_path / "f1", "off")
    (strict / "sub").mkdir()
    (tmp_path / "t").mkdir()
    link = tmp_path / "t" / "desk"
    link.symlink_to(strict, target_is_directory=True)
    (tmp_path / "t" / "sub").mkdir()
    desk_gate(link)  # read once: its note is at the key of t/desk, marked
    looser = _desk(tmp_path / "f2")
    link.unlink()
    link.symlink_to(looser, target_is_directory=True)
    with pytest.raises(GateError, match="looser"):
        desk_gate(tmp_path / "t" / "sub" / ".." / "desk")  # the same path, first read through '..' (#133)


def test_when_the_collapsed_path_cannot_be_compared_its_marked_note_holds(tmp_path, monkeypatch):
    from equerry import consent

    def unreadable(*args):
        raise PermissionError("cannot stat")

    monkeypatch.setattr(consent.os.path, "samefile", unreadable)
    assert consent._reaches(str(tmp_path), tmp_path) is True
    assert consent._reaches(str(tmp_path / "gone"), tmp_path) is True  # any error: held


def test_a_passing_error_holds_one_read_and_leaves_no_lasting_latch(tmp_path, monkeypatch):
    import errno

    from equerry import consent

    (tmp_path / "a").mkdir()
    (tmp_path / "b" / "inner").mkdir(parents=True)
    (tmp_path / "a" / "link").symlink_to(tmp_path / "b" / "inner", target_is_directory=True)
    beside_link = _desk(tmp_path / "a" / "desk", "off")  # the stricter desk at the collapsed path, read once
    desk_gate(beside_link)
    beside_link.rename(tmp_path / "moved")
    reached = _desk(tmp_path / "b" / "desk")  # where link/../desk really is: a looser desk of its own
    spelled = tmp_path / "a" / "link" / ".." / "desk"
    real = consent.os.path.samefile

    def loop(*args):
        raise OSError(errno.ELOOP, "a symlink loop")

    monkeypatch.setattr(consent.os.path, "samefile", loop)
    with pytest.raises(GateError, match="looser"):  # cannot tell: this read is held (fail closed)
        desk_gate(spelled)
    monkeypatch.setattr(consent.os.path, "samefile", real)
    assert desk_gate(spelled) is not None  # the error has cleared: nothing of it was kept (#138)
    assert json.loads(gate_latch_path(reached).read_text())["loosest"]["publish"] != "off"


def _link_swapped_desk(tmp_path):
    """#133's case: a desk read through a link, the link then swapped to a looser desk; the same
    path spelled with ``..``, never read that way yet."""
    strict = _desk(tmp_path / "f1", "off")
    (strict / "sub").mkdir()
    (tmp_path / "t").mkdir()
    link = tmp_path / "t" / "desk"
    link.symlink_to(strict, target_is_directory=True)
    (tmp_path / "t" / "sub").mkdir()
    desk_gate(link)
    looser = _desk(tmp_path / "f2")
    link.unlink()
    link.symlink_to(looser, target_is_directory=True)
    return tmp_path / "t" / "sub" / ".." / "desk"


@pytest.mark.parametrize("during", ["read", "latched"])
def test_a_passing_error_never_lets_the_desks_own_note_go_unread(tmp_path, monkeypatch, during):
    import errno

    from equerry import consent

    spelled = _link_swapped_desk(tmp_path)
    real = consent.os.path.samefile

    def loop(*args):
        raise OSError(errno.ELOOP, "a symlink loop")

    monkeypatch.setattr(consent.os.path, "samefile", loop)
    if during == "read":
        with pytest.raises(GateError, match="looser"):
            desk_gate(spelled)
    else:
        assert consent._latched(spelled)
    monkeypatch.setattr(consent.os.path, "samefile", real)
    with pytest.raises(GateError, match="looser"):  # the collapsed path reaches this desk: still held (#133)
        desk_gate(spelled)


def _desk_where_a_moved_desk_was(tmp_path, *, loop_at_collapsed):
    """A strict desk reached through ``a/link/../desk``, whose collapsed path ``a/desk`` held a loose
    desk read once and moved away (its marked note is still there), or now a symlink loop."""
    (tmp_path / "a").mkdir()
    (tmp_path / "b" / "inner").mkdir(parents=True)
    (tmp_path / "a" / "link").symlink_to(tmp_path / "b" / "inner", target_is_directory=True)
    gone = _desk(tmp_path / "a" / "desk")
    desk_gate(gone)
    gone.rename(tmp_path / "moved")
    if loop_at_collapsed:
        (tmp_path / "a" / "desk").symlink_to(tmp_path / "a" / "desk")  # a lasting ELOOP
    strict = _desk(tmp_path / "b" / "desk", "off")
    return tmp_path / "a" / "link" / ".." / "desk", strict


@pytest.mark.parametrize("read_again", ["spelled", "real path"])
def test_a_lasting_loop_still_notes_every_spelling(tmp_path, read_again):
    spelled, strict = _desk_where_a_moved_desk_was(tmp_path, loop_at_collapsed=True)
    assert desk_gate(spelled) is not None  # the strict desk's first read, while a/desk loops
    strict.rename(tmp_path / "b" / "old")
    looser = _desk(tmp_path / "b" / "desk")  # a looser folder made at the same path
    with pytest.raises(GateError, match="looser"):  # held by the notes of its path (#138 review)
        desk_gate(spelled if read_again == "spelled" else looser)


def test_a_desk_replaced_during_a_passing_error_is_still_held(tmp_path, monkeypatch):
    import errno

    from equerry import consent

    spelled, strict = _desk_where_a_moved_desk_was(tmp_path, loop_at_collapsed=False)
    real = consent.os.path.samefile

    def loop(*args):
        raise OSError(errno.ELOOP, "a symlink loop")

    monkeypatch.setattr(consent.os.path, "samefile", loop)
    assert desk_gate(spelled) is not None
    strict.rename(tmp_path / "b" / "old")
    _desk(tmp_path / "b" / "desk")
    monkeypatch.setattr(consent.os.path, "samefile", real)
    with pytest.raises(GateError, match="looser"):
        desk_gate(spelled)


def test_a_marker_that_cannot_be_written_leaves_no_note_without_it(tmp_path, monkeypatch):
    import errno
    from pathlib import Path

    from equerry import consent

    spelled = _link_swapped_desk(tmp_path)
    real_same, real_pending = consent.os.path.samefile, consent._pending_of

    def loop(*args):
        raise OSError(errno.ELOOP, "a symlink loop")

    monkeypatch.setattr(consent.os.path, "samefile", loop)
    monkeypatch.setattr(consent, "_pending_of", lambda note: Path("/nonexistent-dir-eq138/x"))
    with pytest.raises(GateError):  # the marker cannot be made: the read fails, and no note is written
        desk_gate(spelled)
    monkeypatch.setattr(consent, "_pending_of", real_pending)
    monkeypatch.setattr(consent.os.path, "samefile", real_same)
    with pytest.raises(GateError, match="looser"):  # so the collapsed key's note is judged again (#138)
        desk_gate(spelled)


def test_reach_tells_a_missing_path_from_a_missing_desk(tmp_path):
    from equerry import consent

    assert consent._reach(str(tmp_path / "gone"), tmp_path) is False
    assert consent._reach(str(tmp_path), tmp_path / "gone") is None  # the desk itself is gone: not told (#138)
    assert consent._reach(str(tmp_path), tmp_path) is True


def test_a_dotdot_spellings_first_read_is_its_own_when_the_collapsed_desk_has_moved_away(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b" / "inner").mkdir(parents=True)
    (tmp_path / "a" / "link").symlink_to(tmp_path / "b" / "inner", target_is_directory=True)
    beside_link = _desk(tmp_path / "a" / "desk", "off")  # the stricter desk at the collapsed path, read once
    desk_gate(beside_link)
    beside_link.rename(tmp_path / "moved")  # then moved away
    reached = _desk(tmp_path / "b" / "desk")  # where link/../desk really is: an unrelated, looser desk
    assert desk_gate(tmp_path / "a" / "link" / ".." / "desk") is not None  # its own first read (#120)
    assert json.loads(gate_latch_path(reached).read_text())["loosest"]["publish"] != "off"


# --- a path that does not answer (#138) ------------------------------------------------------------

@pytest.fixture
def silent(monkeypatch):
    """``silent(module, name, only)``: the calls of ``module.name`` on a path holding ``only`` never answer
    until the test ends; returns how to make them answer again."""
    import threading

    from equerry import consent

    monkeypatch.setattr(consent, "PATH_ANSWER_S", 0.1)
    over = threading.Event()

    def hang(module, name, only=""):
        real, on = getattr(module, name), [True]

        def call(*args, **kw):
            if on[0] and only in str(args[0]):
                over.wait(8)
            return real(*args, **kw)
        monkeypatch.setattr(module, name, call)
        return lambda: on.__setitem__(0, False)
    yield hang
    over.set()


def _within(seconds, call):
    import time

    start = time.monotonic()
    try:
        return call()
    finally:
        assert time.monotonic() - start < seconds


def test_a_comparison_that_never_answers_holds_that_read_only(tmp_path, silent):
    from equerry import consent

    spelled = _link_swapped_desk(tmp_path)
    answer = silent(consent.os.path, "samefile")
    assert _within(5, lambda: consent._reach(str(tmp_path), tmp_path)) is None  # cannot be told

    def read():
        with pytest.raises(GateError, match="looser"):
            desk_gate(spelled)
    _within(5, read)
    answer()
    read()  # #133: the collapsed path is this desk


def test_a_comparison_that_never_answers_leaves_no_lasting_latch(tmp_path, silent):
    from equerry import consent

    spelled, strict = _desk_where_a_moved_desk_was(tmp_path, loop_at_collapsed=False)
    moved = _desk(tmp_path / "a" / "desk", "off")  # what is kept under the collapsed path is stricter now
    desk_gate(moved)
    moved.rename(tmp_path / "moved too")
    _desk(strict)  # and the desk itself is looser: never read yet
    answer = silent(consent.os.path, "samefile")

    def read():
        with pytest.raises(GateError, match="looser"):
            desk_gate(spelled)
    _within(5, read)
    answer()
    assert desk_gate(spelled) is not None  # nothing of the read that could not tell was kept


def test_a_note_whose_path_never_answers_does_not_hold_up_another_desk(tmp_path, silent):
    """Taking over a latch looks at the path of every note here; one on a volume that is gone is left alone."""
    from equerry import consent

    (tmp_path / "away").mkdir()
    away = _desk(tmp_path / "away" / "desk")
    desk_gate(away)
    gate_latch_path(away).unlink()  # its note names a latch that is gone
    again = tmp_path / "again"
    desk_gate(_desk(again, "off"))
    (tmp_path / "away" / "link").symlink_to(again)
    desk_gate(tmp_path / "away" / "link")  # another spelling of it, on the volume that will not answer
    notes = {n: n.read_bytes() for n in gate_latch_path(away).parent.glob("path-*.at")
             if b"away" in n.read_bytes()}
    again.rename(tmp_path / "old")
    _desk(again, "off")  # made again: takes over what the old folder latched
    silent(consent.os.path, "samefile", only="away")
    silent(consent.os.path, "lexists", only="away")
    assert _within(5, lambda: desk_gate(again)) is not None
    assert len(notes) == 2 and all(n.read_bytes() == text for n, text in notes.items())


def test_a_take_over_looks_at_no_path_of_a_desk_that_is_latched(tmp_path, silent, monkeypatch):
    """Only local files say whether a note can still hold something; its path is looked at last."""
    from equerry import consent

    for n in range(3):
        (tmp_path / f"away{n}").mkdir()
        desk_gate(_desk(tmp_path / f"away{n}" / "desk"))  # in use, each held by its own latch
    again = tmp_path / "again"
    desk_gate(_desk(again, "off"))
    again.rename(tmp_path / "old")
    _desk(again, "off")
    looked, real = [], consent._in_time
    monkeypatch.setattr(consent, "_in_time", lambda look, *args: looked.append(str(args[0])) or real(look, *args))
    assert desk_gate(again) is not None
    assert not [p for p in looked if "away" in p]


def test_without_a_thread_to_look_in_it_cannot_be_told(tmp_path, monkeypatch):
    from equerry import consent

    spelled = _link_swapped_desk(tmp_path)

    def refused(self):
        raise RuntimeError("can't start new thread")
    monkeypatch.setattr(consent.threading.Thread, "start", refused)
    assert consent._reach(str(tmp_path), tmp_path) is None
    with pytest.raises(GateError, match="looser"):
        desk_gate(spelled)


def test_a_process_ends_while_a_look_hangs():
    import subprocess
    import sys

    code = ("import time; from equerry import consent; assert consent.PATH_ANSWER_S <= 5; consent.PATH_ANSWER_S = 0.1\n"
            "try: consent._in_time(time.sleep, 60)\nexcept TimeoutError: print('told')")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30)
    assert (done.stdout, done.returncode) == ("told\n", 0), done.stderr


def test_an_answer_or_an_error_in_time_is_passed_on(tmp_path):
    from equerry.consent import _in_time

    assert _in_time(os.path.basename, "/a/b") == "b"
    with pytest.raises(FileNotFoundError):
        _in_time(os.stat, tmp_path / "gone")
