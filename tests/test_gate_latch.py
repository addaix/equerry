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


def test_a_desk_table_can_never_go_below_the_shipped_table(root):
    _write(root, "version: 1\nclasses: {secret_or_account_change: allowed}\nclassify:\n  - {id: mine, action: set_secret, class: reversible}\n", "t.yaml")
    _write(root, {"table": "t.yaml"})
    gate = desk_gate(root)
    assert gate.verdict(_item()).setting == "off"  # neither the class nor a reclassification loosens it
    item = tools.submit(_item(), rootdir=str(root))["item"]
    assert item["consent"]["setting"] == "off"


def test_a_looser_gate_than_the_latched_one_is_refused_until_relatched(root):
    _write(root, {"layers": {"host": {"reversible": "off"}}})
    assert desk_gate(root).verdict(_item("o", "open_pr")).setting == "off"
    _write(root, {"table": "default"})  # the narrowing dropped
    with pytest.raises(GateError, match="looser"):
        desk_gate(root)
    with pytest.raises(ValueError):
        tools.submit(_item(), rootdir=str(root))
    gate_latch_path(root).rename(gate_latch_path(root).with_suffix(".old"))  # accepting it, by hand
    assert desk_gate(root).verdict(_item("o", "open_pr")).setting == "allowed"


def test_a_tightening_or_a_reformat_is_accepted_and_latched(root):
    _write(root, {"table": "default"})
    desk_gate(root)
    _write(root, '{ "table" :  "default",\n "layers": {"host": {"reversible": "off"}} }')
    assert desk_gate(root).verdict(_item("o", "open_pr")).setting == "off"
    _write(root, '{"layers": {"host": {"reversible": "off"}}, "table": "default"}')
    assert desk_gate(root) is not None
    _write(root, {"table": "default"})
    with pytest.raises(GateError, match="looser"):  # the tightening was latched
        desk_gate(root)


def test_two_spellings_of_one_folder_share_a_latch(root, tmp_path):
    (tmp_path / "alias").symlink_to(root)
    assert gate_latch_path(root) == gate_latch_path(tmp_path / "alias")


def test_a_relative_state_home_is_ignored(root, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", "relative/state")
    assert gate_latch_path(root).is_absolute()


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
    _write(root, "version: 1\nclasses: {sk-secretVVV: allowed}\n", "gate.json.yaml")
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


def test_the_read_is_bounded_whatever_stat_says(root, monkeypatch):
    import equerry.consent as consent
    _write(root, " " * (MAX_GATE_BYTES + 10) + "{}")
    real = consent.Path.stat

    class Small:
        st_mode, st_size = 0o100644, 10  # a regular file that claims to be small

    monkeypatch.setattr(consent.Path, "stat", lambda self, *a, **k: Small() if self.name == GATE_FILE else real(self, *a, **k))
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
