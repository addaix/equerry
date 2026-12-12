"""An older equerry sharing the state folder never erases what a newer one latched, and a latch key this version does
not know is refused; a team whose letter cannot be read is shown with the reason (#101)."""

import json

import pytest

from equerry import consent, tools
from equerry.consent import GATE_FILE, GateError, desk_gate, gate_latch_path

ASK = {"title": "Post the launch note", "ask": "Publish it.", "why_now": "Launch day.", "raised_by": "session:mk"}
PUBLISH = {"action_request": {"action": "publish_page", "args": {}}}


def _item(key, *, teams=()):
    return {**ASK, "dedupe_key": key, "labels": [f"team:{t}" for t in teams],
            "action_request": {"action": "publish_page", "args": {}}}


def _letter(root, team, front):
    folder = root / "teams" / team
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "engagement.md").write_text(f"---\n{front}---\n# The {team} team's letter\n")


def _gate(root, **data):
    (root / GATE_FILE).write_text(json.dumps({"table": "default", **data}))


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    path = tmp_path / "desk"
    (path / "items").mkdir(parents=True)
    _letter(path, "marketing", 'consent: {publish: "off"}\n')
    _gate(path, teams="teams", layers={"host": {"message_person": "off"}})
    return path


def _rewritten_by_an_older_equerry(root, *dropped):
    """What an equerry from before ``dropped`` were added does on a take-over: rewrite the latch without them."""
    latch = gate_latch_path(root)
    held = json.loads(latch.read_text())
    latch.write_text(json.dumps({k: v for k, v in held.items() if k not in dropped}))


def _loosen_the_letter(root):
    _letter(root, "marketing", "team: marketing\n")


def _consent(root, item):
    return tools.submit(item, rootdir=str(root))["item"]["consent"]


def test_letters_survive_an_equerry_from_before_letters(root):
    desk_gate(root)
    _rewritten_by_an_older_equerry(root, "letters")
    _loosen_the_letter(root)
    c = _consent(root, _item("a", teams=["marketing"]))
    assert (c["setting"], c["from"]) == ("off", "letter:marketing")


def test_layers_survive_an_equerry_from_before_layers(root):
    desk_gate(root)
    _rewritten_by_an_older_equerry(root, "letters", "layers")
    held = consent._held_latch(gate_latch_path(root))  # what this version reads, before any gate is read again
    assert {"name": "host", "data": {"message_person": "off"}} in held["layers"]
    assert {"team": "marketing", "data": {"publish": "off"}} in held["letters"]


def test_a_read_puts_back_what_an_older_equerry_dropped(root):
    desk_gate(root)
    _rewritten_by_an_older_equerry(root, "letters", "layers")
    _loosen_the_letter(root)
    desk_gate(root)
    held = json.loads(gate_latch_path(root).read_text())
    assert {"team": "marketing", "data": {"publish": "off"}} in held["letters"]  # readers from #100 on see it again


def test_an_upgraded_latch_gets_its_sibling_on_the_next_read(root):
    desk_gate(root)
    more = gate_latch_path(root).with_name(gate_latch_path(root).stem + ".more.json")
    more.unlink()  # a latch written before the sibling existed
    desk_gate(root)
    assert json.loads(more.read_text())["letters"][0]["team"] == "marketing"


@pytest.mark.parametrize("sibling", [False, True])
def test_a_key_this_version_does_not_know_is_refused(root, sibling):
    desk_gate(root)
    latch = gate_latch_path(root)
    path = latch.with_name(latch.stem + ".more.json") if sibling else latch
    held = json.loads(path.read_text())
    path.write_text(json.dumps({**held, "quorum": [{"team": "marketing"}]}))
    with pytest.raises(GateError, match="newer equerry"):
        desk_gate(root)


def test_a_damaged_sibling_fails_closed_and_names_itself(root):
    desk_gate(root)
    latch = gate_latch_path(root)
    latch.with_name(latch.stem + ".more.json").write_text("{not json")
    with pytest.raises(GateError, match=r"more\.json"):
        desk_gate(root)


def test_removing_the_latch_still_resets_it(root):
    desk_gate(root)
    _loosen_the_letter(root)
    _gate(root, teams="teams")  # the host layer dropped too
    gate_latch_path(root).unlink()  # this version reads no sibling without its latch (the reset says remove both)
    gate = desk_gate(root)
    assert gate.verdict(PUBLISH).setting == "ask_first" and not gate.held_layers
    assert _consent(root, _item("b", teams=["marketing"]))["setting"] == "ask_first"


def test_an_unreadable_letter_keeps_its_reason_without_the_letters_text(root):
    (root / "teams" / "marketing" / "engagement.md").write_text("---\nconsent: {publish: 'off'}\nsecret words\n")
    gate = desk_gate(root)
    assert "never closed" in gate.unreadable["marketing"]
    out = tools.gate_check(rootdir=str(root))
    assert out["ok"] and out["gate"] and out["teams"] == []
    assert out["unreadable"] == {"marketing": gate.unreadable["marketing"]}
    assert "secret" not in json.dumps(out)


def test_gate_check_without_a_gate_and_without_a_desk(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    assert tools.gate_check(rootdir=str(tmp_path / "none"))["ok"] is False
    (tmp_path / "desk" / "items").mkdir(parents=True)
    assert tools.gate_check(rootdir=str(tmp_path / "desk")) == {"ok": True, "gate": False}


def test_gate_check_names_the_fault_of_a_broken_gate(root):
    (root / GATE_FILE).write_text("{")
    out = tools.gate_check(rootdir=str(root))
    assert out["ok"] is False and "not JSON" in out["error"]
