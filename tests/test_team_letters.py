"""A team's engagement letter narrows the items raised under its label (#60): read through the desk's gate.json."""

import json

import pytest

from equerry import tools
from equerry.consent import GATE_FILE, ConsentError, Gate, desk_gate

ASK = {"title": "Post the launch note", "ask": "Publish it.", "why_now": "Launch day.", "raised_by": "session:mk"}


def _item(key="k", *, teams=(), action="publish_page"):
    return {**ASK, "dedupe_key": key, "labels": [f"team:{t}" for t in teams],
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


@pytest.mark.parametrize("front", [
    "consent: [publish]\n", 'consent: {no_such_class: "off"}\n', "consent: {publish: wide-open}\n",
    "consent: {publish: [\n",
])
def test_a_broken_letter_stops_the_gate_naming_the_team(root, front):
    _letter(root, "marketing", front)
    with pytest.raises(ConsentError, match="team marketing") as err:
        desk_gate(root)
    assert "wide-open" not in str(err.value) and "no_such_class" not in str(err.value)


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
    '---\nteam: marketing\n---\nconsent: {publish: "off"}\n',  # after it
])
def test_a_narrowing_the_gate_cannot_see_stops_it(root, text):
    (root / "teams" / "marketing" / "engagement.md").write_text(text)
    with pytest.raises(ConsentError, match="team marketing"):
        desk_gate(root)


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


def test_a_team_folder_that_cannot_be_read_stops_the_gate_naming_the_team(root):
    folder = root / "teams" / "marketing"
    folder.chmod(0)
    try:
        with pytest.raises(ConsentError, match="team marketing") as err:
            desk_gate(root)
        assert str(root) not in str(err.value)
    finally:
        folder.chmod(0o755)
