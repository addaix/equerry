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
    assert {k: item["consent"][k] for k in ("setting", "from", "rule", "action")} == {
        "setting": "off", "from": "default", "rule": "set_secret", "action": "set_secret"}
    assert len(item["consent"]["args_sha256"]) == 32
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
    assert (item["consent"]["setting"], item["consent"]["from"]) == ("off", "letter:marketing")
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


def test_the_submit_tool_never_lets_the_caller_choose_or_write_the_verdict(tmp_path):
    from equerry import tools
    item = {**ASK, "dedupe_key": "t", "action_request": {"action": "set_secret", "args": {}},
            "consent": {"setting": "allowed", "from": "default"}}
    with pytest.raises(TypeError):
        tools.submit(item, rootdir=str(tmp_path / "desk"), gate="")
    out = tools.submit(item, rootdir=str(tmp_path / "desk"))["item"]
    assert "consent" not in out  # a raiser's verdict is dropped


def _gated_then_ungated(desk, **ungated):
    first = _submit(desk, gate=Gate())["item"]
    again = _submit(desk, ungated.pop("action", "set_secret"), **ungated)
    return first, again


def test_an_ungated_resubmission_cannot_widen_a_routed_item(desk):
    first, again = _gated_then_ungated(desk, consent={"setting": "allowed", "from": "default"},
                                       allowed_responses=["accept", "ignore"], action_class="reversible")
    item = again["item"]
    assert not again["revised"] and again["events"] == [] and item == first  # nothing to change, nothing logged
    events = respond(desk, _answer(item), machine="m1", now=NOW)["events"]
    assert events[0]["data"]["reason"] == "off_by_consent"


def test_an_action_swapped_without_the_gate_is_refused_until_routed_again(desk):
    allowed = _submit(desk, "open_pr", gate=Gate())["item"]
    swapped = _submit(desk, "set_secret")["item"]  # an ungated revision
    assert swapped["revision"] == 2 and swapped["consent"]["action"] == "open_pr"
    for verb in ("accept", "edit"):
        [event] = respond(desk, _answer(swapped, verb), machine="m1", now=NOW)["events"]
        assert event["data"]["reason"] == "off_by_consent" and "changed" in event["data"]["detail"]
    assert allowed["id"] == swapped["id"]
    rerouted = _submit(desk, "set_secret", gate=Gate())  # the same fields, now through the gate
    assert rerouted["item"]["consent"]["action"] == "set_secret" and rerouted["item"]["consent"]["setting"] == "off"


def test_changed_args_break_the_binding(desk):
    _submit(desk, "open_pr", gate=Gate())
    item = _submit(desk, None, action_request={"action": "open_pr", "args": {"repo": "other"}})["item"]
    [event] = respond(desk, _answer(item), machine="m1", now=NOW)["events"]
    assert event["data"]["reason"] == "off_by_consent"


def test_an_edit_is_routed_again_by_the_desks_gate(desk):
    gate = Gate(facts=lambda item: {"visibility": (item["action_request"].get("args") or {}).get("visibility", "private")},
                layers=[("letter:marketing", {"publish": "off"})])
    item = _submit(desk, "publish_page", gate=gate, key="p")["item"]
    edit = _answer(item, "edit", args={"visibility": "public"})
    [refused] = respond(desk, edit, machine="m1", now=NOW)["events"]  # no gate at apply: never unchecked
    assert refused["data"]["reason"] == "off_by_consent" and "gate" in refused["data"]["detail"]
    [regated] = respond(desk, _answer(item, "edit", args={"visibility": "public", "slug": "a"}), machine="m1", now=NOW,
                        gate=gate)["events"]
    assert regated["data"]["reason"] == "off_by_consent" and "publish" in regated["data"]["detail"]
    plain = _submit(desk, "open_pr", gate=Gate(), key="o")["item"]
    ok = respond(desk, _answer(plain, "edit", args={"title": "x"}), machine="m1", now=NOW, gate=Gate())["events"]
    assert "responded" in _types(ok)


def test_a_reroute_back_to_an_earlier_verdict_is_logged_again(desk):
    _submit(desk, "open_pr", gate=Gate())
    _submit(desk, "open_pr", gate=Gate(layers=[("host", {"reversible": "off"})]))
    back = _submit(desk, "open_pr", gate=Gate())
    assert _types(back["events"]) == ["routed"]
    log = list(EventLog(desk.rootdir / "events", machine="m1").read())
    assert [e["data"]["consent"]["setting"] for e in log if e["type"].endswith("routed")] == ["allowed", "off", "allowed"]


def test_a_gate_leaves_an_unroutable_items_responses_alone(desk):
    _submit(desk, None, gate=Gate(), allowed_responses=["respond", "ignore"])
    again = _submit(desk, None, gate=Gate())
    assert again["item"]["allowed_responses"] == ["respond", "ignore"] and again["events"] == []


