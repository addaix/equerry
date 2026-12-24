"""Drafts of "always allow this": narrow, valid in a real file, and never written by the code."""

from datetime import date

import pytest
import yaml

from equerry import consent, tools
from equerry.saved_rules import NOT_DRAFTED, TARGET_FACTS, draft_rule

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


@pytest.mark.parametrize("other", [{"repo": "acme/other"}, {"visibility": "private"}, {"repo": None}])
def test_the_rule_holds_for_no_other_target(tmp_path, other):
    table = _file(tmp_path, draft_rule("release", facts=FACTS)["yaml"])
    facts = {k: v for k, v in {**FACTS, **other}.items() if v is not None}
    assert consent.decide("release", facts=facts, table=table).setting == "ask_first"
    assert consent.decide("release", args=FACTS, table=table).setting == "ask_first"  # the raiser's word


def test_the_draft_says_that_it_covers_the_whole_class_on_the_target():
    draft = draft_rule("release", facts=FACTS)
    assert draft["covers"].startswith("every publish action where ") and "not only release" in draft["covers"]


@pytest.mark.parametrize("facts", [None, {}, {"owner": "acme"}, {"visibility": "public"}, {"repo": ""}, {"repo": " \u200b"}, {"repo": 7}])
def test_without_a_fact_that_names_the_target_there_is_no_draft(facts):
    with pytest.raises(consent.ConsentError, match="names the target"):
        draft_rule("release", facts=facts)


def _action_of(cls):
    return next(r["action"] for r in consent.default_table().classify if r["class"] == cls and "when" not in r)


@pytest.mark.parametrize("cls", sorted(NOT_DRAFTED))
def test_a_class_too_wide_for_a_rule_has_no_draft(cls):
    action = "never heard of" if cls == "unknown" else _action_of(cls)
    table = consent.table_from({"version": 1, "classes": {cls: "ask_first"}}, base=consent.default_table())
    with pytest.raises(consent.ConsentError, match=f"no draft for {cls}"):
        draft_rule(action, facts=FACTS, table=table)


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
    assert verdict.setting == draft["on_a_desk"]["without_facts"] == draft["on_a_desk"]["with_facts"] == "ask_first"


def _refused(tmp_path, rules, action, facts, *, extra=""):
    path = tmp_path / "consent.yaml"
    path.write_text(f"version: 1\n{extra}rules:\n" + "".join(f"  - {r}\n" for r in rules), encoding="utf-8")
    table = consent.load_table(path)
    assert consent.decide(action, facts=facts, table=table).setting == "ask_first"
    with pytest.raises(consent.ConsentError, match=r"outrank a stricter one of the table \(mine\)"):
        draft_rule(action, facts=facts, table=table)


@pytest.mark.parametrize("condition, extra", [
    ("environment == 'production'", "facts: [environment]\n"), ("branch == 'main'", ""), ("args.kind == 'major'", "")])
def test_a_draft_never_outranks_a_stricter_rule(tmp_path, condition, extra):
    """The most specific rule wins: a draft that says nothing of the rule's fact would undo it."""
    rule = f'{{id: mine, class: publish, match: "{condition}", setting: ask_first}}'
    _refused(tmp_path, [rule], "release", FACTS, extra=extra)
    rule = f'{{id: mine, class: publish, match: "{condition}", setting: "off"}}'
    path = tmp_path / "consent.yaml"
    path.write_text(f"version: 1\n{extra}rules:\n  - {rule}\n", encoding="utf-8")
    with pytest.raises(consent.ConsentError, match="off for this action"):  # unresolved: the gate holds it
        draft_rule("release", facts=FACTS, table=consent.load_table(path))


@pytest.mark.parametrize("fact, mine, other", [("machine", "dev", "prod"), ("branch", "dev", "main")])
def test_every_resolved_fact_is_in_the_rule_so_a_stricter_rule_for_another_value_holds(tmp_path, fact, mine, other):
    rule = f'{{id: mine, class: publish, match: "{fact} == \'{other}\'", setting: "off"}}\n'
    table = _file(tmp_path, f"- {rule}")
    draft = draft_rule("release", facts={**FACTS, fact: mine}, table=table)
    assert f"{fact} == '{mine}'" in draft["rule"]["match"]
    table = _file(tmp_path, f"- {rule}", draft["yaml"])
    assert consent.decide("release", facts={**FACTS, fact: mine}, table=table).setting == "allowed"
    assert consent.decide("release", facts={**FACTS, fact: other}, table=table).setting == "off"
    assert consent.decide("release", facts=FACTS, table=table).setting == "off"


@pytest.mark.parametrize("value", [["alice"], True, 1.5, {"a": 1}])
def test_a_fact_no_condition_can_say_is_refused_not_dropped(value):
    with pytest.raises(consent.ConsentError, match="recipient is not text or a whole number"):
        draft_rule("send_message", facts={"target": "team-chat", "recipient": value})


