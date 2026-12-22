"""The gate in submit: routing an item's action by the consent table, and the off_by_consent refusal."""

import pytest

import equerry
from equerry import tools
from equerry.consent import Gate, action_classes
from equerry.events import EventLog
from equerry.store import mk_desk
from equerry.verbs import apply, attempt, record, respond, submit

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


def _option(action, **args):
    return {"id": f"o-{action}", "label": action, "action_request": {"action": action, "args": args}}


def test_an_option_changed_without_the_gate_is_refused_until_routed_again(desk):
    from equerry.consent import act_refusal, decide

    host = Gate(layers=[("host", {decide("comment").action_class: "off"})])
    routed = _submit(desk, "open_pr", gate=host, decision={"question": "?", "options": [_option("open_pr")]})["item"]
    assert routed["consent"]["setting"] == "allowed" and len(routed["consent"]["options_sha256"]) == 32
    added = {"question": "?", "options": [_option("open_pr"), _option("comment", repo="a/b")]}
    revised = _submit(desk, "open_pr", decision=added)["item"]  # an ungated revision keeps the old verdict
    assert revised["revision"] == routed["revision"] + 1 and revised["consent"] == routed["consent"]
    for verb in ("accept", "edit"):
        [event] = respond(desk, _answer(revised, verb), machine="m1", now=NOW)["events"]
        assert event["data"]["reason"] == "off_by_consent" and "option" in event["data"]["detail"]
    working = {**revised, "state": "working", "last_response": {"type": "accept", "revision": revised["revision"]}}
    assert act_refusal(working) == ("off_by_consent", "an option's action changed since the gate routed it")
    removed = _submit(desk, "open_pr", decision={"question": "?", "options": ["plain"]})["item"]
    [event] = respond(desk, _answer(removed), machine="m1", now=NOW)["events"]
    assert event["data"]["reason"] == "off_by_consent"  # removing one changes the binding too
    again = _submit(desk, "open_pr", gate=host, decision=added)["item"]
    assert again["consent"]["setting"] == "off"


def test_an_item_whose_options_name_no_action_is_bound_as_before(desk):
    item = _submit(desk, "open_pr", gate=Gate(), decision=_options(None, None))["item"]
    assert "options_sha256" not in item["consent"]
    assert "responded" in _types(respond(desk, _answer(item), machine="m1", now=NOW)["events"])


def test_each_option_is_judged_by_its_own_facts_not_the_first_actions(desk):
    def facts(item):
        return {"visibility": (item["action_request"].get("args") or {}).get("visibility", "private")}

    gate = Gate(facts=facts, layers=[("host", {"publish": "off"})])
    own = {"question": "?", "options": [_option("publish_page")]}  # private, like the item's own: allowed
    assert _submit(desk, "publish_page", gate=gate, key="a", decision=own)["item"]["consent"]["setting"] == "allowed"
    public = {"question": "?", "options": [_option("publish_page", visibility="public")]}
    assert _submit(desk, "publish_page", gate=gate, key="b", decision=public)["item"]["consent"]["setting"] == "off"


def test_the_facts_for_every_option_are_warmed_before_the_lock(desk):
    asked = []

    def facts(item):
        asked.append(item["action_request"]["action"])
        return {}

    facts.warmable = True
    _submit(desk, "open_pr", gate=Gate(facts=facts), decision={"question": "?", "options": [_option("comment")]})
    assert asked == ["open_pr", "comment", "open_pr", "comment"]  # warmed, then read again inside the lock


def test_an_edit_is_judged_with_the_options_by_the_gate_at_apply(desk):
    from equerry.consent import decide

    item = _submit(desk, "open_pr", gate=Gate(), decision={"question": "?", "options": [_option("comment", repo="a/b")]})["item"]
    assert item["consent"]["setting"] == "ask_first"
    narrowed = Gate(layers=[("host", {decide("comment").action_class: "off"})])  # narrowed after routing
    [event] = respond(desk, _answer(item, "edit", args={"title": "x"}), machine="m1", now=NOW, gate=narrowed)["events"]
    assert event["data"]["reason"] == "off_by_consent"


def test_static_facts_are_the_items_own_targets_never_an_options(desk):
    from equerry.consent import default_table

    table = default_table().replace(own_orgs=("me",))
    mine = {"owner": "me", "visibility": "private", "repo": "me/x"}
    own = {"action_request": {"action": "comment", "args": {"repo": "me/x"}}}
    assert Gate(table=table, facts=mine).verdict(own).setting == "allowed"  # the facts are the item's own target's
    option = {"question": "?", "options": [_option("comment", repo="victim/public")]}
    for item in ({**own, "decision": option}, {"decision": option}):
        assert Gate(table=table, facts=mine).verdict(item).setting == Gate(table=table).verdict(item).setting != "allowed"