def test_the_facts_are_read_once_and_routed_comes_before_any_move(desk):
    calls = []
    out = _submit(desk, gate=Gate(facts=lambda item: calls.append(1) or {}), state="input-required")
    assert len(calls) == 1
    assert _types(out["events"]) == ["submitted", "state_changed", "routed", "state_changed"]
    assert out["events"][1]["data"]["to"] == "submitted" and out["events"][3]["data"]["cause"] == "gate"


def test_a_gate_that_fails_writes_nothing(desk):
    def boom(item):
        raise RuntimeError("forge down")
    with pytest.raises(RuntimeError):
        _submit(desk, gate=Gate(facts=boom))
    assert list(desk.items) == [] and list(EventLog(desk.rootdir / "events", machine="m1").read()) == []


def test_an_item_resubmitted_without_its_action_can_be_accepted(desk):
    """An ask-only resubmission leaves nothing to perform, so the old verdict no longer
    binds anything (#63); an off verdict still refuses accept."""
    _submit(desk, "open_pr", gate=Gate())
    item = _submit(desk, None)["item"]
    assert item.get("action_request") is None and "consent" in item
    events = respond(desk, _answer(item), machine="m1", now=NOW)["events"]
    assert "refused" not in _types(events)
    _submit(desk, key="off", gate=Gate())
    off = _submit(desk, None, key="off")["item"]
    [event] = respond(desk, _answer(off), machine="m1", now=NOW)["events"]
    assert event["data"]["reason"] == "off_by_consent"


def _options(*actions):
    """A decision whose options each name an action (``None``: a plain option, with no action)."""
    options = [f"plain {i}" if a is None else {"id": f"o{i}", "label": f"Option {i}", "action_request": {"action": a, "args": {}}}
               for i, a in enumerate(actions)]
    return {"question": "Which one?", "options": options}


def test_an_item_is_routed_by_its_strictest_option(desk):
    item = _submit(desk, "open_pr", gate=Gate(), decision=_options(None, "open_pr", "set_secret"))["item"]
    assert equerry.is_valid(item, "Item")
    assert (item["consent"]["setting"], item["action_class"]) == ("off", "secret_or_account_change")
    assert item["consent"]["action"] == "open_pr"  # bound to the item's own action, the one an agent performs
    assert "accept" not in item["allowed_responses"]
    [event] = respond(desk, _answer(item), machine="m1", now=NOW, gate=Gate())["events"]
    assert event["data"]["reason"] == "off_by_consent"


def test_options_with_actions_route_an_item_that_has_none_of_its_own(desk):
    out = _submit(desk, None, gate=Gate(), decision=_options("set_secret"))
    item = out["item"]
    assert equerry.is_valid(item, "Item") and "routed" in _types(out["events"])
    assert (item["state"], item["consent"]["setting"]) == ("input-required", "off")
    assert "action" not in item["consent"] and "accept" not in item["allowed_responses"]
    plain = _submit(desk, None, gate=Gate(), key="plain", decision=_options(None, None))
    assert "route" not in plain["item"] and "routed" not in _types(plain["events"])


def test_a_looser_option_never_widens_the_items_own_action(desk):
    item = _submit(desk, "set_secret", gate=Gate(), decision=_options("open_pr"))["item"]
    assert item["consent"]["setting"] == "off" and item["action_class"] == "secret_or_account_change"


def test_an_options_class_is_the_gates_not_the_raisers(desk):
    decision = _options("set_secret")
    decision["options"][0].update(action_class="reversible", reversibility="two_way")
    item = _submit(desk, None, gate=Gate(), decision=decision)["item"]
    assert (item["consent"]["setting"], item["action_class"], item["reversibility"]) == (
        "off", "secret_or_account_change", "one_way")


def test_a_revision_adding_an_option_with_an_action_is_routed_again(desk):
    first = _submit(desk, "open_pr", gate=Gate())["item"]
    assert first["consent"]["setting"] == "allowed"
    again = _submit(desk, "open_pr", gate=Gate(), decision=_options("set_secret"))["item"]
    assert again["revision"] == first["revision"] + 1 and again["consent"]["setting"] == "off"


def test_attempt_judges_the_options_too(desk):
    from equerry.consent import act_refusal

    item = {"state": "working", "revision": 1, "action_request": {"action": "open_pr", "args": {}},
            "last_response": {"type": "accept", "revision": 1}, "decision": _options("set_secret")}
    assert act_refusal(item)[0] == "off_by_consent"
    assert act_refusal({**item, "decision": _options("open_pr")}) is None


def test_each_action_is_judged_with_the_facts_about_its_own_target(desk):
    asked = []

    def facts(item):
        asked.append(item["action_request"]["action"])
        return {"visibility": "public"} if item["action_request"]["action"] == "comment" else {}

    decision = _options("comment")
    decision["options"][0]["action_request"]["args"] = {"repo": "someone/else"}
    _submit(desk, "open_pr", gate=Gate(facts=facts), decision=decision)
    assert asked == ["open_pr", "comment"]  # once each, every option with its own target
