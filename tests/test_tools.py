"""The tools surface: file validation, the read tools on a missing desk, the team tools, the command line."""

import json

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