def test_an_item_whose_only_actions_are_its_options_is_accepted_by_naming_one(desk):
    item = _submit(desk, None, gate=Gate(), decision=_options("open_pr", None))["item"]
    assert item["consent"]["setting"] == "allowed" and "edit" not in item["allowed_responses"]
    [event] = respond(desk, _answer(item), machine="m1", now=NOW)["events"]
    assert event["data"]["reason"] == "off_by_consent" and "option chosen" in event["data"]["detail"]
    respond(desk, _answer(item, args={"option": "o0"}), machine="m1", now=NOW)
    out = attempt(desk, item["id"], by="session:a", now=NOW)
    assert (out["ok"], out["action"]["action"], out["option"]) == (True, "open_pr", "o0")
    assert equerry.is_valid(desk.items[item["id"]], "Item")


@pytest.mark.parametrize("option, state, action", [
    (None, "working", "open_pr"),  # the item's own
    ("o0", "working", "comment"),
    ("o1", "working", "open_branch"),
    ("plain 2", "completed", None),  # beside options that say what they do, it starts nothing
])
def test_the_chosen_options_action_is_the_one_handed_over(desk, option, state, action):
    item = _submit(desk, "open_pr", state="input-required", decision=_options("comment", "open_branch", None))["item"]
    args = {} if option is None else {"args": {"option": option}}
    respond(desk, _answer(item, **args), machine="m1", now=NOW)
    stored = desk.items[item["id"]]
    assert stored["state"] == state and stored["last_response"].get("option") == option
    out = attempt(desk, item["id"], by="session:a", now=NOW)
    assert (out["action"] or {}).get("action") == action
    if out["ok"]:  # once, whichever it was
        assert not attempt(desk, item["id"], by="session:b", now=NOW)["ok"]


def test_a_plain_choice_is_a_detail_of_the_items_own_action(desk):
    item = _submit(desk, "open_pr", gate=Gate(), decision={"question": "?", "options": ["now", "tonight"]})["item"]
    respond(desk, _answer(item, args={"option": "tonight"}), machine="m1", now=NOW)
    out = attempt(desk, item["id"], by="session:a", now=NOW)
    assert (out["action"]["action"], out["option"]) == ("open_pr", "tonight")


@pytest.mark.parametrize("option", ["o7", "Option 0"])
def test_a_choice_the_item_does_not_offer_is_refused(desk, option):
    item = _submit(desk, "open_pr", gate=Gate(), decision=_options("open_pr"))["item"]
    [event] = respond(desk, _answer(item, args={"option": option}), machine="m1", now=NOW)["events"]
    assert event["data"]["reason"] == "not_allowed" and "no such option" in event["data"]["detail"]
    assert desk.items[item["id"]]["state"] == "input-required"


def test_options_no_answer_could_choose_are_refused(desk):
    for ids in (["o0", "o0"], ["o0", ""]):
        decision = _options("open_pr", "merge_pr")
        for option, given in zip(decision["options"], ids):
            option["id"] = given
        with pytest.raises(ValueError, match="no answer can choose"):
            _submit(desk, "open_pr", decision=decision)
    plain = {"question": "?", "options": ["now", "now"]}  # they name no action: as before, but not to be named
    item = _submit(desk, "open_pr", state="input-required", decision=plain)["item"]
    [event] = respond(desk, _answer(item, args={"option": "now"}), machine="m1", now=NOW)["events"]
    assert event["data"]["reason"] == "not_allowed" and "two" in event["data"]["detail"]


@pytest.mark.parametrize("args", [{"option": 1}, {"option": ""}, {"option": None}])
def test_an_accept_that_misnames_its_option_is_the_callers_bug(desk, args):
    item = _submit(desk, "open_pr", decision=_options("open_pr"))["item"]
    with pytest.raises(ValueError, match="args.option"):
        record(desk, _answer(item, args=args), machine="m1", now=NOW)


def test_a_misspelt_key_never_hands_over_another_action(desk):
    item = _submit(desk, "open_pr", state="input-required", decision=_options("comment"))["item"]
    [event] = respond(desk, _answer(item, args={"Option": "o0"}), machine="m1", now=NOW)["events"]
    assert event["data"]["reason"] == "not_allowed" and "args.option" in event["data"]["detail"]


