"""The desk's own gate: gate.json in the desk folder, read by the tools surface so no caller chooses."""

import json

import pytest

from equerry import tools
from equerry.consent import GATE_FILE, GATE_LATCH, MAX_GATE_BYTES, ConsentError, desk_gate, gate_latch_path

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
    page = tools.submit(_item("pg", "publish_page"), rootdir=str(root))["item"]
    assert (page["consent"]["setting"], page["consent"]["from"]) == ("off", "host")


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
    from equerry.events import machine_id
    _gate_file(root, {"layers": {"host": {"reversible": "off"}}, "writer": machine_id(None)})
    out = tools.attempt(item["id"], by="session:dev", rootdir=str(root))
    assert not out["ok"] and "off" in out["reason"]
    _gate_file(root, "{broken")
    with pytest.raises(ValueError):
        tools.attempt(item["id"], by="session:dev", rootdir=str(root))



@pytest.mark.parametrize("text", [
    '{"table": "strict.yaml", "table": "default"}',
    '{"layers": {"host": {"publish": "off"}, "host": {}}}',
    '{"layers": {"h": {"reversible": "off", "reversible": "allowed"}}}',
    "[" * 100000 + "]" * 100000,
    '{"table": "~nosuchuser-xyz/t.yaml"}',
    '{"table": "a\\u0000b.yaml"}',
    '{"layers": {"SECRET-TOKEN": {"nope": "off"}}}',
])
def test_duplicates_deep_nesting_and_odd_paths_fail_closed_without_echo(root, text):
    _gate_file(root, text)
    with pytest.raises(ConsentError) as err:
        desk_gate(root)
    assert str(err.value).startswith(GATE_FILE) and "SECRET" not in str(err.value)


def test_a_table_that_does_not_validate_is_not_echoed(root):
    (root / "t.yaml").write_text("version: 'SECRET'\nclasses: {}\n")
    _gate_file(root, {"table": "t.yaml"})
    with pytest.raises(ConsentError) as err:
        desk_gate(root)
    assert "SECRET" not in str(err.value) and str(err.value).startswith(GATE_FILE)


@pytest.mark.parametrize("make", ["dangling", "loop"])
def test_a_broken_symlink_is_a_broken_gate_not_no_gate(root, make):
    target = root / ("nowhere.json" if make == "dangling" else GATE_FILE)
    (root / GATE_FILE).symlink_to(target)
    with pytest.raises(ConsentError):
        desk_gate(root)
    with pytest.raises(ValueError):
        tools.submit(_item(), rootdir=str(root))


def test_a_huge_file_is_refused_unread(root):
    _gate_file(root, " " * (MAX_GATE_BYTES + 1) + "{}")
    with pytest.raises(ConsentError, match="larger"):
        desk_gate(root)


def test_a_bare_false_layer_value_reads_as_off(root):
    _gate_file(root, {"layers": {"host": {"reversible": False}}})
    assert desk_gate(root).layers == (("host", {"reversible": "off"}),)


def test_once_a_desk_has_had_a_gate_a_missing_file_is_an_error(root):
    _gate_file(root, {"table": "default"})
    assert desk_gate(root) is not None and (root / GATE_LATCH).exists()
    (root / GATE_FILE).rename(root / "gate.json.bak")
    with pytest.raises(ConsentError, match="missing"):
        desk_gate(root)
    with pytest.raises(ValueError):
        tools.submit(_item(), rootdir=str(root))
    (root / GATE_LATCH).rename(root / "gate.required.bak")  # dropping the gate on purpose: both files go,
    with pytest.raises(ConsentError, match="missing"):  # and this machine's latch too
        desk_gate(root)
    gate_latch_path(root).rename(gate_latch_path(root).with_suffix(".old"))
    assert desk_gate(root) is None
