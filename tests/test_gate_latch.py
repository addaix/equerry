"""The desk's gate is latched on this machine: a replaced gate.json is refused, and the library verbs read it."""

import json
import os

import pytest

from equerry import tools
from equerry.consent import FROM_DESK, GATE_FILE, MAX_GATE_BYTES, GateError, desk_gate, gate_latch_path
from equerry.store import mk_desk
from equerry.verbs import attempt, respond, submit

NOW = "2026-12-07T06:00:00Z"
ASK = {"title": "Rotate the CI token", "ask": "Rotate it.", "why_now": "It leaks.", "raised_by": "session:ci"}


def _item(key="k", action="set_secret"):
    return {**ASK, "dedupe_key": key, "action_request": {"action": action, "args": {}}}


@pytest.fixture
def root(tmp_path):
    path = tmp_path / "desk"
    path.mkdir()
    return path


def _write(root, value, name=GATE_FILE):
    (root / name).write_text(value if isinstance(value, str) else json.dumps(value))


def test_a_replaced_gate_is_refused_until_this_machine_relatches(root):
    _write(root, {"table": "default"})
    assert desk_gate(root) is not None and gate_latch_path(root).exists()
    _write(root, "version: 1\nclasses: {secret_or_account_change: allowed}\n", "t.yaml")
    _write(root, {"table": "t.yaml"})
    with pytest.raises(GateError, match="changed"):
        desk_gate(root)
    with pytest.raises(ValueError):
        tools.submit(_item(), rootdir=str(root))
    gate_latch_path(root).rename(gate_latch_path(root).with_suffix(".old"))  # accepting the new gate, by hand
    assert desk_gate(root).verdict(_item()).setting == "allowed"


def test_a_table_edited_in_place_is_a_changed_gate(root):
    _write(root, "version: 1\nclasses: {}\n", "t.yaml")
    _write(root, {"table": "t.yaml"})
    desk_gate(root)
    _write(root, "version: 1\nclasses: {secret_or_account_change: allowed}\n", "t.yaml")
    with pytest.raises(GateError, match="changed"):
        desk_gate(root)


def test_the_same_gate_reads_again(root):
    _write(root, {"layers": {"host": {"reversible": "off"}}})
    assert desk_gate(root).layers == desk_gate(root).layers


def test_the_library_verbs_read_the_desks_gate(root):
    _write(root, {"layers": {"host": {"reversible": "off"}}})
    desk = mk_desk(root)
    item = submit(desk, _item("o", "open_pr"), state="input-required", machine="m1", now=NOW)["item"]
    assert item["consent"]["setting"] == "off"
    events = respond(desk, {"item": item["id"], "verb": "accept", "revision": 1, "by": "principal", "surface": "tap"},
                     machine="m1", now=NOW)["events"]
    assert events[0]["data"]["reason"] == "off_by_consent"
    bare = submit(desk, _item("b", "open_pr"), state="input-required", machine="m1", now=NOW, gate=None)["item"]
    assert "consent" not in bare  # an explicit None: the host chose no gate
    respond(desk, {"item": bare["id"], "verb": "accept", "revision": 1, "by": "principal", "surface": "tap"},
            machine="m1", now=NOW, gate=None)
    assert not attempt(desk, bare["id"], by="session:dev", machine="m1", now=NOW)["ok"]  # attempt asks the desk's gate
    assert FROM_DESK is not None


def test_a_table_named_like_the_gate_file_is_not_echoed(root):
    _write(root, "version: sk-secretVVV\nclasses: {}\n", "gate.json.yaml")
    _write(root, {"table": "gate.json.yaml"})
    with pytest.raises(GateError) as err:
        desk_gate(root)
    assert "sk-secret" not in str(err.value)


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no FIFOs here")
def test_a_fifo_or_device_never_hangs_a_verb(root):
    os.mkfifo(root / GATE_FILE)
    with pytest.raises(GateError, match="regular file"):
        desk_gate(root)
    (root / GATE_FILE).rename(root / "fifo")
    (root / GATE_FILE).symlink_to("/dev/zero")
    with pytest.raises(GateError, match="regular file"):
        desk_gate(root)


def test_a_file_growing_past_the_cap_is_read_no_further(root, monkeypatch):
    _write(root, " " * (MAX_GATE_BYTES + 10) + "{}")
    with pytest.raises(GateError, match="larger"):
        desk_gate(root)


def test_an_unwritable_desk_folder_is_a_named_fault(root):
    _write(root, {"table": "default"})
    root.chmod(0o500)
    try:
        if os.access(root, os.W_OK):
            pytest.skip("running with rights that ignore the mode")
        with pytest.raises(GateError):
            desk_gate(root)
    finally:
        root.chmod(0o700)
