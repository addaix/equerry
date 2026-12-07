"""The gate in submit: routing an item's action by the consent table, and the off_by_consent refusal."""

import pytest

import equerry
from equerry.consent import Gate
from equerry.events import EventLog
from equerry.store import mk_desk
from equerry.verbs import apply, record, respond, submit

NOW = "2026-12-07T06:00:00Z"
ASK = {"title": "Rotate the CI token", "ask": "Rotate it.", "why_now": "It leaks in logs.", "raised_by": "session:ci"}


@pytest.fixture
def desk(tmp_path):
    return mk_desk(tmp_path / "desk")


def _submit(desk, action="set_secret", *, gate=None, key="k", state="submitted", **extra):
    fields = {**ASK, "dedupe_key": key, **extra}
    if action:
        fields["action_request"] = {"action": action, "args": {}}
    return submit(desk, fields, state=state, machine="m1", now=NOW, gate=gate)


def _types(events):
    return [e["type"].rsplit(".", 1)[1] for e in events]


def _answer(item, verb="accept", **extra):
    return {"item": item["id"], "verb": verb, "revision": item["revision"], "by": "principal", "surface": "tap", **extra}


def test_without_a_gate_nothing_changes(desk):
    out = _submit(desk)
    item = out["item"]
    assert item["state"] == "submitted" and "route" not in item and "consent" not in item
    assert _types(out["events"]) == ["submitted", "state_changed"]


def test_an_off_action_is_routed_shown_as_a_by_hand_request(desk):
    out = _submit(desk, gate=Gate())
    item = out["item"]
    assert equerry.is_valid(item, "Item")
    assert (item["state"], item["route"], item["action_class"], item["reversibility"]) == (
        "input-required", "shown", "secret_or_account_change", "one_way")
    assert item["consent"] == {"setting": "off", "from": "default", "rule": "set_secret"}
    assert "accept" not in item["allowed_responses"] and "edit" not in item["allowed_responses"]
    assert _types(out["events"]) == ["submitted", "state_changed", "routed", "state_changed"]
    routed, moved = out["events"][2]["data"], out["events"][3]["data"]
    assert routed["revision"] == 1 and routed["consent"]["setting"] == "off"
    assert (moved["from"], moved["to"], moved["cause"]) == ("submitted", "input-required", "gate")
    assert all(equerry.is_valid(e, "Event") for e in out["events"])


def test_an_allowed_action_keeps_its_responses_and_is_shown(desk):
    item = _submit(desk, "open_pr", gate=Gate())["item"]
    assert (item["route"], item["consent"]["setting"]) == ("shown", "allowed")  # auto needs the representative
    assert "accept" in item["allowed_responses"]


def test_the_raisers_text_never_decides_its_own_class(desk):
    item = _submit(desk, gate=Gate(), action_class="reversible", route="auto", reversibility="two_way",
                   allowed_responses=["accept", "ignore"])["item"]
    assert (item["action_class"], item["route"], item["reversibility"]) == ("secret_or_account_change", "shown", "one_way")
    assert item["allowed_responses"] == ["ignore"]


def test_an_item_with_no_action_is_not_routed(desk):
    out = _submit(desk, None, gate=Gate())
    assert out["item"]["state"] == "submitted" and "route" not in out["item"]
    assert "routed" not in _types(out["events"])


def test_layers_narrow_and_facts_come_from_the_gate(desk):
    gate = Gate(layers=lambda item: [("letter:marketing", {"reversible": "off"})])
    item = _submit(desk, "open_pr", gate=gate)["item"]
    assert item["consent"] == {"setting": "off", "from": "letter:marketing", "rule": "open_pr"}
    seen = []
    _submit(desk, "open_pr", key="k2", gate=Gate(facts=lambda item: seen.append(item["id"]) or {}))
    assert seen and seen[0].startswith("itm-")


