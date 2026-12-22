"""Drafts of "always allow this": narrow, valid in a real file, and never written by the code."""

from datetime import date

import pytest
import yaml

from equerry import consent, tools
from equerry.saved_rules import MATCHED_FACTS, NOT_DRAFTED, TARGET_FACTS, draft_rule

FACTS = {"owner": "Acme", "repo": "Acme/Docs", "visibility": "public"}
DAY = date(2026, 1, 10)


def _file(tmp_path, *entries):
    path = tmp_path / "consent.yaml"
    path.write_text("version: 1\nrules:\n" + "".join(entries), encoding="utf-8")
    return consent.load_table(path)


def test_the_yaml_pasted_into_a_file_gives_what_the_draft_says(tmp_path):
    draft = draft_rule("release", facts=FACTS, today=DAY)
    table = _file(tmp_path, draft["yaml"])
    assert consent.decide("release", facts=FACTS, table=table).setting == draft["with_rule"]["setting"] == "allowed"
    assert consent.decide("release", facts=FACTS, table=table).source == f"consent.yaml#{draft['rule']['id']}"
    assert yaml.safe_load(draft["yaml"])[0]["review_by"] == date(2026, 4, 10)


@pytest.mark.parametrize("other", [{"repo": "acme/other"}, {"visibility": "private"}, {"owner": "else"}, {"repo": None}])
def test_the_rule_holds_for_no_other_target(tmp_path, other):
    table = _file(tmp_path, draft_rule("release", facts=FACTS)["yaml"])
    facts = {k: v for k, v in {**FACTS, **other}.items() if v is not None}
    assert consent.decide("release", facts=facts, table=table).setting == "ask_first"
    assert consent.decide("release", args=FACTS, table=table).setting == "ask_first"  # the raiser's word


def test_the_draft_says_that_it_covers_the_whole_class_on_the_target():
    draft = draft_rule("release", facts=FACTS)
    assert draft["covers"].startswith("every publish action where ") and "not only release" in draft["covers"]


@pytest.mark.parametrize("facts", [None, {}, {"owner": "acme"}, {"visibility": "public"}, {"repo": ""}, {"repo": 7}])
def test_without_a_fact_that_names_the_target_there_is_no_draft(facts):
    with pytest.raises(consent.ConsentError, match="names the target"):
        draft_rule("release", {"repo": "acme/docs"}, facts=facts)


def _action_of(cls):
    return next(r["action"] for r in consent.default_table().classify if r["class"] == cls and "when" not in r)


@pytest.mark.parametrize("cls", sorted(NOT_DRAFTED))
def test_a_class_too_wide_for_a_rule_has_no_draft(cls):
    action = "never heard of" if cls == "unknown" else _action_of(cls)
    with pytest.raises(consent.ConsentError, match=f"no draft for {cls}"):
        draft_rule(action, facts=FACTS)


def test_what_is_allowed_or_off_has_no_draft():
    with pytest.raises(consent.ConsentError, match="allowed already"):
        draft_rule("open_pr", facts=FACTS)
    with pytest.raises(consent.ConsentError, match="off for this action"):
        draft_rule("set_secret", facts=FACTS)
    with pytest.raises(consent.ConsentError, match="off for this action"):
        draft_rule("release", facts=FACTS, layers=[("letter:x", {"publish": "off"})])


def test_a_layer_that_holds_the_action_is_named():
    draft = draft_rule("release", facts=FACTS, layers=[("letter:x", {"publish": "ask_first"})])
    assert draft["with_rule"] == {"setting": "ask_first", "from": "letter:x"}


def test_a_desk_s_own_gate_stays_at_the_shipped_table(tmp_path):
    """What ``on_a_desk`` says is what the gate of a desk with that very file gives."""
    draft = draft_rule("release", facts=FACTS)
    _file(tmp_path, draft["yaml"])
    (tmp_path / "gate.json").write_text('{"table": "consent.yaml"}', encoding="utf-8")
    verdict = consent.desk_gate(tmp_path).verdict({"action_request": {"action": "release"}})
    assert verdict.setting == draft["on_a_desk"] == "ask_first"


def test_a_second_rule_gets_its_own_id(tmp_path):
    first = draft_rule("release", facts=FACTS)
    table = _file(tmp_path, first["yaml"])
    second = draft_rule("release", facts={**FACTS, "visibility": "private"}, table=table)
    assert second["rule"]["id"] == first["rule"]["id"] + "-2"
    _file(tmp_path, first["yaml"], second["yaml"])  # both load together


@pytest.mark.parametrize("name", ["o'brien", 'the "docs"', "a: b #c", "é\u2028x"])
def test_a_name_with_odd_characters_stays_inside_its_rule(tmp_path, name):
    facts = {"recipient": name}
    table = _file(tmp_path, draft_rule("send_message", facts=facts)["yaml"])
    assert consent.decide("send_message", facts=facts, table=table).setting == "allowed"
    assert consent.decide("send_message", facts={"recipient": "x"}, table=table).setting == "ask_first"


def test_a_name_with_both_quotes_is_refused_without_repeating_it():
    with pytest.raises(consent.ConsentError) as caught:
        draft_rule("send_message", facts={"recipient": "' or \"x\" == \"x"})
    assert "or" not in str(caught.value).split() and "both kinds of quotes" in str(caught.value)


def test_every_fact_a_draft_matches_is_one_the_table_reserves():
    assert set(TARGET_FACTS) < set(MATCHED_FACTS) <= consent.default_table().facts


def test_the_command_gives_the_draft_or_the_reason(tmp_path):
    out = tools.consent_rule("release", facts='{"repo": "acme/docs"}')
    assert out["ok"] and out["rule"]["match"] == "repo == 'acme/docs'"
    assert tools.consent_rule("release") == {"ok": False, "error": out_reason()}
    assert tools.consent_rule("release", facts="[")["ok"] is False
    assert tools.consent_rule("release", table=str(tmp_path / "none.yaml"))["error"].startswith("table: cannot read")
    assert not list(tmp_path.iterdir())


def out_reason():
    return "no resolved fact names the target (repo, recipient, target), so a rule would cover all of publish"
