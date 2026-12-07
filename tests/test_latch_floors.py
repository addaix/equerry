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
    gate_latch_path(root).write_text('{"loosest": {}, "tables": ["version: [unclosed"]}')
    with pytest.raises(GateError):
        desk_gate(root)
