"""The team logs take only valid lines, and the register is read from the files."""

import json

import pytest

from equerry import teams, tools

ASK = {"id": "legal-20261206-0900", "when": "2026-12-06T09:00", "team": "legal", "ask": "a question", "verdict": "covered"}


def test_a_valid_coverage_line_is_appended_and_a_later_outcome_shares_its_id(tmp_path):
    assert teams.log_line("coverage", ASK, records=str(tmp_path))["ok"]
    out = {"id": ASK["id"], "when": "2026-12-07T09:00", "outcome": "accepted"}
    assert teams.log_line("coverage", out, team="legal", records=str(tmp_path))["ok"]
    lines = (tmp_path / "legal" / "coverage.jsonl").read_text().splitlines()
    assert [json.loads(x)["id"] for x in lines] == [ASK["id"]] * 2


@pytest.mark.parametrize("line, expect", [
    ({**ASK, "verdict": "fine"}, "verdict"),
    ({**ASK, "verdict": ""}, "verdict"),
    ({**ASK, "team": "../etc"}, "team"),
    ({"id": "x", "when": "w"}, "required property"),
    ({"id": "x", "when": "w", "outcome": "maybe"}, "outcome"),
])
def test_an_invalid_line_writes_nothing(tmp_path, line, expect):
    out = teams.log_line("coverage", line, team=line.get("team") or "legal", records=str(tmp_path))
    assert not out["ok"] and any(expect in p for p in out["problems"])
    assert not list(tmp_path.rglob("*.jsonl"))


def test_growth_lines_need_a_known_kind_and_a_primitive(tmp_path):
    ok = {"when": "2026-12-06", "team": "legal", "kind": "train", "primitive": "legal/x", "status": "admitted", "class": "mechanic"}
    assert teams.log_line("growth", ok, records=str(tmp_path))["ok"]
    for bad in ({"kind": "party"}, {"kind": "admitted"}, {"status": "active"}, {"class": "fleet"}):
        assert not teams.log_line("growth", {**ok, **bad}, records=str(tmp_path))["ok"]
    assert teams.log_line("growth", {**ok, "kind": "tools"}, records=str(tmp_path))["ok"]
    assert not teams.log_line("nope", ok, records=str(tmp_path))["ok"]


def test_the_records_root_comes_from_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv(teams.RECORDS_ENV, str(tmp_path))
    assert teams.log_line("coverage", ASK)["written"].startswith(str(tmp_path))


def test_the_roster_is_read_from_frontmatter(tmp_path):
    (tmp_path / ".claude/agents").mkdir(parents=True)
    (tmp_path / ".claude/skills/equerry-legal").mkdir(parents=True)
    (tmp_path / ".claude/agents/legal-lead.md").write_text("---\nname: legal-lead\nmetadata: {equerry: {team: legal, class: mechanic, version: '1', status: active}}\n---\nbody")
    (tmp_path / ".claude/skills/equerry-legal/SKILL.md").write_text("---\nname: equerry-legal\nmetadata: {equerry: {team: legal, class: mechanic}}\n---\n")
    (tmp_path / ".claude/skills/other").mkdir()
    (tmp_path / ".claude/skills/other/SKILL.md").write_text("---\nname: other\n---\n")
    rows = tools.team_roster(str(tmp_path))
    assert [(r["id"], r["kind"]) for r in rows] == [("legal/legal-lead", "subagent"), ("legal/equerry-legal", "skill")]
    assert tools.team_roster(str(tmp_path), team="finance") == []


def test_the_real_register_has_every_lead():
    from pathlib import Path

    rows = teams.roster(str(Path(__file__).resolve().parent.parent))
    assert {"legal/legal-lead", "finance/finance-lead"} <= {r["id"] for r in rows}


def test_the_tool_takes_the_line_as_json_text(tmp_path):
    out = tools.team_log("coverage", json.dumps(ASK), records=str(tmp_path))
    assert out["ok"] and tools.team_log("coverage", "{oops", records=str(tmp_path))["ok"] is False


@pytest.mark.parametrize("line, expect", [
    ({"id": "x", "when": "w", "verdict": "bogus", "note": "n"}, "was unexpected"),
    ({"id": "x", "when": "w", "foo": 1, "note": "n"}, "was unexpected"),
    ({"id": "x", "when": "w", "team": "finance", "note": "n"}, "the argument and the line's own team differ"),
    ({"id": "x", "when": "w", "note": float("nan")}, "not JSON"),
])
def test_the_follow_up_rule_the_team_argument_and_nan_are_refused(tmp_path, line, expect):
    out = teams.log_line("coverage", line, team="legal", records=str(tmp_path))
    assert out["ok"] is False and out["problems"] == [expect] or any(expect in p for p in out["problems"])
    assert not list(tmp_path.rglob("*.jsonl"))


