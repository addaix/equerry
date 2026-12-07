"""The tools surface: file validation, the read tools on a missing desk, the team tools, the command line."""

import json
import traceback

import pytest

from equerry import tools


def test_kinds_lists_the_contract_definitions():
    assert {"Item", "Event"} <= set(tools.kinds())


def test_validate_file_checks_a_json_document_as_an_item(tmp_path):
    p = tmp_path / "item.json"
    p.write_text(json.dumps({"not": "an item"}))
    out = tools.validate_file(str(p))
    assert out["kind"] == "Item" and out["ok"] is False and out["documents"] == 1
    assert out["problems"][0]["document"] == 0


def test_validate_file_reads_every_line_of_a_jsonl_file_as_an_event(tmp_path):
    p = tmp_path / "events.jsonl"
    p.write_text('{"nope": 1}\n\n{"nope": 2}\n')
    out = tools.validate_file(str(p))
    assert out["kind"] == "Event" and out["documents"] == 2 and [x["document"] for x in out["problems"]] == [0, 1]


def test_validate_file_honours_an_explicit_kind(tmp_path):
    p = tmp_path / "x.json"
    p.write_text("{}")
    assert tools.validate_file(str(p), kind="Event")["kind"] == "Event"


def test_a_negative_limit_is_refused(tmp_path):
    with pytest.raises(ValueError, match="limit"):
        tools.list_items(rootdir=str(tmp_path), limit=-1)


def test_decision_stats_on_a_missing_desk_reports_it_and_creates_nothing(tmp_path):
    out = tools.decision_stats(rootdir=str(tmp_path / "nowhere"))
    assert out["ok"] is False and str(tmp_path) not in out["error"]
    assert list(tmp_path.iterdir()) == []


def test_decision_stats_on_an_empty_desk(tmp_path):
    (tmp_path / "events").mkdir()
    assert tools.decision_stats(rootdir=str(tmp_path))["ok"] is True


def test_get_item_reports_an_unknown_id_without_the_path(tmp_path):
    root = str(tmp_path / "desk")
    tools.submit({"dedupe_key": "k", "title": "t", "ask": "a", "why_now": "w", "raised_by": "adapter:x"}, rootdir=root)
    out = tools.get_item("itm-nope", rootdir=root)
    assert out["found"] is False and str(tmp_path) not in out["error"]


@pytest.mark.parametrize("text, fragment", [("{not json", "not JSON"), ("[1, 2]", "a JSON object")])
def test_team_log_refuses_text_that_is_not_a_json_object(tmp_path, text, fragment):
    out = tools.team_log("coverage", text, records=str(tmp_path))
    assert out["ok"] is False and fragment in out["problems"][0]
    assert list(tmp_path.iterdir()) == []


def test_team_log_writes_a_valid_line_given_as_text(tmp_path):
    line = {"id": "a", "when": "2026-12-06", "team": "legal", "ask": "q", "verdict": "covered"}
    out = tools.team_log("coverage", json.dumps(line), records=str(tmp_path))
    assert out["ok"] is True
    assert (tmp_path / "legal" / "coverage.jsonl").read_text().count("\n") == 1


def test_team_roster_of_an_empty_repository_is_empty(tmp_path):
    assert tools.team_roster(str(tmp_path)) == []


def test_the_command_line_dispatches_the_tools(capsys):
    from equerry.__main__ import main

    assert main(["kinds"]) in (0, None)
    assert "Item" in capsys.readouterr().out


def test_consent_decide_gives_the_tables_verdict():
    out = tools.consent_decide("open_pr")
    assert out == {"ok": True, "action": "open_pr", "class": "reversible", "setting": "allowed", "from": "default",
                   "rule": "open_pr", "reversibility": "two_way"}


OWN = "version: 1\nown_orgs: [acme]\n"


def test_consent_decide_takes_args_facts_and_layers_as_text_or_objects():
    kw = {"args": {"owner": "acme"}, "facts": {"owner": "acme", "visibility": "private"},
          "layers": {"letter:legal": {"reversible": "ask_first"}}}
    as_objects = tools.consent_decide("comment", **kw)
    as_text = tools.consent_decide("comment", **{k: json.dumps(v) for k, v in kw.items()})
    assert as_text == as_objects and as_text["ok"] is True


def test_the_callers_facts_decide_and_the_raisers_args_do_not(tmp_path):
    table = tmp_path / "own.yaml"
    table.write_text(OWN)
    asked = {"owner": "acme", "visibility": "private"}
    from_facts = tools.consent_decide("comment", facts=asked, table=str(table))
    from_args = tools.consent_decide("comment", args=asked, table=str(table))
    assert (from_facts["class"], from_facts["setting"]) == ("reversible", "allowed")
    assert (from_args["class"], from_args["setting"]) == ("message_person", "ask_first")  # the raiser's words never loosen


def test_a_layer_only_tightens():
    shipped = tools.consent_decide("open_pr")
    tightened = tools.consent_decide("open_pr", layers={"letter:legal": {"reversible": "ask_first"}})
    widened = tools.consent_decide("release", layers={"letter:x": {"publish": "allowed"}})
    assert shipped["setting"] == "allowed" and tightened["setting"] == "ask_first" and tightened["from"] == "letter:legal"
    assert widened["setting"] == "ask_first"


def test_consent_decide_reads_an_instances_table(tmp_path):
    table = tmp_path / "consent.yaml"
    table.write_text("version: 1\nclasses:\n  reversible: \"off\"\n")
    assert tools.consent_decide("open_pr")["setting"] == "allowed"
    assert tools.consent_decide("open_pr", table=str(table))["setting"] == "off"


