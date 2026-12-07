"""The desk's own gate: gate.json in the desk folder, read by the tools surface so no caller chooses."""

import json

import pytest

from equerry import tools
from equerry.consent import GATE_FILE, ConsentError, desk_gate

ASK = {"title": "Rotate the CI token", "ask": "Rotate it.", "why_now": "It leaks.", "raised_by": "session:ci"}


def _item(key="k", action="set_secret"):
    return {**ASK, "dedupe_key": key, "action_request": {"action": action, "args": {}}}


@pytest.fixture
def root(tmp_path):
    path = tmp_path / "desk"
    path.mkdir()
    return path


def _gate_file(root, value):
    (root / GATE_FILE).write_text(value if isinstance(value, str) else json.dumps(value))


def test_no_file_no_gate_and_the_tools_behave_as_before(root):
    assert desk_gate(root) is None
    item = tools.submit(_item(), rootdir=str(root))["item"]
    assert item["state"] == "submitted" and "consent" not in item


def test_the_desks_gate_routes_every_submission(root):
    _gate_file(root, {"table": "default"})
    item = tools.submit(_item(), rootdir=str(root))["item"]
    assert item["consent"]["setting"] == "off" and item["state"] == "input-required"


def test_layers_and_an_instance_table_relative_to_the_desk(root):
    (root / "consent.yaml").write_text("version: 1\nclasses: {reversible: ask_first}\n")
    _gate_file(root, {"table": "consent.yaml", "layers": {"host": {"publish": "off"}}})
    gate = desk_gate(root)
    assert gate.table.source == "consent.yaml" and gate.layers == (("host", {"publish": "off"}),)
    item = tools.submit(_item("p", "open_pr"), rootdir=str(root))["item"]
    assert item["consent"]["setting"] == "ask_first"


@pytest.mark.parametrize("bad", [
    "{not json", "[]", {"table": 3}, {"tabel": "default"}, {"layers": {"host": {"no_such_class": "off"}}},
    {"layers": {"host": {"publish": "wide-open"}}}, {"layers": ["host"]}, {"table": "missing.yaml"},
])
def test_a_broken_gate_file_stops_submit_without_echoing_it(root, bad):
    _gate_file(root, bad)
    with pytest.raises(ConsentError):
        desk_gate(root)
    with pytest.raises(ValueError) as err:
        tools.submit(_item(), rootdir=str(root))
    assert "wide-open" not in str(err.value) and "not json" not in str(err.value)
    assert not (root / "items").exists() or list((root / "items").iterdir()) == []


def test_a_table_elsewhere_by_absolute_path(root, tmp_path):
    (tmp_path / "instance.yaml").write_text("version: 1\nclasses: {reversible: off}\n".replace("off", '"off"'))
    _gate_file(root, {"table": str(tmp_path / "instance.yaml")})
    assert desk_gate(root).table.source == "instance.yaml"


def test_apply_and_respond_route_an_edit_with_the_desks_gate(root):
    _gate_file(root, {"table": "default"})
    item = tools.submit(_item("o", "open_pr"), rootdir=str(root))["item"]
    out = tools.respond({"item": item["id"], "verb": "edit", "revision": item["revision"], "by": "principal",
                         "surface": "tap", "args": {"title": "x"}}, rootdir=str(root))
    assert [e["type"] for e in out["events"]][0] == "equerry.item.responded"


def test_attempt_judges_with_the_desks_gate(root):
    item = tools.submit(_item("o", "open_pr"), rootdir=str(root), state="input-required")["item"]  # no gate yet: unrouted
    tools.respond({"item": item["id"], "verb": "accept", "revision": 1, "by": "principal", "surface": "tap"},
                  rootdir=str(root))
    _gate_file(root, {"layers": {"host": {"reversible": "off"}}})
    out = tools.attempt(item["id"], by="session:dev", rootdir=str(root))
    assert not out["ok"] and "off" in out["reason"]
    _gate_file(root, "{broken")
    with pytest.raises(ValueError):
        tools.attempt(item["id"], by="session:dev", rootdir=str(root))