def test_a_long_line_is_written_whole(tmp_path):
    line = {**ASK, "knowledge": "x" * 20000}
    teams.log_line("coverage", line, records=str(tmp_path))
    (written,) = (tmp_path / "legal" / "coverage.jsonl").read_text().splitlines()
    assert json.loads(written) == line


def test_a_team_all_primitive_is_in_every_teams_roster(tmp_path):
    (tmp_path / ".claude/agents").mkdir(parents=True)
    (tmp_path / ".claude/agents/navigator.md").write_text("---\r\nname: navigator\r\nmetadata: {equerry: {team: all}}\r\n---\r\n")
    assert [r["id"] for r in teams.roster(str(tmp_path), team="legal")] == ["all/navigator"]


@pytest.mark.parametrize("team", ["legal\n", "legal\r", "legal\r\n", "Legal", "", "-legal"])
def test_a_team_id_is_whole_or_refused(tmp_path, team):
    out = teams.log_line("coverage", {"id": "a", "when": "x", "outcome": "accepted"}, team=team, records=str(tmp_path))
    assert out["ok"] is False
    assert list(tmp_path.iterdir()) == []


def test_the_vocabularies_are_the_schemas_and_the_line_shapes_are_contract_definitions():
    from equerry import contract

    defs = contract.schema()["$defs"]
    assert teams.VERDICTS == tuple(defs["TeamVerdict"]["enum"]) and teams.GROWTH_KINDS == tuple(defs["GrowthKind"]["enum"])
    assert {"CoverageLine", "OutcomeLine", "GrowthLine"} <= set(contract.kinds())
    assert contract.is_valid(ASK, "CoverageLine") and not contract.is_valid({**ASK, "verdict": "fine"}, "CoverageLine")
    assert contract.is_valid({"id": "a", "when": "w", "note": "n"}, "OutcomeLine")
    assert not contract.is_valid({"id": "a", "when": "w"}, "OutcomeLine")
    assert not contract.is_valid({"when": "w", "team": "legal", "kind": "party", "primitive": "p"}, "GrowthLine")


EXAM = {"when": "2026-12-14T16:20", "team": "legal", "subject": "legal/contract-register", "exam": "teams/legal/evals/contract-register.json",
        "kind": "value-added", "status": "run", "pass": 9, "total": 10}


def test_an_exam_line_is_appended_with_its_other_facts(tmp_path):
    line = {**EXAM, "subject_version": "2", "model": "some-model", "trials": 3, "baseline": {"pass": 6, "total": 10, "arm": "without"},
            "graders": ["model-blind"], "cases_by": "checker", "run_by": "session", "cost": {"agent_calls": 60}}
    answer = teams.log_line("exams", line, records=str(tmp_path))
    assert answer == {"ok": True, "written": str(tmp_path / "legal" / "exams.jsonl")}
    assert json.loads((tmp_path / "legal" / "exams.jsonl").read_text()) == line


@pytest.mark.parametrize("line, expect", [
    ({**EXAM, "kind": "vibes"}, "kind"),
    ({k: v for k, v in EXAM.items() if k != "subject"}, "subject"),
    ({k: v for k, v in EXAM.items() if k != "status"}, "status"),
    ({**EXAM, "pass": -1}, "pass"),
    ({**EXAM, "pass": "9"}, "pass"),
    ({**EXAM, "pass": 11}, "pass: more than total"),
    ({k: v for k, v in EXAM.items() if k != "total"}, "they come together"),
    ({k: v for k, v in EXAM.items() if k not in ("pass", "total")}, "a run carries pass and total, or a rate"),
    ({**EXAM, "status": "written"}, "carry no pass, total or rate"),
    ({**EXAM, "rate": "high"}, "rate"),
    ({**EXAM, "rate": 1.4}, "rate"),
    ({**EXAM, "trials": 0}, "trials"),
    ({**EXAM, "graders": ["vibes"]}, "graders"),
    ({**EXAM, "subject_version": 2}, "subject_version"),
    ({**EXAM, "when": "yesterday"}, "when"),
    ({**EXAM, "baseline": {"pass": 7, "total": 5}}, "$.baseline.pass: more than total"),
    ({**EXAM, "baseline": {"pass": 7}}, "$.baseline.pass, $.baseline.total: they come together"),
])
def test_a_bad_exam_line_writes_nothing(tmp_path, line, expect):
    answer = teams.log_line("exams", line, records=str(tmp_path))
    assert not answer["ok"] and any(expect in p for p in answer["problems"]), answer
    assert not (tmp_path / "legal").exists()


