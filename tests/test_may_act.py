"""The check before acting: an acting session asks the desk whether it may perform an item's action."""

import pytest

import equerry
from equerry.consent import Gate, may_act
from equerry.events import EventLog
from equerry.store import mk_desk
from equerry.verbs import attempt, respond, submit

NOW = "2026-12-07T06:00:00Z"
ASK = {"title": "Open the PR", "ask": "Open it.", "why_now": "Tests pass.", "raised_by": "session:dev"}


@pytest.fixture
def desk(tmp_path):
    return mk_desk(tmp_path / "desk")


def _item(desk, action="open_pr", *, gate=Gate(), key="k", **extra):
    fields = {**ASK, "dedupe_key": key, "action_request": {"action": action, "args": {}}, **extra}
    return submit(desk, fields, state="input-required", machine="m1", now=NOW, gate=gate)["item"]


def _say(desk, item, verb="accept", **extra):
    respond(desk, {"item": item["id"], "verb": verb, "revision": item["revision"], "by": "principal",
                   "surface": "tap", **extra}, machine="m1", now=NOW)
    return desk.items[item["id"]]


def test_an_accepted_routed_action_may_be_performed(desk):
    item = _say(desk, _item(desk))
    assert may_act(item) == (True, "")
    out = attempt(desk, item["id"], by="session:dev", machine="m1", now=NOW)
    assert out["ok"] and out["events"] == []


@pytest.mark.parametrize("verb, extra", [("respond", {"text": "do it yourself"}), ("later", {}), ("ignore", {})])
def test_only_accept_or_edit_hand_over_the_action(desk, verb, extra):
    item = _say(desk, _item(desk), verb, **extra)
    ok, reason = may_act(item)
    assert not ok and reason


def test_an_off_item_answered_by_hand_is_never_performed(desk):
    item = _say(desk, _item(desk, "set_secret"), "respond", text="done by hand")
    assert item["state"] == "working"
    out = attempt(desk, item["id"], by="session:dev", machine="m1", now=NOW)
    assert not out["ok"]
    [event] = out["events"]
    assert event["type"] == "equerry.item.refused" and event["data"]["reason"] == "not_allowed"  # respond hands over nothing
    assert equerry.is_valid(event, "Event")
    assert event in list(EventLog(desk.rootdir / "events", machine="m1").read())


def test_an_off_item_marked_accepted_anyway_is_refused_by_consent(desk):
    item = _say(desk, _item(desk, "set_secret"), "respond", text="by hand")
    forced = {**item, "last_response": {**item["last_response"], "type": "accept"}}  # written by an old or broken writer
    desk.items[item["id"]] = forced
    out = attempt(desk, item["id"], by="session:dev", machine="m1", now=NOW)
    assert not out["ok"] and out["events"][0]["data"]["reason"] == "off_by_consent"


def test_a_verdict_for_another_action_does_not_count(desk):
    item = _say(desk, _item(desk))
    swapped = {**item, "action_request": {"action": "merge_pr", "args": {}}}
    ok, reason = may_act(swapped)
    assert not ok and "changed" in reason


def test_an_unrouted_item_is_allowed_unless_a_verdict_is_required(desk):
    item = _say(desk, _item(desk, gate=None))
    assert may_act(item) == (True, "")
    ok, reason = may_act(item, require_routed=True)
    assert not ok and "routed" in reason


def test_a_stale_answer_does_not_count(desk):
    item = _say(desk, _item(desk))
    assert not may_act({**item, "revision": item["revision"] + 1})[0]


def test_attempting_a_missing_item_is_refused_and_repeats_are_logged_once(desk):
    out = attempt(desk, "itm-none", by="session:dev", machine="m1", now=NOW)
    assert not out["ok"] and out["events"][0]["data"]["reason"] == "not_allowed"
    item = _say(desk, _item(desk, "set_secret"), "respond", text="by hand")
    attempt(desk, item["id"], by="session:dev", machine="m1", now=NOW)
    attempt(desk, item["id"], by="session:dev", machine="m1", now=NOW)
    log = [e for e in EventLog(desk.rootdir / "events", machine="m1").read() if e["type"].endswith("refused")]
    assert len([e for e in log if e["subject"] == item["id"]]) == 1


def test_the_attempt_tool(tmp_path):
    from equerry import tools
    root = str(tmp_path / "desk")
    assert tools.attempt("itm-none", by="session:dev", rootdir=root) == {"ok": False, "reason": "no such item"}
    with pytest.raises(ValueError):
        tools.attempt("itm-none", by="", rootdir=root)
    assert tools.attempt in tools.TOOLS
