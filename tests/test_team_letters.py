"""A team's engagement letter narrows the items raised under its label (#60): read through the desk's gate.json."""

import json
from pathlib import Path

import pytest

from equerry import tools
from equerry.consent import GATE_FILE, ConsentError, Gate, desk_gate

ASK = {"title": "Post the launch note", "ask": "Publish it.", "why_now": "Launch day.", "raised_by": "session:mk"}


def _item(key="k", *, teams=(), action="publish_page", labels=None):
    return {**ASK, "dedupe_key": key, "labels": labels if labels is not None else [f"team:{t}" for t in teams],
            "action_request": {"action": action, "args": {}}}


def _letter(root, team, front):
    folder = root / "teams" / team
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "engagement.md").write_text(f"---\n{front}---\n# The {team} team's letter\n")


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    path = tmp_path / "desk"
    path.mkdir()
    _letter(path, "marketing", 'consent: {publish: "off"}\n')
    _letter(path, "legal", "team: legal\n")  # a letter with no consent map: a team, no narrowing
    (path / GATE_FILE).write_text(json.dumps({"table": "default", "teams": "teams"}))
    return path


def _consent(root, item):
    return tools.submit(item, rootdir=str(root))["item"]["consent"]


def test_a_letter_narrows_its_teams_items_and_is_cited(root):
    c = _consent(root, _item(teams=["marketing"]))
    assert (c["setting"], c["from"]) == ("off", "letter:marketing")


def test_an_item_of_another_team_or_of_none_is_not_narrowed(root):
    assert _consent(root, _item("a"))["setting"] == "ask_first"
    assert _consent(root, _item("b", teams=["legal"]))["setting"] == "ask_first"


def test_a_label_naming_no_letter_is_refused(root):
    with pytest.raises((ValueError, ConsentError), match="no engagement letter for team sales"):
        tools.submit(_item(teams=["sales"]), rootdir=str(root))


def test_a_letter_never_widens(root):
    _letter(root, "ops", 'consent: {secret_or_account_change: "allowed", publish: allowed}\n')
    assert _consent(root, _item("s", teams=["ops"], action="set_secret"))["setting"] == "off"
    assert _consent(root, _item("p", teams=["ops"]))["setting"] == "ask_first"


def test_a_letter_once_read_keeps_narrowing_when_the_gate_or_the_letter_drops_it(root):
    desk_gate(root)
    _letter(root, "marketing", "team: marketing\n")  # the letter loosened
    assert _consent(root, _item("a", teams=["marketing"]))["setting"] == "off"
    (root / GATE_FILE).write_text(json.dumps({"table": "default"}))  # the gate drops its teams folder
    assert _consent(root, _item("b", teams=["marketing"]))["setting"] == "off"


def _held_by_a_broken_letter(root):
    """A broken letter judges its own team's items off, cited as unreadable, and leaves the desk running."""
    c = _consent(root, _item("m", teams=["marketing"], action="open_pr"))
    assert (c["setting"], c["from"]) == ("off", "letter:marketing:unreadable")
    assert _consent(root, _item("n"))["setting"] == "ask_first"
    assert _consent(root, _item("l", teams=["legal"]))["setting"] == "ask_first"


@pytest.mark.parametrize("front", [
    "consent: [publish]\n", 'consent: {no_such_class: "off"}\n', "consent: {publish: wide-open}\n",
    "consent: {publish: [\n", 'Consent: {publish: "off"}\n', '"consent ": {publish: "off"}\n',
    'meta:\n  consent: {publish: "off"}\n',
])
def test_a_broken_letter_holds_its_team_without_stopping_the_desk(root, front):
    _letter(root, "marketing", front)
    _held_by_a_broken_letter(root)


def test_a_missing_teams_folder_stops_the_gate(root):
    (root / GATE_FILE).write_text(json.dumps({"table": "default", "teams": "nowhere"}))
    with pytest.raises(ConsentError, match="teams folder"):
        desk_gate(root)


def test_a_bare_off_in_a_letter_is_the_strictest_reading(root):
    _letter(root, "marketing", "consent: {publish: off}\n")
    assert _consent(root, _item(teams=["marketing"]))["setting"] == "off"


def test_a_folder_without_a_letter_or_with_an_odd_name_is_not_a_team(root):
    (root / "teams" / "drafts").mkdir()
    _letter(root, "Bad Name", 'consent: {publish: "off"}\n')
    gate = desk_gate(root)
    assert set(gate.letters) == {"marketing", "legal"}


def test_a_gate_with_no_letters_ignores_team_labels():
    assert Gate().letter_layers(_item(teams=["anyone"])) == []


def test_a_resubmission_never_sheds_its_team_label(root):
    first = tools.submit(_item(teams=["marketing"]), rootdir=str(root))["item"]
    assert first["consent"]["setting"] == "off"
    again = tools.submit(_item(), rootdir=str(root))["item"]  # the same item, the label left off
    assert again["consent"]["setting"] == "off" and "team:marketing" in again["labels"]
    bare = _item()
    bare.pop("labels")
    assert tools.submit(bare, rootdir=str(root))["item"]["consent"]["setting"] == "off"


