"""The consent table as code: the template's worked examples, failing closed, narrowing."""

from datetime import date

import pytest
import yaml

from equerry import consent
from equerry.consent import ConsentError, decide, default_table, load_table, parse, table_from
from equerry.contract import errors

OWN = default_table().replace(own_orgs=("acme",))
PRIVATE_OWN = {"owner": "acme", "visibility": "private"}


# The worked examples of docs/consent-table.md, against the default template.
@pytest.mark.parametrize("action, args, facts, cls, rule, setting", [
    ("open_pr", {}, {}, "reversible", "open_pr", "allowed"),
    ("merge_pr", {}, {"owner": "acme"}, "reversible", "merge_pr_own", "allowed"),
    ("merge_pr", {}, {"owner": "upstream"}, "merge_outside_orgs", "merge_pr", "ask_first"),
    ("release", {}, {}, "publish", "release", "ask_first"),
    ("send_message", {"recipient": "someone"}, {}, "message_person", "send_message", "ask_first"),
    ("comment", {}, PRIVATE_OWN, "reversible", "comment_own", "allowed"),
    ("comment", {}, {"owner": "acme", "visibility": "public"}, "message_person", "comment_public", "ask_first"),
    ("comment", {}, {"owner": "acme"}, "message_person", "comment_public", "ask_first"),  # visibility unresolved
    ("comment", {}, {"owner": "elsewhere", "visibility": "private"}, "message_person", "comment_outside", "ask_first"),
    ("set_secret", {}, {}, "secret_or_account_change", "set_secret", "off"),
    ("admit_primitive", {}, {}, "create_agent_primitive", "admit_primitive", "allowed"),
    ("commit", {}, {"branch": "fix-x", "default_branch": "main"}, "reversible", "commit_branch", "allowed"),
    ("read_field", {}, {"label": "green"}, "reversible", "dossier_read_open", "allowed"),
    ("read_field", {}, {"label": "red"}, "read_sensitive_field", "dossier_read", "ask_first"),
])
def test_the_worked_examples(action, args, facts, cls, rule, setting):
    v = decide(action, args, facts=facts, table=OWN)
    assert (v.action_class, v.classified_by, v.setting) == (cls, rule, setting)


def test_the_raiser_cannot_supply_a_fact():
    # The raiser says the repository is private and its own; nothing resolved it.
    v = decide("comment", {"owner": "acme", "visibility": "private"}, table=OWN)
    assert v.action_class == "message_person"
    assert decide("merge_pr", {"owner": "acme"}, table=OWN).action_class == "merge_outside_orgs"
    assert decide("read_field", {"label": "green"}, table=OWN).action_class == "read_sensitive_field"


def test_facts_are_lowercased_and_own_orgs_too():
    table = default_table().replace(own_orgs=("Acme",))
    assert decide("merge_pr", facts={"owner": "ACME"}, table=table).action_class == "reversible"


def test_a_commit_with_no_resolved_branch_is_unknown_and_asks():
    v = decide("commit", {"branch": "feature"}, table=OWN)
    assert (v.action_class, v.setting, v.reversibility) == ("unknown", "ask_first", "unknown")
    assert decide("commit", facts={"branch": "main", "default_branch": "main"}, table=OWN).action_class == "unknown"


def test_an_empty_own_orgs_makes_every_merge_outside():
    assert decide("merge_pr", facts={"owner": "acme"}).action_class == "merge_outside_orgs"


def test_an_unknown_action_fails_closed():
    v = decide("drop_database")
    assert v.consent() == {"setting": "ask_first", "from": "default"}


def _table(**extra):
    data = {"version": 1, "own_orgs": ["acme"], **extra}
    return table_from(data, source="consent.yaml", base=default_table())


def test_a_file_cites_itself_only_for_what_it_sets():
    table = _table(classes={"create_agent_primitive": "ask_first"})
    assert decide("admit_primitive", table=table).consent() == {"setting": "ask_first", "from": "consent.yaml", "rule": "admit_primitive"}
    assert decide("release", table=table).consent()["from"] == "default"


WIDEN = {"id": "docs-site", "class": "publish", "match": "args.target == 'docs-site' and args.owner in own_orgs", "setting": "allowed"}
NARROW = {"id": "no-client", "class": "message_person", "match": "args.recipient == 'client-x'", "setting": "off"}