def test_the_recorded_answer_says_what_was_chosen_not_the_items_copy(desk):
    decision = _options("comment", "open_branch", None)
    for key, chosen, kept, expected in [
        ("a", "o0", None, "comment"),  # an older version's item: it kept no option
        ("b", "plain 2", None, None),
        ("c", "o0", "o1", "comment"),  # edited by hand since
    ]:
        item = _submit(desk, "open_pr", key=key, state="input-required", decision=decision)["item"]
        respond(desk, _answer(item, args={"option": chosen}), machine="m1", now=NOW)
        stored, version = desk.items.get_versioned(item["id"])
        last = {k: v for k, v in stored["last_response"].items() if k != "option"}
        last = last if kept is None else {**last, "option": kept}
        desk.items.put(item["id"], {**stored, "state": "working", "last_response": last}, if_match=version)
        out = attempt(desk, item["id"], by="session:a", now=NOW)
        assert (out["action"] or {}).get("action") == expected


def test_ids_swapped_by_hand_hand_out_nothing_more(desk):
    item = _submit(desk, None, gate=Gate(), decision=_options("open_pr", "open_branch"))["item"]
    respond(desk, _answer(item, args={"option": "o0"}), machine="m1", now=NOW)

    def swap():
        stored, version = desk.items.get_versioned(item["id"])
        a, b = stored["decision"]["options"]
        options = [{**a, "id": b["id"]}, {**b, "id": a["id"]}]
        desk.items.put(item["id"], {**stored, "decision": {**stored["decision"], "options": options}}, if_match=version)

    swap()
    out = attempt(desk, item["id"], by="session:a", now=NOW)
    assert not out["ok"] and "changed since the gate routed it" in out["reason"]
    swap()
    assert attempt(desk, item["id"], by="session:a", now=NOW)["action"]["action"] == "open_pr"


def test_one_answer_hands_out_one_action(desk):
    item = _submit(desk, None, state="input-required", decision=_options("open_pr", "open_branch"))["item"]  # no gate: no digest
    respond(desk, _answer(item, args={"option": "o0"}), machine="m1", now=NOW)
    assert attempt(desk, item["id"], by="session:a", now=NOW)["ok"]
    stored, version = desk.items.get_versioned(item["id"])
    stored["decision"]["options"].reverse()
    for option, given in zip(stored["decision"]["options"], ("o0", "o1")):
        option["id"] = given
    desk.items.put(item["id"], stored, if_match=version)
    assert not attempt(desk, item["id"], by="session:a", now=NOW)["ok"]


def test_an_unrouted_item_with_only_its_options_actions_needs_a_choice_too(desk):
    item = _submit(desk, None, state="input-required", decision=_options("open_pr"))["item"]
    [event] = respond(desk, _answer(item), machine="m1", now=NOW)["events"]
    assert event["data"]["reason"] == "not_allowed" and "option chosen" in event["data"]["detail"]


def test_the_tools_surface_gives_the_option_chosen(desk):
    item = _submit(desk, "open_pr", gate=Gate(), decision={"question": "?", "options": ["now", "tonight"]})["item"]
    respond(desk, _answer(item, args={"option": "tonight"}), machine="m1", now=NOW)
    out = tools.attempt(item["id"], by="session:a", rootdir=str(desk.rootdir))
    assert (out["ok"], out["option"]) == (True, "tonight")


def test_one_option_that_is_off_keeps_every_choice_from_an_agent(desk):
    item = _submit(desk, None, gate=Gate(), decision=_options("open_pr", "set_secret"))["item"]
    [event] = respond(desk, _answer(item, args={"option": "o0"}), machine="m1", now=NOW)["events"]
    assert event["data"]["reason"] == "off_by_consent"


def test_an_option_narrowed_after_the_choice_is_not_handed_out(desk):
    item = _submit(desk, None, gate=Gate(), decision=_options("open_pr"))["item"]
    respond(desk, _answer(item, args={"option": "o0"}), machine="m1", now=NOW)
    closed = Gate(layers=[("host", dict.fromkeys(action_classes(), "off"))])
    assert not attempt(desk, item["id"], by="session:a", gate=closed, now=NOW)["ok"]


