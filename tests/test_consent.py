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
    hit = decide("publish_page", {"target": "docs-site"}, facts={"owner": "acme"}, table=table)
    assert hit.consent() == {"setting": "allowed", "from": "consent.yaml#docs-site", "rule": "publish_page"}
    # owner unresolved: the widening rule does not apply
    assert decide("publish_page", {"target": "docs-site"}, table=table).setting == "ask_first"


def test_a_narrowing_rule_applies_when_a_value_it_reads_is_missing():
    table = _table(classify=default_table_classify(), rules=[NARROW])
    assert decide("send_message", {"recipient": "client-x"}, table=table).setting == "off"
    assert decide("send_message", {"recipient": "friend"}, table=table).setting == "ask_first"
    assert decide("send_message", {}, table=table).setting == "off"  # cannot tell who: fail closed


def test_the_most_specific_rule_wins_and_a_tie_keeps_the_stricter():
    broad = {"id": "all-docs", "class": "publish", "match": "args.target == 'docs-site'", "setting": "off"}
    tie = {**WIDEN, "id": "tie", "setting": "ask_first"}
    table = _table(classify=default_table_classify(), rules=[broad, WIDEN, tie])
    v = decide("publish_page", {"target": "docs-site"}, facts={"owner": "acme"}, table=table)
    assert v.consent()["from"] == "consent.yaml#tie"  # two comparisons beat one; ask_first beats allowed


def test_a_revoked_rule_stops_on_its_date():
    rule = {**WIDEN, "revoked": "2026-12-10"}
    table = _table(classify=default_table_classify(), rules=[rule])
    ask = dict(action="publish_page", args={"target": "docs-site"}, facts={"owner": "acme"}, table=table)
    assert decide(**ask, today=date(2026, 12, 9)).setting == "allowed"
    assert decide(**ask, today=date(2026, 12, 10)).setting == "ask_first"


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
])
def test_a_malformed_table_is_refused_at_load(data, says):
    with pytest.raises(ConsentError, match=says):
        table_from(data, source="consent.yaml", base=default_table())


def test_a_table_with_no_base_must_set_every_class():
    with pytest.raises(ConsentError, match="no setting for"):
        table_from({"version": 1, "classes": {"spend": "off"}})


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