def test_a_widening_rule_needs_every_value_it_reads():
    table = _table(classify=default_table_classify(), rules=[WIDEN])
    hit = decide("publish_page", facts={"target": "docs-site", "owner": "acme"}, table=table)
    assert hit.consent() == {"setting": "allowed", "from": "consent.yaml#docs-site", "rule": "publish_page"}
    # owner unresolved: the widening rule does not apply
    assert decide("publish_page", facts={"target": "docs-site"}, table=table).setting == "ask_first"
    # the raiser saying so is not a fact
    assert decide("publish_page", {"target": "docs-site", "owner": "acme"}, table=table).setting == "ask_first"


def test_a_narrowing_rule_applies_when_a_value_it_reads_is_missing():
    table = _table(classify=default_table_classify(), rules=[NARROW])
    assert decide("send_message", facts={"recipient": "client-x"}, table=table).setting == "off"
    assert decide("send_message", facts={"recipient": " Client-X "}, table=table).setting == "off"  # case and spaces
    assert decide("send_message", facts={"recipient": "friend"}, table=table).setting == "ask_first"
    assert decide("send_message", {"recipient": "friend"}, table=table).setting == "off"  # the raiser's word: unresolved


def test_the_most_specific_rule_wins_and_a_tie_keeps_the_stricter():
    broad = {"id": "all-docs", "class": "publish", "match": "args.target == 'docs-site'", "setting": "off"}
    tie = {**WIDEN, "id": "tie", "setting": "ask_first"}
    table = _table(classify=default_table_classify(), rules=[broad, WIDEN, tie])
    v = decide("publish_page", facts={"target": "docs-site", "owner": "acme"}, table=table)
    assert v.consent()["from"] == "consent.yaml#tie"  # two comparisons beat one; ask_first beats allowed


def test_a_revoked_rule_stops_on_its_date():
    rule = {**WIDEN, "revoked": "2026-12-10"}
    table = _table(classify=default_table_classify(), rules=[rule])
    ask = dict(action="publish_page", facts={"target": "docs-site", "owner": "acme"}, table=table)
    assert decide(**ask, today=date(2026, 12, 9)).setting == "allowed"
    assert decide(**ask, today=date(2026, 12, 10)).setting == "ask_first"


def test_a_classification_it_cannot_decide_falls_to_the_strictest_rule():
    # visibility resolved, owner not: never the own-repository class
    assert decide("comment", facts={"visibility": "private"}, table=OWN).action_class == "message_person"
    assert decide("comment", facts={"visibility": "private", "owner": None}, table=OWN).action_class == "message_person"
    # with no unconditioned rule, unknown
    assert decide("commit", facts={"default_branch": "main"}, table=OWN).action_class == "unknown"


def test_a_rule_at_the_default_setting_still_applies_on_a_missing_value():
    secret = {"id": "secret-repo", "class": "publish", "setting": "ask_first",
              "match": "args.target == 'docs-site' and args.owner in own_orgs and args.repo == 'acme/secret'"}
    table = _table(classify=default_table_classify(), rules=[WIDEN, secret])
    v = decide("publish_page", facts={"target": "docs-site", "owner": "acme"}, table=table)  # repo unresolved
    assert v.setting == "ask_first" and v.consent()["from"] == "consent.yaml#secret-repo"


def test_a_widening_rule_or_a_when_may_read_only_facts():
    raiser = {**WIDEN, "match": "args.kind == 'safe'"}
    with pytest.raises(ConsentError, match="reads args.kind"):
        _table(classify=default_table_classify(), rules=[raiser])
    with pytest.raises(ConsentError, match="reads args.kind"):
        _table(classify=[{"id": "x", "action": "rm", "class": "reversible", "when": "args.kind == 'safe'"}])
    # narrowing on what the raiser says is fine: it can only make things stricter
    _table(classify=default_table_classify(), rules=[{**NARROW, "match": "args.subject == 'x'"}])
    # a file adds facts and never removes the default ones
    table = _table(facts=["kind"], classify=[{"id": "x", "action": "rm", "class": "reversible", "when": "args.kind == 'safe'"}])
    assert "owner" in table.facts and "kind" in table.facts


