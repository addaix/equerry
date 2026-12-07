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


def _attempt(desk, item, by="session:dev", **kw):
    return attempt(desk, item["id"], by=by, machine="m1", now=kw.pop("now", NOW), **kw)


def test_an_accepted_routed_action_is_handed_out_once(desk):
    item = _say(desk, _item(desk))
    assert may_act(item) == (True, "")
    out = _attempt(desk, item)
    assert out["ok"] and out["action"] == {"action": "open_pr", "args": {}} and out["events"] == []
    assert not _attempt(desk, item)["ok"]  # handed out once: the same actor asking again is refused too
    other = _attempt(desk, item, by="session:other")
    assert not other["ok"] and "handed out" in other["reason"]


@pytest.mark.parametrize("verb, extra", [("respond", {"text": "do it yourself"}), ("later", {}), ("ignore", {})])
def test_only_accept_or_edit_hand_over_the_action(desk, verb, extra):
    item = _say(desk, _item(desk), verb, **extra)
    ok, reason = may_act(item)
    assert not ok and reason
    assert not _attempt(desk, item)["ok"]


def test_an_off_item_answered_by_hand_is_never_performed(desk):
    item = _say(desk, _item(desk, "set_secret"), "respond", text="done by hand")
    assert item["state"] == "working"
    out = _attempt(desk, item)
    assert not out["ok"] and out["action"] is None
    [event] = out["events"]
    assert event["type"] == "equerry.item.refused" and event["data"]["reason"] == "not_allowed"  # respond hands over nothing
    assert equerry.is_valid(event, "Event")
    assert event in list(EventLog(desk.rootdir / "events", machine="m1").read())


@pytest.mark.parametrize("consent", [None, [], "x", {"setting": "Off"}, {"setting": "off"}])
def test_an_off_or_unreadable_verdict_is_refused_by_consent(desk, consent):
    item = _say(desk, _item(desk))
    forced = {**item, "consent": consent}  # written by an old or broken writer
    desk.items[item["id"]] = forced
    out = _attempt(desk, forced)
    assert not out["ok"] and out["events"][0]["data"]["reason"] == "off_by_consent"


def test_a_verdict_for_another_action_does_not_count(desk):
    item = _say(desk, _item(desk))
    swapped = {**item, "action_request": {"action": "merge_pr", "args": {}}}
    ok, reason = may_act(swapped)
    assert not ok and "changed" in reason


def test_an_item_the_gate_never_routed_is_judged_now(desk):
    secret = _say(desk, _item(desk, "set_secret", gate=None, key="s"))
    assert secret["state"] == "working" and "consent" not in secret
    out = _attempt(desk, secret)
    assert not out["ok"] and out["events"][0]["data"]["reason"] == "off_by_consent"
    plain = _say(desk, _item(desk, gate=None, key="p"))
    assert _attempt(desk, plain)["ok"]


def test_an_edit_hands_out_its_own_args_and_they_are_judged(desk):
    item = _item(desk, key="e")
    respond(desk, {"item": item["id"], "verb": "edit", "revision": 1, "by": "principal", "surface": "tap",
                   "args": {"title": "better"}}, machine="m1", now=NOW, gate=Gate())
    out = _attempt(desk, desk.items[item["id"]])
    assert out["ok"] and out["action"] == {"action": "open_pr", "args": {"title": "better"}}
    gate = Gate(facts=lambda it: {"visibility": (it["action_request"].get("args") or {}).get("visibility", "private")},
                layers=[("letter:marketing", {"publish": "off"})])
    page = _item(desk, "publish_page", gate=None, key="pg")  # never routed: the edit is applied unchecked
    respond(desk, {"item": page["id"], "verb": "edit", "revision": 1, "by": "principal", "surface": "tap",
                   "args": {"visibility": "public"}}, machine="m1", now=NOW)
    refused = _attempt(desk, desk.items[page["id"]], gate=gate)
    assert not refused["ok"] and "edited args" in refused["reason"]


def test_a_real_revision_after_the_answer_takes_the_action_back(desk):
    item = _say(desk, _item(desk))
    submit(desk, {**ASK, "dedupe_key": "k", "action_request": {"action": "open_pr", "args": {"draft": True}}},
           state="input-required", machine="m1", now=NOW, gate=Gate())
    assert not _attempt(desk, item)["ok"]


def test_every_refused_attempt_is_seen_and_a_missing_id_is_not_logged_verbatim(desk):
    item = _say(desk, _item(desk, "set_secret"), "respond", text="by hand")
    _attempt(desk, item, now="2026-12-07T06:00:00Z")
    _attempt(desk, item, now="2026-12-07T09:00:00Z")
    log = [e for e in EventLog(desk.rootdir / "events", machine="m1").read() if e["type"].endswith("refused")]
    assert len([e for e in log if e["subject"] == item["id"]]) == 2
    out = attempt(desk, "my password is hunter2", by="session:dev", machine="m1", now=NOW)
    assert "hunter2" not in out["events"][0]["subject"] and out["events"][0]["data"]["reason"] == "not_allowed"
    with pytest.raises(ValueError):
        attempt(desk, item["id"], by="x" * 500)


def test_the_attempt_tool_and_its_exit_code(tmp_path):
    from equerry import tools
    from equerry.__main__ import REFUSED_EXIT, main
    root = str(tmp_path / "desk")
    assert tools.attempt("itm-none", by="session:dev", rootdir=root) == {"ok": False, "reason": "no such item", "action": None, "before": []}
    with pytest.raises(ValueError):
        tools.attempt("itm-none", by="", rootdir=root)
    assert tools.attempt in tools.TOOLS
    assert main(["attempt", "itm-none", "session:dev", "--rootdir", root]) == REFUSED_EXIT
    assert main(["kinds"]) == 0
