"""The latch holds the desk's path, not only its inode (#75), and one file still resets it."""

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


def test_a_folder_made_again_at_the_same_path_is_still_held(tmp_path):
    root = _desk(tmp_path / "desk", "off")
    desk_gate(root)
    root.rename(tmp_path / "aside")
    _desk(root)  # a new folder, a looser gate, no gate.required
    with pytest.raises(GateError, match="looser"):
        desk_gate(root)


def test_a_missing_gate_in_a_recreated_folder_is_an_error(tmp_path):
    root = _desk(tmp_path / "desk", "off")
    desk_gate(root)
    shutil.rmtree(root)
    root.mkdir()
    with pytest.raises(GateError, match="missing"):
        desk_gate(root)


def test_a_moved_folder_is_still_held_and_one_file_resets_it(tmp_path):
    root = _desk(tmp_path / "desk", "off")
    desk_gate(root)
    moved = tmp_path / "moved"
    root.rename(moved)
    _desk(moved)
    with pytest.raises(GateError, match="looser"):
        desk_gate(moved)
    _desk(moved, "off")
    desk_gate(moved)
    gate_latch_path(moved).unlink()
    _desk(moved)
    assert desk_gate(moved) is not None


def test_a_latch_kept_under_the_inode_by_an_earlier_version_still_holds(tmp_path):
    root = _desk(tmp_path / "desk", "off")
    desk_gate(root)
    latch = gate_latch_path(root)
    st = os.stat(root)
    legacy = latch.with_name(f"{st.st_dev}-{st.st_ino}.json")
    latch.rename(legacy)
    latch.with_name(f"{st.st_dev}-{st.st_ino}.at").unlink()
    _desk(root)
    with pytest.raises(GateError, match="looser"):
        desk_gate(root)
    _desk(root, "off")
    desk_gate(root)
    assert latch.exists() and not legacy.exists()