def test_literals_compare_without_case():
    rule = {"id": "client", "class": "reversible", "match": "args.repo == 'Acme/Client'", "setting": "ask_first"}
    table = _table(classify=default_table_classify(), rules=[rule])
    assert decide("open_pr", facts={"repo": "acme/client"}, table=table).setting == "ask_first"


def test_an_or_counts_its_least_specific_branch():
    assert parse("args.a == 'x' or args.a == 'x'").specificity == 1
    assert parse("args.a == 'x' and args.b == 'y' or args.c == 'z'").specificity == 1


def test_a_revoked_datetime_is_refused_in_a_live_table_and_read_as_its_day_in_a_latched_one():
    from datetime import datetime
    from equerry.consent import table_from
    rule = {**WIDEN, "revoked": datetime(2026, 12, 10, 10, 0)}
    with pytest.raises(ConsentError, match="not a date"):
        _table(classify=default_table_classify(), rules=[rule])
    table = table_from({"version": 1, "own_orgs": ["acme"], "rules": [rule]}, base=default_table(), latched=True)
    assert decide("publish_page", facts={"target": "docs-site", "owner": "acme"}, table=table, today=date(2026, 12, 11)).setting == "ask_first"


def test_the_default_table_cannot_be_changed_in_place():
    with pytest.raises(TypeError):
        default_table().classes["spend"] = "allowed"
    with pytest.raises(TypeError):
        default_table().classify[0]["class"] = "reversible"
    with pytest.raises(ConsentError):
        default_table().replace(own_orgs="acme")


def test_a_layer_with_a_misspelt_class_or_no_setting_is_refused():
    with pytest.raises(ConsentError, match="not a class"):
        decide("release", layers=[("letter:x", {"publsh": "off"})])
    with pytest.raises(ConsentError):
        decide("release", layers=[("letter:x", {"publish": None})])


def test_a_duplicate_key_in_a_table_file_is_refused(tmp_path):
    path = tmp_path / "consent.yaml"
    path.write_text("version: 1\nclasses:\n  spend: allowed\n  spend: \"off\"\n")
    with pytest.raises(ConsentError, match="twice"):
        load_table(path)


def test_an_unhashable_value_is_unknown_not_an_error():
    assert parse("args.a in ['x']")({"args": {"a": ["x"]}}) is None  # a list is not one of the names
    assert parse("args.a == 'x'")({"args": {"a": ["x"]}}) is None
    assert consent._compare("in", {"x": 1}, frozenset({"x"})) is None  # a mapping is not one of the names


def test_routed_data_never_auto_routes_what_is_not_allowed():
    with pytest.raises(ConsentError):
        consent.routed_data(decide("set_secret"), route="auto", revision=1)
    with pytest.raises(ConsentError):
        consent.strictest([])


def test_a_letter_only_narrows_and_is_cited_only_when_it_tightened():
    letter = ("letter:marketing", {"publish": "off", "reversible": "allowed", "spend": "allowed"})
    assert decide("release", layers=[letter]).consent()["from"] == "letter:marketing"
    assert decide("pay", layers=[letter]).consent() == {"setting": "ask_first", "from": "default", "rule": "pay"}
    assert decide("release", layers=[("letter:x", {"publish": False})]).setting == "off"  # a bare off in a letter
    with pytest.raises(ConsentError):
        decide("release", layers=[("letter:x", {"publish": "maybe"})])


def test_options_route_by_the_strictest():
    verdicts = [decide("open_pr"), decide("release"), decide("set_secret")]
    assert consent.strictest(verdicts).action_class == "secret_or_account_change"


def test_routed_data_is_valid_against_the_contract():
    v = decide("open_pr")
    data = consent.routed_data(v, route=consent.route(v, risk="low", coverage="adjacent"), revision=1, risk="low", coverage="adjacent")
    assert data["route"] == "auto"
    assert errors(data, "RoutedData") == []
    off = decide("set_secret")
    assert errors(consent.routed_data(off, route=consent.route(off), revision=2), "RoutedData") == []


