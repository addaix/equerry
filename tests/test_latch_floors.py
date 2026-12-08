"""A machine never forgets a tightening it has read: every desk table it latched stays a floor (#71)."""

import json

import pytest

from equerry.consent import GateError, desk_gate, gate_latch_path

PROD = {"action_request": {"action": "open_pr", "args": {"title": "prod"}}}
PR = {"action_request": {"action": "open_pr", "args": {"title": "dev"}}}


@pytest.fixture
def root(tmp_path):
    path = tmp_path / "desk"
    path.mkdir()
    (path / "gate.json").write_text(json.dumps({"table": "t.yaml"}))
    return path


def _table(root, text):
    (root / "t.yaml").write_text("version: 1\n" + text)


def test_dropping_a_tightening_rule_does_not_loosen_the_verdict(root):
    _table(root, "rules: [{id: no-prod, class: reversible, match: \"args.title == 'prod'\", setting: 'off'}]\n")
    assert desk_gate(root).verdict(PROD).setting == "off"
    _table(root, "")
    assert desk_gate(root).verdict(PROD).setting == "off"  # the latched table is still a floor
    assert desk_gate(root).verdict(PR).setting == "allowed"  # and nothing else is tightened


def test_dropping_a_tightening_classification_does_not_loosen_the_verdict(root):
    _table(root, "classify: [{id: pr-strict, action: open_pr, class: secret_or_account_change}]\n")
    assert desk_gate(root).verdict(PR).setting == "off"
    _table(root, "")
    assert desk_gate(root).verdict(PR).setting == "off"


def test_tightenings_accumulate_and_removing_the_latch_forgets_them(root):
    _table(root, "rules: [{id: no-prod, class: reversible, match: \"args.title == 'prod'\", setting: 'off'}]\n")
    desk_gate(root)
    _table(root, "classes: {publish: 'off'}\n")
    gate = desk_gate(root)
    assert gate.verdict(PROD).setting == "off" and gate.verdict({"action_request": {"action": "publish_page"}}).setting == "off"
    gate_latch_path(root).rename(gate_latch_path(root).with_suffix(".old"))
    assert desk_gate(root).verdict(PROD).setting == "allowed"


def test_a_class_wide_loosening_is_still_refused(root):
    _table(root, "classes: {reversible: ask_first}\n")
    desk_gate(root)
    _table(root, "")
    with pytest.raises(GateError, match="looser"):
        desk_gate(root)


def test_a_damaged_latch_is_a_gate_error(root):
    _table(root, "")
    desk_gate(root)
    gate_latch_path(root).write_text('{"loosest": {}, "tables": ["version: [unclosed"]}')  # not an entry
    with pytest.raises(GateError):
        desk_gate(root)


def _kept(root):
    return json.loads(gate_latch_path(root).read_text())["tables"]


def test_a_comment_or_a_reformat_does_not_grow_the_latch(root):
    for n in range(5):
        _table(root, f"# edit {n}\n" + ("classes: {publish: 'off'}\n" if n % 2 else "classes:\n  publish: 'off'\n"))
        desk_gate(root)
    assert len(_kept(root)) == 1


def test_a_verdict_held_by_an_old_table_names_it(root):
    _table(root, "rules: [{id: no-prod, class: reversible, match: \"args.title == 'prod'\", setting: 'off'}]\n")
    desk_gate(root)
    _table(root, "")
    assert desk_gate(root).verdict(PROD).source == "latched:t.yaml#no-prod"


def test_a_full_latch_and_an_unreadable_one_name_the_way_out(root, monkeypatch):
    import equerry.consent as consent
    _table(root, "classes: {publish: 'off'}\n")
    desk_gate(root)
    with monkeypatch.context() as patched:  # only the cap: the state folder stays the test's own
        patched.setattr(consent, "MAX_LATCH_BYTES", len(gate_latch_path(root).read_bytes()) + 10)
        _table(root, "classes: {publish: 'off', schedule: 'off'}\n")
        with pytest.raises(GateError, match="full.*gate_latch_path"):
            desk_gate(root)
    held = json.loads(gate_latch_path(root).read_text())
    held["tables"][0]["data"]["classes"] = {"no_such_class": "allowed"}
    gate_latch_path(root).write_text(json.dumps(held))
    with pytest.raises(GateError, match="cannot be read.*gate_latch_path"):
        desk_gate(root)


RULE = "{id: no-prod, class: reversible, match: \"args.title == 'prod'\", setting: 'off'"


def test_a_live_table_with_a_revocation_time_is_refused(root):
    """``revoked`` is a day: a time part would stop a tightening rule up to a day early without a word (#82)."""
    for written in ("2099-01-01 23:00:00", "'2099-01-01 23:00'", "'2099-01-01T23:00:00Z'"):
        _table(root, f"rules: [{RULE}, revoked: {written}}}]\n")
        with pytest.raises(GateError, match="invalid"):
            desk_gate(root)
    _table(root, f"rules: [{RULE}, revoked: 2099-01-01}}]\n")
    assert desk_gate(root).verdict(PROD).setting == "off"