@pytest.mark.parametrize("text", [
    '--- \nconsent: {publish: "off"}\n---\n',
    '\n---\nconsent: {publish: "off"}\n---\n',
    '---\nconsent: {publish: "off"}\n...\n',
    '---\r\nconsent: {publish: "off"}\r\n---',
    '﻿---\nconsent: {publish: "off"}\n---\n',
])
def test_every_fence_a_reader_sees_is_read(root, text):
    (root / "teams" / "marketing" / "engagement.md").write_text(text)
    assert _consent(root, _item(teams=["marketing"]))["setting"] == "off"


@pytest.mark.parametrize("text", [
    '---\nconsent: {publish: "off"}\n',  # never closed
    '---\n- consent: {publish: "off"}\n---\n',  # not a mapping
    '# Marketing\nconsent: {publish: "off"}\n',  # outside any frontmatter
    '---\nteam: marketing\n---\nCONSENT: {publish: "off"}\n',  # after it, in any case
])
def test_a_narrowing_the_gate_cannot_see_holds_its_team(root, text):
    (root / "teams" / "marketing" / "engagement.md").write_text(text)
    _held_by_a_broken_letter(root)


def test_the_shipped_letter_template_reads(root):
    template = Path(__file__).parent.parent / ".claude/skills/equerry-team/templates/engagement.md"
    _letter(root, "ops", "")
    (root / "teams" / "ops" / "engagement.md").write_text(template.read_text())
    assert "ops" in desk_gate(root).letters


def test_a_team_whose_letter_went_away_after_routing_holds_its_items(root):
    _letter(root, "ops", "team: ops\n")
    desk_gate(root)
    (root / "teams" / "ops" / "engagement.md").unlink()
    assert desk_gate(root).verdict(_item(teams=["ops"])).setting == "ask_first"  # a team once read stays known
    (root / GATE_FILE).write_text(json.dumps({"table": "default", "teams": "teams"}))
    gate = desk_gate(root)
    assert gate.verdict(_item(teams=["never-read"])).setting == "off"  # unknown after the fact: held, not a crash


def test_labels_given_before_the_desk_read_letters_are_held_not_crashed(root):
    (root / GATE_FILE).write_text(json.dumps({"table": "default"}))
    item = tools.submit(_item("o", teams=["sales"]), rootdir=str(root))["item"]
    (root / GATE_FILE).write_text(json.dumps({"table": "default", "teams": "teams"}))
    assert desk_gate(root).verdict(item).setting == "off"


def test_a_team_folder_that_cannot_be_read_holds_its_team(root):
    folder = root / "teams" / "marketing"
    folder.chmod(0)
    try:
        _held_by_a_broken_letter(root)
    finally:
        folder.chmod(0o755)


def test_the_latch_keeps_one_strictest_map_per_team(root):
    from equerry.consent import gate_latch_path

    for setting in ("off", "ask_first", "allowed"):
        _letter(root, "legal", f'consent: {{publish: "{setting}", spend: "off"}}\n')
        desk_gate(root)
    held = json.loads(gate_latch_path(root).read_text())["letters"]
    assert held == [{"team": "legal", "data": {"publish": "off", "spend": "off"}},
                    {"team": "marketing", "data": {"publish": "off"}}]


def test_an_unknown_or_malformed_team_is_cited_without_the_raisers_text(root):
    gate = desk_gate(root)
    assert gate.verdict(_item(teams=["sales"])).consent()["from"] == "letter:sales:missing"
    assert gate.verdict(_item(labels=["team:Not A Team!"])).consent()["from"] == "letter:?"


def test_case_variants_of_a_team_label_are_kept_once(root):
    tools.submit(_item("v", labels=["Team:marketing"]), rootdir=str(root))
    again = tools.submit(_item("v", labels=["team:marketing"]), rootdir=str(root))["item"]
    assert sum(x.lower() == "team:marketing" for x in again["labels"]) == 1


def test_prose_about_consent_in_the_body_is_not_a_consent_line(root):
    (root / "teams" / "marketing" / "engagement.md").write_text(
        '---\nconsent: {publish: "off"}\n---\nConsent: the principal is asked before anything goes out.\n')
    c = _consent(root, _item(teams=["marketing"]))
    assert (c["setting"], c["from"]) == ("off", "letter:marketing")
    assert "marketing" not in desk_gate(root).unreadable


def test_a_consent_key_with_its_map_not_indented_holds_its_team(root):
    _letter(root, "marketing", 'consent:\npublish: "off"\n')
    _held_by_a_broken_letter(root)


@pytest.mark.parametrize("labels", [5, True, "team:marketing"])
def test_labels_that_are_not_a_list_are_reported_by_validation(root, labels):
    from jsonschema.exceptions import ValidationError

    with pytest.raises(ValidationError, match="labels"):
        tools.submit(_item(labels=labels), rootdir=str(root))