@pytest.mark.parametrize("text, value", [
    ("args.a == 'x'", True),
    ("args.a != 'x'", False),
    ("args.a in ['x', 'y']", True),
    ("args.a not in ['x', 'y']", False),
    ("args.n == 3", True),
    ("args.gone == 'x'", None),
    ("args.gone != 'x'", None),
    ("args.gone == 'x' and args.a == 'z'", False),
    ("args.gone == 'x' or args.a == 'x'", True),
    ("args.gone == 'x' or args.a == 'z'", None),
    ("args.a in args.s", None),  # a string is not a set: no substring match
    ("args.a in own_orgs", False),
])
def test_conditions_are_three_valued(text, value):
    ns = {"args": {"a": "x", "n": 3, "s": "xyz"}, "own_orgs": ("acme",)}
    assert parse(text)(ns) is value


@pytest.mark.parametrize("text", [
    "args.a = 'x'", "args.a", "not args.a == 'x'", "args.a == 'x' and", "args.a in [args.b]",
    "args.a == 'x' 'y'", "__import__('os')", "args.a == 'x' or",
])
def test_a_malformed_condition_is_refused(text):
    with pytest.raises(ConsentError):
        parse(text)


@pytest.mark.parametrize("data, says", [
    ({"version": 2}, "version"),
    ({"version": 1, "classes": {"spend": False}}, "quotes"),
    ({"version": 1, "classes": {"spending": "off"}}, "not a class"),
    ({"version": 1, "classes": {"spend": "sometimes"}}, "not a setting"),
    ({"version": 1, "classify": [{"id": "a", "action": "x"}]}, "needs id, action and class"),
    ({"version": 1, "classify": [{"id": "a", "action": "x", "class": "spend"}, {"id": "a", "action": "y", "class": "spend"}]}, "twice"),
    ({"version": 1, "rules": [{"id": "r", "class": "spend", "match": "args.a ==", "setting": "allowed"}]}, "ends too soon"),
    ({"version": 1, "rules": [{"id": "r", "class": "spend", "match": "args.a == 'x'", "setting": "allowed", "revoked": "soon"}]}, "not a date"),
    ({"version": 1, "own_orgs": "acme"}, "own_orgs"),
    ({"version": 1, "classes": ["spend"]}, "classes: a mapping"),
    ({"version": 1, "facts": ["args"]}, "cannot be a fact"),
])
def test_a_malformed_table_is_refused_at_load(data, says):
    with pytest.raises(ConsentError, match=says):
        table_from(data, source="consent.yaml", base=default_table())


def test_a_table_with_no_base_must_set_every_class():
    with pytest.raises(ConsentError, match="no setting for"):
        table_from({"version": 1, "classes": {"spend": "off"}})
    every = {c: "ask_first" for c in consent.action_classes()}
    with pytest.raises(ConsentError, match="facts"):
        table_from({"version": 1, "classes": every})


def test_the_default_matches_the_contract_and_the_template(tmp_path):
    table = default_table()
    assert set(table.classes) == set(consent.action_classes())
    assert table.classes["secret_or_account_change"] == "off" and table.classes["unknown"] == "ask_first"
    copy = tmp_path / "consent.yaml"
    copy.write_text(consent.SOURCE_TABLE.read_text())
    assert load_table(copy).classes == table.classes


def default_table_classify():
    """The template's classify rules, as YAML data (so a test table can add rules to them)."""
    return yaml.safe_load(consent.SOURCE_TABLE.read_text())["classify"]


def test_the_packaged_copy_is_read_when_present(monkeypatch, tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "consent.yaml").write_text(consent.SOURCE_TABLE.read_text().replace("create_agent_primitive: allowed", "create_agent_primitive: ask_first"))
    monkeypatch.setattr(consent, "files", lambda _pkg: tmp_path)
    assert yaml.safe_load(consent._default_text())["classes"]["create_agent_primitive"] == "ask_first"


# Second review round: not knowing, or what the raiser says, never loosens a verdict.
CLIENT = {"id": "client", "class": "reversible", "match": "args.repo == 'acme/shared'", "setting": "ask_first"}