def test_a_whole_number_is_matched(tmp_path):
    facts = {"target": "team-chat", "recipient": 8}
    table = _file(tmp_path, draft_rule("send_message", facts=facts)["yaml"])
    assert consent.decide("send_message", facts=facts, table=table).setting == "allowed"
    assert consent.decide("send_message", facts={**facts, "recipient": 7}, table=table).setting == "ask_first"


def test_a_fact_the_table_does_not_know_is_refused_without_repeating_it():
    with pytest.raises(consent.ConsentError, match="1 of the facts given") as caught:
        draft_rule("release", facts={**FACTS, "zanzibar": "x"})
    assert "zanzibar" not in str(caught.value)


def test_an_action_of_an_undecided_class_has_no_draft():
    table = consent.default_table()
    several = [r["action"] for r in table.classify if "when" in r]
    undecided = [a for a in dict.fromkeys(several) if len(consent.classify(a, consent.namespace(None, {"target": "x"}, table=table), table=table)) > 1]
    assert undecided
    for action in undecided:
        with pytest.raises(consent.ConsentError):
            draft_rule(action, facts={"target": "x"})


def test_a_class_the_instance_tightened_stays_so_on_a_desk_which_refuses_the_file(tmp_path):
    before = "version: 1\nclasses: {reversible: ask_first}\nrules:\n"
    path = tmp_path / "consent.yaml"
    path.write_text(before + "  []\n", encoding="utf-8")
    (tmp_path / "gate.json").write_text('{"table": "consent.yaml"}', encoding="utf-8")
    item = {"action_request": {"action": "open_pr"}}
    assert consent.desk_gate(tmp_path).verdict(item).setting == "ask_first"
    draft = draft_rule("open_pr", facts=FACTS, table=consent.load_table(path))
    assert (draft["with_rule"]["setting"], draft["on_a_desk"]["without_facts"], draft["desk_refuses"]) == ("allowed", "ask_first", True)
    path.write_text(before + draft["yaml"], encoding="utf-8")
    with pytest.raises(consent.GateError, match="looser"):
        consent.desk_gate(tmp_path)
    assert draft_rule("release", facts=FACTS)["desk_refuses"] is False
    held = draft_rule("open_pr", facts=FACTS, table=_tight(), layers=[("desk", {"reversible": "ask_first"})])
    assert held["desk_refuses"] is False  # the layer holds the class either way


def _tight():
    return consent.table_from({"version": 1, "classes": {"reversible": "ask_first"}}, base=consent.default_table())


def test_a_desk_that_resolves_the_facts_gives_the_other_setting(tmp_path):
    draft = draft_rule("open_pr", facts=FACTS, table=_tight())
    text = "version: 1\nclasses: {reversible: ask_first}\nrules:\n" + draft["yaml"]
    gate = consent.Gate(table=consent.table_from_text(text), facts=lambda item: FACTS)
    item = {"action_request": {"action": "open_pr"}}
    assert gate.verdict(item).setting == draft["on_a_desk"]["with_facts"] == "allowed"
    assert consent.Gate(table=consent.table_from_text(text)).verdict(item).setting == draft["on_a_desk"]["without_facts"] == "ask_first"


def test_a_rule_drafted_again_still_loads(tmp_path):
    first = draft_rule("release", facts=FACTS, today=DAY)
    revoked = first["yaml"] + "  revoked: 2026-02-01\n"
    again = draft_rule("release", facts=FACTS, table=_file(tmp_path, revoked), today=date(2026, 3, 1))
    assert again["rule"]["id"] == first["rule"]["id"] + "-1"
    assert consent.decide("release", facts=FACTS, table=_file(tmp_path, revoked, again["yaml"]), today=date(2026, 3, 1)).setting == "allowed"
    with pytest.raises(consent.ConsentError, match="has this rule already \\(letter:x holds"):
        draft_rule("release", facts=FACTS, table=_file(tmp_path, first["yaml"]), layers=[("letter:x", {"publish": "ask_first"})])


def test_an_owner_rule_holds_where_only_the_repository_is_resolved(tmp_path):
    rule = '- {id: mine, class: publish, match: "owner != \'else\'", setting: "off"}\n'
    facts = {"owner": "else", "repo": "else/x"}
    table = _file(tmp_path, rule, draft_rule("release", facts=facts, table=_file(tmp_path, rule))["yaml"])
    assert consent.decide("release", facts=facts, table=table).setting == "allowed"
    assert consent.decide("release", facts={"repo": "else/x"}, table=table).setting == "off"


def test_letters_beyond_ascii_are_shown_escaped():
    assert draft_rule("send_message", facts={"recipient": "\u0430lice"})["not_ascii"] == {"recipient": "\\u0430lice"}
    assert draft_rule("release", facts=FACTS)["not_ascii"] == {}