def test_an_ask_only_resubmission_after_options_can_be_accepted(desk):
    _submit(desk, "open_pr", gate=Gate(), decision={"question": "?", "options": [_option("open_pr")]})
    item = _submit(desk, None)["item"]  # no action and no options left: nothing to perform (#63)
    assert "refused" not in _types(respond(desk, _answer(item), machine="m1", now=NOW)["events"])


def test_an_items_options_name_at_most_sixteen_actions(desk):
    options = [_option(f"open_pr_{i}") for i in range(16)]
    item = _submit(desk, None, decision={"question": "?", "options": [*options, "plain", "plain too"]})["item"]
    assert equerry.is_valid(item, "Item")  # plain options are not counted
    with pytest.raises(ValueError, match="at most 16 actions"):
        _submit(desk, None, key="many", decision={"question": "?", "options": [*options, _option("one_more")]})


def test_an_item_left_with_only_its_options_actions_cannot_be_accepted(desk):
    _submit(desk, "open_pr", gate=Gate(), decision={"question": "?", "options": [_option("open_pr")]})
    item = _submit(desk, None, decision={"question": "?", "options": [_option("open_pr")]})["item"]  # ungated
    assert "accept" in item["allowed_responses"]  # the old routing's list
    for verb in ("accept", "edit"):
        [event] = respond(desk, _answer(item, verb), machine="m1", now=NOW)["events"]
        assert event["data"]["reason"] == "off_by_consent" and "respond" in event["data"]["detail"]


@pytest.mark.parametrize("args", [{"Option": "o0"}, {"option": None}])
def test_an_answer_an_older_writer_applied_is_checked_before_the_handout(desk, args):
    item = _submit(desk, "open_pr", state="input-required", decision=_options("open_branch"))["item"]
    respond(desk, _answer(item, args={"option": "o0"}), machine="m1", now=NOW)
    stored, version = desk.items.get_versioned(item["id"])
    answer = desk.responses[stored["last_response"]["key"]]
    desk.responses["old"] = {**answer, "idempotency_key": "old", "args": args}
    desk.items.put(item["id"], {**stored, "last_response": {**stored["last_response"], "key": "old"}}, if_match=version)
    out = attempt(desk, item["id"], by="session:a", now=NOW)
    assert not out["ok"], out


def test_an_answer_that_was_refused_hands_out_nothing(desk):
    item = _submit(desk, None, state="input-required", decision=_options("open_pr", "open_branch"))["item"]
    respond(desk, _answer(item, args={"option": "o0"}), machine="m1", now=NOW)
    late = respond(desk, _answer(item, args={"option": "o1"}), machine="m1", now=NOW)
    assert "refused" in _types(late["events"])
    stored, version = desk.items.get_versioned(item["id"])
    changed = {**stored, "last_response": {**stored["last_response"], "key": late["key"]}}
    desk.items.put(item["id"], changed, if_match=version)
    assert not attempt(desk, item["id"], by="session:a", now=NOW)["ok"]


def test_a_claim_that_cannot_be_read_counts_as_this_answers(desk):
    item = _submit(desk, None, state="input-required", decision=_options("open_pr"))["item"]
    respond(desk, _answer(item, args={"option": "o0"}), machine="m1", now=NOW)
    assert attempt(desk, item["id"], by="session:a", now=NOW)["ok"]
    for claim in (desk.rootdir / "claims").rglob("*"):
        if claim.is_file():
            claim.write_text("{")
    stored, version = desk.items.get_versioned(item["id"])
    stored["decision"]["options"][0]["action_request"]["args"] = {"other": 1}
    desk.items.put(item["id"], stored, if_match=version)
    out = attempt(desk, item["id"], by="session:a", now=NOW)
    assert not out["ok"] and "cannot be read" in out["reason"] + str(out)


@pytest.mark.parametrize("change", [{"idempotency_key": None}, {"args": ["o0"]}, {"idempotency_key": "another"}])
def test_an_answer_that_is_not_the_one_its_key_names_is_refused(desk, change):
    item = _submit(desk, None, state="input-required", decision=_options("open_pr"))["item"]
    respond(desk, _answer(item, args={"option": "o0"}), machine="m1", now=NOW)
    stored, version = desk.items.get_versioned(item["id"])
    desk.responses["copy"] = {**desk.responses[stored["last_response"]["key"]], "idempotency_key": "copy", **change}
    desk.items.put(item["id"], {**stored, "last_response": {**stored["last_response"], "key": "copy"}}, if_match=version)
    assert not attempt(desk, item["id"], by="session:a", now=NOW)["ok"]