def test_an_undecided_exception_cannot_outrank_a_stricter_rule():
    docs = {"id": "docs", "class": "reversible", "match": "args.repo == 'acme/shared' and args.branch == 'docs'", "setting": "allowed"}
    table = _table(classify=default_table_classify(), rules=[CLIENT, docs])
    assert decide("open_pr", facts={"repo": "acme/shared"}, table=table).setting == "ask_first"  # branch unknown
    assert decide("open_pr", facts={"repo": "acme/shared", "branch": "main"}, table=table).setting == "ask_first"
    assert decide("open_pr", facts={"repo": "acme/shared", "branch": "docs"}, table=table).setting == "allowed"


def test_a_rule_over_the_raisers_words_only_tightens():
    docs = {"id": "docs", "class": "reversible", "match": "args.repo == 'acme/shared' and args.path == 'docs/'", "setting": "allowed"}
    table = _table(classify=default_table_classify(), rules=[CLIENT, docs])  # loads: allowed is the class default
    for args in ({"path": "docs/"}, {}):
        assert decide("open_pr", args, facts={"repo": "acme/shared"}, table=table).setting == "ask_first"


def test_an_undecided_classification_takes_the_strictest_candidate():
    rules = [{"id": "own", "action": "x", "class": "reversible", "when": "args.owner in own_orgs"},
             {"id": "red", "action": "x", "class": "secret_or_account_change", "when": "args.label == 'red'"},
             {"id": "rest", "action": "x", "class": "publish"}]
    table = _table(classify=rules)
    v = decide("x", facts={"label": "red"}, table=table)  # owner unknown: own, red and rest are all possible
    assert (v.setting, v.classified_by) == ("off", "red")
    assert decide("x", facts={"label": "red", "owner": "acme"}, table=table).setting == "allowed"
    assert decide("x", table=_table(classify=rules[:2])).setting == "off"  # own and red both undecided: red could apply


@pytest.mark.parametrize("classify, says", [
    ([], "empty"),
    ([{"id": "a", "action": "x", "class": "publish"}, {"id": "b", "action": "x", "class": "reversible"}], "could never apply"),
])
def test_a_classification_that_hides_rules_is_refused(classify, says):
    with pytest.raises(ConsentError, match=says):
        _table(classify=classify)


def test_invisible_and_compatibility_characters_do_not_dodge_a_rule():
    rule = {"id": "secrets", "class": "message_person", "match": "args.recipient == 'client-x'", "setting": "off"}
    table = _table(classify=default_table_classify(), rules=[rule])
    for who in ("client-x\u200b", "ｃｌｉｅｎｔ-ｘ", ["client-x"]):
        assert decide("send_message", facts={"recipient": who}, table=table).setting == "off"


def test_only_owners_change_without_a_file_and_odd_inputs_are_consent_errors(tmp_path):
    with pytest.raises(TypeError):
        default_table().replace(classes={})
    path = tmp_path / "consent.yaml"
    path.write_text("version: 1\nbase: &b {spend: allowed}\nclasses: {<<: *b}\n")
    with pytest.raises(ConsentError):
        load_table(path)
    with pytest.raises(ConsentError):
        decide("release", layers={"letter:x": {"publish": "off"}})
    from datetime import datetime
    assert decide("open_pr", today=datetime(2026, 12, 6, 9)).setting == "allowed"


@pytest.mark.parametrize("blank", ["", "  ", "\t\n", "​"])
def test_a_blank_fact_never_widens(blank):
    verdict = decide("commit", facts={"branch": blank, "default_branch": "main"}, table=default_table())
    assert verdict.setting == "ask_first"


def test_a_blank_owner_name_is_refused():
    with pytest.raises(ConsentError, match="blank owner"):
        default_table().replace(own_orgs=("",))
    with pytest.raises(ConsentError, match="blank owner"):
        default_table().replace(own_orgs=("acme", "  "))


@pytest.mark.parametrize("risk, coverage", [("high", "none"), ("high", "direct"), ("low", "none"), (None, None)])
def test_routed_data_refuses_an_auto_route_the_rule_would_not_give(risk, coverage):
    with pytest.raises(ConsentError, match="not routed auto"):
        consent.routed_data(decide("open_pr"), route="auto", revision=1, risk=risk, coverage=coverage)


def test_routed_data_accepts_the_auto_route_the_rule_gives():
    data = consent.routed_data(decide("open_pr"), route="auto", revision=1, risk="low", coverage="direct")
    assert data["route"] == "auto"