def test_accept_and_edit_on_an_off_item_are_refused_off_by_consent(desk):
    item = _submit(desk, gate=Gate())["item"]
    for verb, extra in (("accept", {}), ("edit", {"args": {"x": 1}})):
        events = respond(desk, _answer(item, verb, **extra), machine="m1", now=NOW)["events"]
        assert _types(events) == ["refused"] and events[0]["data"]["reason"] == "off_by_consent"
    assert desk.items[item["id"]]["state"] == "input-required"
    done = respond(desk, _answer(item, "respond", text="done by hand"), machine="m1", now=NOW)["events"]
    assert "responded" in _types(done)


def test_the_refusal_holds_whatever_allowed_responses_says(desk):
    item = _submit(desk, gate=Gate())["item"]
    desk.items[item["id"]] = {**item, "allowed_responses": ["accept", "ignore"]}  # a stale or tampered list
    record(desk, _answer(item), machine="m1", now=NOW)
    [event] = apply(desk, machine="m1", now=NOW)["events"]
    assert event["data"]["reason"] == "off_by_consent"


def test_a_revision_is_routed_again_and_a_loosened_class_gets_accept_back(desk):
    first = _submit(desk, gate=Gate())["item"]
    out = _submit(desk, "open_pr", gate=Gate())
    item = out["item"]
    assert item["revision"] == 2 and item["consent"]["setting"] == "allowed"
    assert "accept" in item["allowed_responses"] and item["id"] == first["id"]
    assert _types(out["events"]) == ["revised", "routed"]
    assert out["events"][1]["data"]["revision"] == 2


def test_the_gates_class_is_not_a_raisers_change(desk):
    _submit(desk, gate=Gate())
    again = _submit(desk, gate=Gate())  # the same submission: the item carries the gate's class, the raiser's has none
    assert not again["revised"] and again["events"] == []


def test_a_table_change_reroutes_at_the_same_revision(desk):
    _submit(desk, "open_pr", gate=Gate())
    out = _submit(desk, "open_pr", gate=Gate(layers=[("host", {"reversible": "ask_first"})]))
    assert not out["revised"] and out["item"]["revision"] == 1
    assert out["item"]["consent"]["setting"] == "ask_first" and _types(out["events"]) == ["routed"]


def test_every_gated_event_is_valid_and_in_the_log(desk):
    _submit(desk, gate=Gate())
    _submit(desk, "open_pr", gate=Gate())
    log = list(EventLog(desk.rootdir / "events", machine="m1").read())
    assert all(equerry.is_valid(e, "Event") for e in log)
    kinds = _types(log)
    assert kinds.index("routed") < len(kinds) - 1 - kinds[::-1].index("state_changed")  # routed before the move


def test_a_revision_that_adds_an_action_moves_the_item_once(desk):
    _submit(desk, None, gate=Gate())  # nothing to route: stays submitted
    out = _submit(desk, "set_secret", gate=Gate())
    assert _types(out["events"]) == ["revised", "routed", "state_changed"]
    assert out["events"][2]["data"]["cause"] == "gate" and out["item"]["state"] == "input-required"


def test_the_submit_tool_takes_a_gate(tmp_path):
    from equerry import tools
    item = {**ASK, "dedupe_key": "t", "action_request": {"action": "set_secret", "args": {}}}
    root = str(tmp_path / "desk")
    assert "route" not in tools.submit(item, rootdir=root)["item"]
    out = tools.submit({**item, "dedupe_key": "t2"}, rootdir=root, gate="default")["item"]
    assert out["consent"]["setting"] == "off" and out["state"] == "input-required"
    table = tmp_path / "consent.yaml"
    table.write_text("version: 1\nclasses: {secret_or_account_change: wide-open}\n")
    with pytest.raises(ValueError, match="^table: "):
        tools.submit({**item, "dedupe_key": "t3"}, rootdir=root, gate=str(table))
    assert not (tmp_path / "desk" / "items" / "t3.json").exists()