def test_a_date_time_an_older_latch_kept_still_reads_back(root):
    """A latch written before time parts were refused holds the date-time as text: reading it
    back must not brick the gate (review of #74)."""
    _table(root, f"rules: [{RULE}, revoked: 2099-01-01}}]\n")
    desk_gate(root)
    latch = gate_latch_path(root)
    held = json.loads(latch.read_text())
    held["tables"][0]["data"]["rules"][0]["revoked"] = "2099-01-01 10:00:00"
    latch.write_text(json.dumps(held))
    _table(root, "")
    assert desk_gate(root).verdict(PROD).setting == "off"
    assert desk_gate(root).verdict(PR).setting == "allowed"


def _gate_json(root, layers):
    (root / "gate.json").write_text(json.dumps({"table": "t.yaml", "layers": layers}))


def test_dropping_a_layer_alone_is_still_refused(root):
    _table(root, "")
    _gate_json(root, {"team": {"reversible": "ask_first"}})
    assert desk_gate(root).verdict(PR).setting == "ask_first"
    _gate_json(root, {})
    with pytest.raises(GateError, match="looser"):
        desk_gate(root)


def test_a_layer_narrowing_stays_a_floor_when_a_new_table_moves_the_action_to_another_class(root):
    """Held by the class-wide latch alone, a layer on ``reversible`` left ``open_pr`` free to be
    reclassified into a class the layer never named (#82)."""
    _table(root, "")
    _gate_json(root, {"team": {"reversible": "ask_first"}})
    assert desk_gate(root).verdict(PR).setting == "ask_first"
    _table(root, "classify: [{id: pr-as-publish, action: open_pr, class: publish}]\n"
                 "classes: {publish: allowed, reversible: ask_first}\n")
    _gate_json(root, {})  # the layer is gone and the class-wide latch is met, but open_pr now leaves the class
    assert desk_gate(root).verdict(PR).setting == "ask_first"


def test_a_held_layer_is_a_floor_even_when_the_gate_no_longer_lists_it(root):
    _table(root, "")
    _gate_json(root, {"team": {"reversible": "ask_first"}})
    desk_gate(root)
    gate = desk_gate(root)
    assert gate.held_layers and gate.held_layers[0][1] == {"reversible": "ask_first"}


def test_removing_the_latch_forgets_the_layer_floors(root):
    _table(root, "")
    _gate_json(root, {"team": {"reversible": "ask_first"}})
    desk_gate(root)
    gate_latch_path(root).rename(gate_latch_path(root).with_suffix(".old"))
    _gate_json(root, {})
    assert desk_gate(root).verdict(PR).setting == "allowed"
    assert desk_gate(root).held_layers == ()


def test_the_same_layers_do_not_grow_the_latch_and_a_damaged_layer_entry_names_the_way_out(root):
    _table(root, "")
    _gate_json(root, {"team": {"reversible": "ask_first"}})
    desk_gate(root)
    first = gate_latch_path(root).read_text()
    desk_gate(root)
    assert gate_latch_path(root).read_text() == first
    latch = gate_latch_path(root)
    held = json.loads(first)
    for data in ({"reversible": "nonsense"}, {"no_such_class": "off"}):
        held["layers"] = [{"name": "team", "data": data}]
        latch.write_text(json.dumps(held))
        with pytest.raises(GateError, match="gate_latch_path"):
            desk_gate(root)


@pytest.mark.parametrize("key", ["2026-12-01", "1"])
def test_a_key_that_is_not_text_is_a_gate_error_not_a_traceback(root, key):
    _table(root, f"{key}: note\n")
    with pytest.raises(GateError):
        desk_gate(root)


@pytest.mark.parametrize("text", ["", "   \n", '{"loosest": {}, "tables": [{"sha256": [1], "data": {}}]}', "[]", "not json"])
def test_a_damaged_latch_file_names_the_way_out(root, text):
    _table(root, "")
    desk_gate(root)
    gate_latch_path(root).write_text(text)
    with pytest.raises(GateError, match="gate_latch_path"):
        desk_gate(root)


@pytest.mark.parametrize("damage", ["not utf-8", "a directory", "an unknown setting", "a dangling link"])
def test_any_damaged_latch_names_the_way_out(root, damage, tmp_path):
    _table(root, "")
    desk_gate(root)
    latch = gate_latch_path(root)
    if damage == "not utf-8":
        latch.write_bytes(b"\xff\xfe{")
    elif damage == "an unknown setting":
        held = json.loads(latch.read_text())
        held["loosest"]["publish"] = "OFF"
        latch.write_text(json.dumps(held))
    else:
        latch.rename(tmp_path / "moved-latch")
        if damage == "a directory":
            latch.mkdir()
        else:
            latch.symlink_to(tmp_path / "nowhere")
    with pytest.raises(GateError, match="gate_latch_path"):
        desk_gate(root)


def test_a_damaged_latch_is_named_from_home_not_by_its_full_path(tmp_path, monkeypatch):
    from equerry.consent import _held_latch

    monkeypatch.setenv("HOME", str(tmp_path))
    bad = tmp_path / ".local" / "state" / "latch.json"
    bad.parent.mkdir(parents=True)
    bad.write_text("not json")
    with pytest.raises(GateError) as caught:
        _held_latch(bad)
    assert str(tmp_path) not in str(caught.value)
    assert "~/.local/state/latch.json" in str(caught.value)