def test_the_draft_goes_into_the_shipped_template_and_claims_no_signature(tmp_path):
    text = consent.SOURCE_TABLE.read_text(encoding="utf-8")
    draft = draft_rule("release", facts=FACTS)
    path = tmp_path / "consent.yaml"
    assert text.count("\nrules: []\n") == 1
    path.write_text(text.replace("\nrules: []\n", "\nrules:\n" + draft["yaml"]), encoding="utf-8")
    assert consent.decide("release", facts=FACTS, table=consent.load_table(path)).setting == "allowed"
    assert "by" not in draft["rule"] and "only the principal adds" in draft["by_hand"]


def test_two_drafts_from_one_table_load_together(tmp_path):
    names = ["Мария", "Иван", "x" * 70 + "1", "x" * 70 + "2"]
    drafts = [draft_rule("send_message", facts={"recipient": n})["yaml"] for n in names]
    drafts += [draft_rule("release", facts={**FACTS, "visibility": v})["yaml"] for v in ("public", "private")]
    assert len(_file(tmp_path, *drafts).rules) == 6


@pytest.mark.parametrize("name", ["alice\x85smith", "a\u2028b", "\u202eecila", "al\u200bice", "a\tb", "a\xa0b"])
def test_a_character_that_does_not_show_is_refused(name):
    with pytest.raises(consent.ConsentError, match="does not show") as caught:
        draft_rule("send_message", facts={"recipient": name})
    assert name not in str(caught.value)


@pytest.mark.parametrize("name", ["o'brien", 'the "docs"', "a: b #c", "é ü", "- [x]", "null"])
def test_a_name_with_odd_characters_stays_inside_its_rule(tmp_path, name):
    facts = {"recipient": name}
    table = _file(tmp_path, draft_rule("send_message", facts=facts)["yaml"])
    assert consent.decide("send_message", facts=facts, table=table).setting == "allowed"
    assert consent.decide("send_message", facts={"recipient": "x"}, table=table).setting == "ask_first"


def test_a_name_with_both_quotes_is_refused_without_repeating_it():
    with pytest.raises(consent.ConsentError) as caught:
        draft_rule("send_message", facts={"recipient": "' or \"x\" == \"x"})
    assert "or" not in str(caught.value).split() and "both kinds of quotes" in str(caught.value)


def test_every_fact_that_names_a_target_is_one_the_table_reserves():
    assert set(TARGET_FACTS) <= consent.default_table().facts


def test_the_command_gives_the_draft_or_the_reason(tmp_path):
    out = tools.consent_rule("release", table="default", facts='{"repo": "acme/docs"}')
    assert out["ok"] and out["rule"]["match"] == "repo == 'acme/docs'"
    assert tools.consent_rule("release", table="default") == {"ok": False, "error": out_reason()}
    assert tools.consent_rule("release", table="default", facts="[")["ok"] is False
    assert tools.consent_rule("release", facts=FACTS)["error"].startswith("table: name the consent file")
    assert tools.consent_rule("release", table=str(tmp_path / "none.yaml"))["error"].startswith("table: cannot read")
    assert not list(tmp_path.iterdir())
    _file(tmp_path, '- {id: mine, class: publish, match: "args.kind == \'major\'", setting: ask_first}\n')
    mine = tools.consent_rule("release", table=str(tmp_path / "consent.yaml"), facts=FACTS)
    assert not mine["ok"] and "outrank" in mine["error"]


def out_reason():
    return "no resolved fact names the target (repo, recipient, target), so a rule would cover all of publish"


def _per_class():
    """An action of each class a rule can be drafted for, with a table that asks about it."""
    for cls in sorted(set(consent.action_classes()) - set(NOT_DRAFTED)):
        action = next(r["action"] for r in consent.default_table().classify if r["class"] == cls)
        yield action, consent.table_from({"version": 1, "classes": {cls: "ask_first"},
                                          "classify": [{"id": "x", "action": action, "class": cls}]}, base=consent.default_table())


@pytest.mark.parametrize("egress", ["hold", "HOLD", " hold ", "unsure", ["pass"], [], 1, 0, True, False])
def test_a_rule_is_drafted_only_from_a_passed_publication_check(egress):
    with pytest.raises(consent.ConsentError, match="publication check"):
        draft_rule("send_message", facts={"recipient": "alice", "egress": egress})
    for action, table in _per_class():
        with pytest.raises(consent.ConsentError, match="publication check") as caught:
            draft_rule(action, facts={**FACTS, "egress": egress}, table=table)
        assert "unsure" not in str(caught.value)