def test_cases_written_and_not_run_and_a_result_known_only_as_a_rate_are_exam_lines(tmp_path):
    bare = {k: v for k, v in EXAM.items() if k not in ("pass", "total")}
    not_run = {**bare, "kind": "trigger", "status": "written", "cases_by": "checker"}
    rated = {**bare, "status": "run", "rate": 0.8, "trials": 5}
    imported = {**bare, "status": "imported", "rate": 0.6, "baseline": {"rate": 0.4, "arm": "without"}, "source": "an earlier run"}
    dated_only = {**bare, "status": "imported", "note": "a date only"}
    for line in (not_run, rated, imported, dated_only):
        assert teams.log_line("exams", line, records=str(tmp_path)) == {"ok": True, "written": str(tmp_path / "legal" / "exams.jsonl")}
    assert set(teams.EXAM_KINDS) == {"static", "trigger", "value-added", "capability", "regression", "nuance", "reference-use"}


def _roster(root, team, rows):
    folder = root / "teams" / team
    folder.mkdir(parents=True)
    entry = "- {{id: {team}/{name}, kind: skill, class: {cls}, version: '{version}', status: {status}, evals: {evals}}}\n"
    (folder / "roster.yaml").write_text("".join(entry.format(team=team, name=n, version=v, status=st, evals=ev, cls=c) for n, v, st, ev, c in rows))


def test_the_exam_standing_of_rostered_primitives_is_read_from_the_logs(tmp_path):
    root, records = tmp_path / "instance", tmp_path / "records"
    cases = "teams/legal/evals/x.json"
    _roster(root, "legal", [("examined", "2", "active", cases, "instance"), ("moved-on", "3", "active", cases, "instance"),
                            ("cases-only", "1", "active", cases, "instance"), ("untouched", "1", "active", cases, "instance"),
                            ("borrowed-tool", "1", "active", "none", "fleet"), ("gone", "1", "retired", cases, "instance")])
    _roster(root, "finance", [("rates", "1", "active", "none", "instance")])
    (root / "teams" / "broken").mkdir()
    (root / "teams" / "broken" / "roster.yaml").write_text("- id: [unclosed\n")
    bare = {k: v for k, v in EXAM.items() if k not in ("pass", "total", "subject")}
    for line in [{**EXAM, "subject": "legal/examined", "subject_version": "2", "model": "model-a"},
                 {**EXAM, "subject": "legal/moved-on", "subject_version": "2", "model": "model-b", "when": "2026-11-01T09:00"},
                 {**bare, "subject": "legal/cases-only", "status": "written"},
                 {**EXAM, "subject": "legal/gone"},
                 {**EXAM, "team": "finance", "subject": "legal/examined", "kind": "static", "pass": 1, "total": 1, "when": "2026-12-15T08:00"},
                 {**EXAM, "team": "other", "subject": "a-skill-on-no-roster"}]:
        assert teams.log_line("exams", line, records=str(records))["ok"]
    out = tools.team_exams(str(root), records=str(records), model="model-a")
    assert [row["id"] for row in out["subjects"]] == ["finance/rates", "legal/examined", "legal/moved-on", "legal/cases-only", "legal/untouched", "legal/borrowed-tool"]
    assert out["no_cases"] == ["finance/rates", "legal/borrowed-tool"]  # nothing is owed before there are cases
    assert out["never"] == ["legal/untouched"] and out["written"] == ["legal/cases-only"]
    assert out["old_version"] == ["legal/moved-on"] and out["other_model"] == ["legal/moved-on"]
    assert out["unlisted"] == ["a-skill-on-no-roster"]  # a retired entry's lines are not "on no roster"
    assert out["problems"] == ["teams/broken/roster.yaml: not a readable list of entries"]
    examined = next(row for row in out["subjects"] if row["id"] == "legal/examined")
    # a later static check, logged by another team, neither hides the value-added result nor counts as a run on a model
    assert set(examined["last"]) == {"value-added", "static"} and examined["lines"] == 2
    assert examined["last"]["value-added"] == {"when": "2026-12-14T16:20", "status": "run", "pass": 9, "total": 10, "model": "model-a", "subject_version": "2"}
    assert tools.team_exams(str(root), records=str(records), model="model-b")["other_model"] == ["legal/examined"]
    assert tools.team_exams(str(root), records=str(records))["other_model"] == []  # no model named: no claim about models
    one = tools.team_exams(str(root), team="legal", records=str(records))
    assert [row["id"] for row in one["subjects"]][0] == "legal/examined" and one["unlisted"] == []  # legal's own log names only rostered subjects
    assert tools.team_exams(str(root), team="other", records=str(records))["unlisted"] == ["a-skill-on-no-roster"]
