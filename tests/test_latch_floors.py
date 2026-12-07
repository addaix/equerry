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


def test_a_revocation_written_as_a_date_time_latches_and_reads_back(root):
    """A YAML date-time (``2099-01-01 10:00:00``) is kept in the latch as text: reading it
    back must not brick the gate (review of #74)."""
    rule = "{id: no-prod, class: reversible, match: \"args.title == 'prod'\", setting: 'off'"
    _table(root, f"rules: [{rule}, revoked: 2099-01-01 10:00:00}}]\n")
    assert desk_gate(root).verdict(PROD).setting == "off"
    _table(root, "")
    assert desk_gate(root).verdict(PROD).setting == "off"
    assert desk_gate(root).verdict(PR).setting == "allowed"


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