@pytest.mark.parametrize("passed", ["pass", "Pass", " pass "])
def test_a_rule_from_a_passed_check_asks_for_one(tmp_path, passed):
    for action, table in _per_class():
        assert "egress == " in draft_rule(action, facts={**FACTS, "egress": passed}, table=table)["rule"]["match"]
    draft = draft_rule("release", facts={**FACTS, "egress": passed})
    assert draft["rule"]["note"].endswith("that the publication check passes")
    (said,) = draft["leaves_open"]
    assert "allows nothing where the gate does not resolve egress" in said
    later = '- {id: mine, class: publish, match: "egress == \'hold\'", setting: "off"}\n'
    for table in (_file(tmp_path, draft["yaml"]), _file(tmp_path, draft["yaml"], later)):
        assert consent.decide("release", facts={**FACTS, "egress": "pass"}, table=table).setting == "allowed"
        assert consent.decide("release", facts={**FACTS, "egress": "hold"}, table=table).setting != "allowed"
        assert consent.decide("release", facts=FACTS, table=table).setting != "allowed"


@pytest.mark.parametrize("egress", [{}, {"egress": " "}, {"egress": None}])
def test_a_draft_without_that_fact_says_that_it_allows_what_the_check_stops(egress):
    for action, table in _per_class():
        draft = draft_rule(action, facts={**FACTS, **egress}, table=table)
        (said,) = draft["leaves_open"]
        assert "does not ask for the publication check (egress)" in said and "by itself it also allows an action the check stops" in said
        assert yaml.safe_load(draft["yaml"])[0]["note"].endswith("also one the publication check stops")  # the file says it too


def test_a_wider_rule_of_the_table_is_named(tmp_path):
    asked = {**FACTS, "egress": "pass"}
    table = _file(tmp_path, '- {id: wide, class: publish, match: "repo == \'acme/docs\'", setting: allowed}\n')
    draft = draft_rule("release", facts=asked, table=table, layers=[("away", {"publish": "ask_first"})])
    assert ["wide" in said for said in draft["leaves_open"]] == [False, True]
    for egress in ("pass", "hold"):
        with pytest.raises(consent.ConsentError, match="allowed already .*the rule .*#wide allows this action without"):
            draft_rule("release", facts={**FACTS, "egress": egress}, table=table)
    with pytest.raises(consent.ConsentError, match=r"allowed already \([^)]*\)$"):
        draft_rule("release", facts=FACTS, table=table)
    both = _file(tmp_path, '- {id: wide, class: publish, match: "repo == \'acme/docs\'", setting: allowed}\n', draft["yaml"])
    with pytest.raises(consent.ConsentError, match=r"allowed already \(.*#publish-.*\); the rule .*#wide allows"):
        draft_rule("release", facts=asked, table=both)
    checked = _file(tmp_path, draft_rule("release", facts=asked)["yaml"])
    with pytest.raises(consent.ConsentError, match=r"allowed already \([^)]*\)$"):
        draft_rule("release", facts=asked, table=checked)


def test_a_rule_revoked_by_that_day_is_not_named(tmp_path):
    table = _file(tmp_path, '- {id: wide, class: publish, match: "repo == \'acme/docs\'", setting: allowed, revoked: 2030-01-02}\n')
    layers = [("away", {"publish": "ask_first"})]
    for day, named in ((date(2030, 1, 1), True), (date(2030, 1, 3), False)):
        draft = draft_rule("release", facts={**FACTS, "egress": "pass"}, table=table, layers=layers, today=day)
        assert any("wide" in said for said in draft["leaves_open"]) is named


def test_the_setting_of_a_class_is_named_as_that():
    asked = {**FACTS, "egress": "pass"}
    with pytest.raises(consent.ConsentError, match=r"the setting of reversible \(default\) allows this action without"):
        draft_rule("open_pr", facts=asked)
    said = draft_rule("open_pr", facts=asked, layers=[("away", {"reversible": "ask_first"})])["leaves_open"]
    assert said[1].startswith("the setting of reversible (default) allows")


def test_a_deeply_nested_fact_is_refused_like_any_other():
    deep = "x"
    for _ in range(900):
        deep = [deep]
    with pytest.raises(consent.ConsentError, match="publication check"):
        draft_rule("release", facts={**FACTS, "egress": deep})


@pytest.mark.parametrize("name", [" egress", "Egress", "EGRESS", "egress ", "args.egress", "args. egress",
                                  "\uff45gress", "e\u200bgress"])
def test_a_fact_named_almost_like_that_one_is_refused(name):
    with pytest.raises(consent.ConsentError, match="almost like egress.* name it egress"):
        draft_rule("release", facts={**FACTS, name: "hold"})


def test_the_command_says_the_same(tmp_path):
    held = tools.consent_rule("release", table="default", facts={**FACTS, "egress": "hold"})
    assert not held["ok"] and "publication check" in held["error"]
    assert tools.consent_rule("release", table="default", facts=FACTS)["leaves_open"]
