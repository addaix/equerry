"""On macOS one folder has many spellings: another case, or ``é`` as one character or two (#138)."""

import json
import os
import sys
from pathlib import Path

import pytest

from equerry import consent
from equerry.consent import GATE_FILE, GateError, desk_gate, gate_latch_path

ONE, TWO = "caf\u00e9", "cafe\u0301"  # é as one character, and as an e and its accent


@pytest.fixture(autouse=True)
def _state(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))


@pytest.fixture
def names_ignore_case(tmp_path):
    """Skip where the test's volume does not take ``Desk`` and ``desk`` for one folder."""
    (tmp_path / "Case").mkdir()
    if sys.platform != "darwin" or not (tmp_path / "case").exists():
        pytest.skip("the volume tells names apart by case")


def _desk(root, setting=None):
    root.mkdir(exist_ok=True)
    layers = {"host": {"publish": setting}} if setting else {}
    (root / GATE_FILE).write_text(json.dumps({"table": "default", "layers": layers}))
    return root


SPELLINGS = [("Desk", "desk"), ("desk", "DESK"), (ONE, TWO), (TWO, ONE.upper()), ("stra\u00dfe", "STRASSE")]


@pytest.mark.parametrize("read, typed", SPELLINGS)
def test_a_folder_made_again_and_first_read_under_another_spelling_is_held(names_ignore_case, tmp_path, read, typed):
    root = _desk(tmp_path / read, "off")
    desk_gate(root)
    root.rename(tmp_path / "aside")
    _desk(tmp_path / read)
    with pytest.raises(GateError, match="looser"):
        desk_gate(tmp_path / typed)


@pytest.mark.parametrize("through", ["", "sub/../"])
def test_a_link_swapped_and_first_read_under_another_case_is_held(names_ignore_case, tmp_path, through):
    strict, looser = _desk(tmp_path / "f1", "off"), _desk(tmp_path / "f2")
    place = tmp_path / "T"
    (place / "sub").mkdir(parents=True)
    link = place / "desk"
    link.symlink_to(strict, target_is_directory=True)
    desk_gate(link)
    link.unlink()
    link.symlink_to(looser, target_is_directory=True)
    with pytest.raises(GateError, match="looser"):
        desk_gate(f"{tmp_path}/t/{through}DESK")


def test_one_removal_resets_every_spelling(names_ignore_case, tmp_path):
    root = _desk(tmp_path / "Desk", "off")
    desk_gate(root)
    root.rename(tmp_path / "aside")
    _desk(tmp_path / "Desk")
    for typed in ("desk", "DESK", "Desk"):
        with pytest.raises(GateError):
            desk_gate(tmp_path / typed)
    gate_latch_path(tmp_path / "dEsk").unlink()
    for typed in ("Desk", "desk", "DESK", "desK"):
        assert desk_gate(tmp_path / typed) is not None


def test_a_name_is_folded_by_the_rule_of_the_volume_that_holds_it(monkeypatch):
    """``/Volumes/Exact`` tells names apart by case; the disk it is mounted on does not."""
    monkeypatch.setattr(sys, "platform", "darwin")

    def pathconf(path, name):
        if "Gone" in str(path):
            raise FileNotFoundError(path)
        return int(str(path).startswith("/Volumes/Exact"))

    monkeypatch.setattr(consent.os, "pathconf", pathconf)
    assert consent._folded(f"/Users/Me/{TWO.upper()}") == f"/users/me/{ONE}"
    assert consent._folded(f"/Volumes/Exact/Desk/{TWO}") == f"/volumes/exact/Desk/{ONE}"
    assert consent._folded("/Users/Gone/Desk") == "/users/gone/desk"  # unknown: macOS's usual
    assert consent._folded("/Users/Link/../Desk") == "/users/link/../desk"


def test_elsewhere_a_name_is_its_bytes(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "linux")
    path = os.path.realpath(tmp_path / "Desk")
    assert consent._folded(path) == path
    assert consent._keys(Path(path)) == [path]


@pytest.fixture
def plain(names_ignore_case, tmp_path):
    """``tmp_path`` typed as it is folded, so that a folded key can be a spelling typed later."""
    path = Path(consent._folded(str(tmp_path)))
    assert path.samefile(tmp_path)
    return path


def test_a_spelling_noted_only_by_its_fold_still_judges_its_collapsed_path(plain):
    """``A/x/../desk`` notes ``a/x/../desk`` as well, which nobody has read: once ``a`` is swapped,
    its first read must still find the latch of ``a/desk``."""
    (plain / "r1").mkdir()
    _desk(plain / "r1" / "desk", "off")
    (plain / "r3" / "sub").mkdir(parents=True)
    _desk(plain / "r3" / "desk")
    (plain / "r1" / "x").symlink_to(plain / "r3" / "sub", target_is_directory=True)
    (plain / "r2" / "x").mkdir(parents=True)
    _desk(plain / "r2" / "desk")
    link = plain / "a"
    link.symlink_to(plain / "r1", target_is_directory=True)
    desk_gate(f"{plain}/a/desk")
    desk_gate(f"{plain}/A/x/../desk")
    link.unlink()
    link.symlink_to(plain / "r2", target_is_directory=True)
    with pytest.raises(GateError, match="looser"):
        desk_gate(f"{plain}/a/x/../desk")


