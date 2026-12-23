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