@pytest.mark.parametrize("kwargs, fragment", [
    ({"args": "{bad"}, "args: not JSON"), ({"facts": "[1]"}, "facts: a JSON object"),
    ({"layers": "[1]"}, "layers: a JSON object"), ({"args": "[" * 100000}, "args: not JSON"),
    ({"layers": {"x": {"nonsense": "off"}}}, "nonsense"),
    ({"table": "/no/such/table.yaml"}, "table: cannot read")])
def test_consent_decide_refuses_bad_input_with_a_reason(kwargs, fragment):
    out = tools.consent_decide("open_pr", **kwargs)
    assert out["ok"] is False and fragment in out["error"]


def test_a_broken_table_is_refused_without_echoing_its_text(tmp_path):
    secret = tmp_path / "t.env"
    secret.write_text("KEY: sk-live-abc123: x\n")
    out = tools.consent_decide("open_pr", table=str(secret))
    assert out["ok"] is False and "sk-live" not in out["error"] and "line 1" in out["error"]
    binary = tmp_path / "b.yaml"
    binary.write_bytes(b"\xff\xfe\x00")
    assert tools.consent_decide("open_pr", table=str(binary))["error"] == "table: not UTF-8 text"
    assert tools.consent_decide("open_pr", table=str(tmp_path))["ok"] is False  # a directory


def test_the_command_prints_the_verdict(capsys):
    from equerry.__main__ import main

    assert main(["consent-decide", "open_pr", "--layers", '{"letter:legal": {"reversible": "ask_first"}}']) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] and out["setting"] == "ask_first" and out["from"] == "letter:legal"


@pytest.mark.parametrize("text", [
    "version: sk-secretVVV\n", "version: 1\nclasses: {reversible: sk-secret789}\n",
    "version: 1\nrules: [{id: r, class: sk-secretA, match: 'x == 1', setting: allowed}]\n",
    "version: 1\nclassify: [{id: c, action: a, class: sk-secretB}]\n",
    "version: 1\nrules: [{id: r, class: reversible, match: 'x == 1', setting: allowed, revoked: sk-secretC}]\n",
    "version: 1\nrules: [{id: r, class: reversible, match: 'sk-secretD', setting: allowed}]\n",
    "version: 1\nrules: [{id: r, class: reversible, match: 'x == \"sk-secretE', setting: allowed}]\n"])
def test_a_bad_table_is_refused_without_its_values(tmp_path, text):
    """The error names the field, never what the file holds there (#63)."""
    table = tmp_path / "t.yaml"
    table.write_text(text)
    out = tools.consent_decide("open_pr", table=str(table))
    assert out["ok"] is False and "sk-secret" not in out["error"]


SECRET = "sk-SECRET-123"


@pytest.mark.parametrize("item", [
    {"title": [SECRET], "ask": "a", "why_now": "w", "raised_by": "session:s"},           # wrong type
    {"title": "t", "ask": "a", "why_now": "w", "raised_by": "session:s", "state": SECRET},  # not in the enum
    {"title": "t", "ask": "a", "why_now": "w", "raised_by": "session:s", "revision": SECRET},
])
def test_a_schema_failure_never_echoes_the_value(item, tmp_path):
    from equerry import contract

    with pytest.raises(Exception) as caught:
        contract.validate(item, "Item")
    text = "".join(traceback.format_exception(caught.value))
    assert SECRET not in text and "$" in str(caught.value)
    assert all(SECRET not in line for line in contract.errors(item, "Item"))

def test_submit_with_a_bad_field_never_echoes_it(tmp_path):
    item = {"title": [SECRET], "ask": "a", "why_now": "w", "raised_by": "session:s", "dedupe_key": "d"}
    with pytest.raises(Exception) as caught:
        tools.submit(item, rootdir=str(tmp_path))
    assert type(caught.value).__name__ == "ValidationError" and SECRET not in "".join(traceback.format_exception(caught.value))


def test_the_command_line_refuses_a_repeated_key_in_an_object_argument(capsys):
    from equerry.__main__ import main

    assert main(["submit", '{"dedupe_key": "x", "dedupe_key": "y"}']) == 2
    assert "repeated key" in capsys.readouterr().err


def test_the_message_still_names_the_path_and_the_rule():
    from equerry import contract

    lines = contract.errors({"title": [SECRET], "ask": "a", "why_now": "w", "raised_by": "session:s"}, "Item")
    assert any(line.startswith("$.title: ") and "type" in line for line in lines)


def test_a_consent_condition_error_does_not_quote_the_files_names(tmp_path):
    table = tmp_path / "t.yaml"
    table.write_text("version: 1\nclassify:\n  - {id: x, action: comment, when: \"args.ZQXw == 'x'\", class: reversible}\n")
    out = tools.consent_decide("comment", table=str(table))
    assert out["ok"] is False and "ZQXw" not in out["error"] and "classify" in out["error"]


@pytest.mark.parametrize("text", ['{"a": 1, "a": 2}', '{"x": {"b": 1, "b": 2}}'])
def test_duplicate_keys_in_a_json_argument_are_refused(text, tmp_path):
    out = tools.consent_decide("open_pr", args=text)
    assert out["ok"] is False and "duplicate" in out["error"]
    line = tools.team_log("coverage", text, records=str(tmp_path))
    assert line["ok"] is False and "duplicate" in line["problems"][0]