def test_a_comparison_that_fails_holds_the_folded_spelling_too(plain, monkeypatch):
    _desk(plain / "desk", "off")
    (plain / "q" / "sub").mkdir(parents=True)
    _desk(plain / "q" / "desk")
    (plain / "link").symlink_to(plain / "q" / "sub", target_is_directory=True)
    desk_gate(plain / "desk")

    def refused(a, b):
        raise PermissionError(a)

    monkeypatch.setattr(consent.os.path, "samefile", refused)
    for typed in ("Link", "link", "link"):
        with pytest.raises(GateError, match="looser"):
            desk_gate(f"{plain}/{typed}/../desk")


@pytest.mark.parametrize("first, by_an_earlier_version", [("Desk", False), ("desk", True)])
def test_while_a_comparison_fails_every_read_holds(plain, monkeypatch, first, by_an_earlier_version):
    """The first read notes ``link/../desk`` under both its keys, typed and folded; each key stays
    unjudged, so a marker stands beside both, whichever of the two leads to the latch."""
    _desk(plain / "desk", "off")
    (plain / "q" / "sub").mkdir(parents=True)
    _desk(plain / "q" / "desk")
    (plain / "link").symlink_to(plain / "q" / "sub", target_is_directory=True)
    desk_gate(plain / first)
    if by_an_earlier_version:  # it kept no folded note
        latch = gate_latch_path(plain / first)
        for key in consent._fold_keys(str(plain / first)):
            consent._note_of(key, latch).unlink()

    def refused(a, b):
        raise PermissionError(a)

    monkeypatch.setattr(consent.os.path, "samefile", refused)
    for _ in range(3):
        with pytest.raises(GateError, match="looser"):
            desk_gate(f"{plain}/link/../desk")


def test_the_real_path_is_folded_too(names_ignore_case, tmp_path):
    """Read through a link only; the folder is made again, and read by its own path in another case."""
    root = _desk(tmp_path / "Real", "off")
    (tmp_path / "link").symlink_to(root, target_is_directory=True)
    desk_gate(tmp_path / "link")
    root.rename(tmp_path / "aside")
    _desk(tmp_path / "Real")
    with pytest.raises(GateError, match="looser"):
        desk_gate(tmp_path / "real")


def test_a_folded_key_is_never_taken_for_a_typed_path(plain):
    """Nor does it leave a marker that a spelling with ``..`` read later would be judged by."""
    (plain / "a" / "x").mkdir(parents=True)
    _desk(plain / "a" / "desk")
    desk_gate(f"{plain}/A/x/../desk")
    notes = gate_latch_path(plain / "a" / "desk").parent
    typed = consent._note_of(f"{plain}/a/x/../desk", gate_latch_path(plain / "a" / "desk"))
    assert not typed.exists() and not list(notes.glob("*.pending"))


@pytest.mark.parametrize("second", ["a", "A"])
def test_a_spelling_follows_a_moved_link_like_the_path_typed_one_way(plain, second):
    """The third limit of ``_folded``: ``A`` and ``a`` are one path, so reading either moves both."""
    first, other = plain / "r1", plain / "r2"
    for place in (first, other):
        place.mkdir()
        _desk(place / "desk")
    link = plain / "a"
    link.symlink_to(first, target_is_directory=True)
    desk_gate(f"{plain}/a/desk")
    link.unlink()
    link.symlink_to(other, target_is_directory=True)
    desk_gate(f"{plain}/{second}/desk")
    _desk(first / "desk", "off")
    desk_gate(first / "desk")
    assert desk_gate(f"{plain}/a/desk") is not None  # the second folder, never read as strict
    _desk(first / "desk")
    with pytest.raises(GateError, match="looser"):
        desk_gate(first / "desk")


def test_a_folded_spelling_already_read_does_not_judge_its_collapsed_path_again(plain):
    """``a/x/../desk`` was read, so ``A/x/../desk`` is not new: reading it must not carry ``a/desk``
    from the first folder to the second."""
    (plain / "other" / "in").mkdir(parents=True)
    (plain / "r2" / "x").mkdir(parents=True)
    (plain / "r1").mkdir()
    for place in ("r1", "r2", "other"):
        _desk(plain / place / "desk")
    (plain / "r1" / "x").symlink_to(plain / "other" / "in", target_is_directory=True)
    link = plain / "a"
    link.symlink_to(plain / "r1", target_is_directory=True)
    desk_gate(f"{plain}/a/x/../desk")
    desk_gate(f"{plain}/a/desk")
    link.unlink()
    link.symlink_to(plain / "r2", target_is_directory=True)
    desk_gate(f"{plain}/A/x/../desk")
    desk_gate(_desk(plain / "r1" / "desk", "off"))
    with pytest.raises(GateError, match="looser"):
        desk_gate(f"{plain}/a/desk")


def test_a_folded_note_with_nothing_left_to_hold_is_pruned_like_any_other(plain):
    """Kept while something is at its path, removed once nothing is."""
    gone, stays = _desk(plain / "gone"), _desk(plain / "stays")
    notes = []
    for root in (gone, stays):
        desk_gate(root)
        latch = gate_latch_path(root)
        notes.append(consent._note_of(consent._fold_keys(str(root))[0], latch))
        latch.unlink()
    gone.rename(plain / "elsewhere")
    lines = [n.read_text(encoding="utf-8").split("\n") for n in notes]
    found = [consent._inert(n, x, consent._note_spelling(n, x)) for n, x in zip(notes, lines)]
    assert found == [True, False]
