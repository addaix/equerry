"""The write path: submit with dedupe and revisions; record, apply and refuse responses."""

import json
import os

import pytest

import equerry
from equerry.events import EventLog
from equerry.store import mk_desk
from equerry.verbs import apply, idempotency_key, record, reindex, respond, submit

NOW = "2026-11-10T06:00:00Z"


@pytest.fixture
def desk(tmp_path):
    return mk_desk(tmp_path / "desk")


def _raise(desk, **extra):
    fields = {"dedupe_key": "https://example.com/acme/widget/pull/42", "title": "Merge the parser fix",
              "ask": "Approve the merge.", "why_now": "CI is green.", "raised_by": "session:release-bot",
              **extra}
    return submit(desk, fields, state="input-required", machine="m1", now=NOW)


def _answer(item, verb="accept", **extra):
    return {"item": item["id"], "verb": verb, "revision": item["revision"], "by": "principal",
            "surface": "tap", **extra}


def _events(desk):
    return list(EventLog(desk.rootdir / "events", machine="m1").read())


def test_submit_creates_a_valid_item_and_logs_it(desk):
    item = _raise(desk)["item"]
    assert equerry.is_valid(item, "Item")
    assert item["revision"] == 1 and item["state"] == "input-required"
    assert [e["type"] for e in _events(desk)] == ["equerry.item.submitted", "equerry.item.state_changed"]
    assert all(equerry.is_valid(e, "Event") for e in _events(desk))


def test_the_same_submission_is_a_no_op(desk):
    first = _raise(desk)["item"]
    again = _raise(desk)
    assert again["created"] is False and again["revised"] is False
    assert list(desk.items) == [first["id"]]


def test_a_changed_ask_bumps_the_revision(desk):
    first = _raise(desk)["item"]
    second = _raise(desk, ask="Approve the merge, now with the hotfix.")
    assert second["revised"] and second["item"]["revision"] == 2
    revised = [e for e in _events(desk) if e["type"] == "equerry.item.revised"]
    assert revised[0]["data"]["patch"][0]["path"] == "/ask"
    assert second["item"]["id"] == first["id"]


def test_a_changed_annotation_does_not(desk):
    _raise(desk)
    assert _raise(desk, labels=["growth"])["revised"] is False


def test_a_terminal_item_is_not_reused(desk):
    first = _raise(desk)["item"]
    respond(desk, _answer(first), machine="m1", now=NOW)
    second = _raise(desk)["item"]
    assert second["id"] != first["id"]


def test_accept_without_an_action_completes(desk):
    item = _raise(desk)["item"]
    out = respond(desk, _answer(item), machine="m1", now=NOW)
    assert [e["type"] for e in out["events"]] == ["equerry.item.responded", "equerry.item.state_changed"]
    stored = desk.items[item["id"]]
    assert stored["state"] == "completed"
    assert stored["last_response"]["type"] == "accept"
    assert all(equerry.is_valid(e, "Event") for e in out["events"])


def test_accept_with_an_action_starts_work(desk):
    item = _raise(desk, action_request={"action": "merge_pr", "args": {"n": 42}})["item"]
    respond(desk, _answer(item), machine="m1", now=NOW)
    assert desk.items[item["id"]]["state"] == "working"


def test_ignore_rejects(desk):
    item = _raise(desk)["item"]
    respond(desk, _answer(item, "ignore"), machine="m1", now=NOW)
    assert desk.items[item["id"]]["state"] == "rejected"


def test_later_keeps_the_state_and_sets_remind_at(desk):
    item = _raise(desk)["item"]
    out = respond(desk, _answer(item, "later", until="2026-11-11T08:00:00Z"), machine="m1", now=NOW)
    stored = desk.items[item["id"]]
    assert stored["state"] == "input-required" and stored["remind_at"] == "2026-11-11T08:00:00Z"
    assert [e["type"] for e in out["events"]] == ["equerry.item.responded", "equerry.item.annotated"]


@pytest.mark.parametrize("until", ["tomorrow", "2026-11-11", "", "later", "2026-11-11T08:00:00z", "2026-11-11t08:00:00Z"])
def test_later_with_an_unreadable_until_is_refused(desk, until):
    item = _raise(desk)["item"]
    inv = _answer(item, "later", until=until)
    inv["idempotency_key"] = idempotency_key(item["id"], item["revision"], "later", None, None, until)
    assert any("until" in e or "$.until" in e for e in equerry.errors(inv, "VerbInvocation")), equerry.errors(inv, "VerbInvocation")
    with pytest.raises(Exception, match="until"):
        respond(desk, inv, machine="m1", now=NOW)
    assert "remind_at" not in desk.items[item["id"]]


@pytest.mark.parametrize("until", ["on_change", "2026-11-11T08:00:00Z", "2026-11-11T08:00:00+01:00"])
def test_later_accepts_a_date_time_or_on_change(until):
    assert not equerry.errors({"item": "x", "verb": "later", "revision": 1, "by": "principal",
                               "surface": "tap", "until": until,
                               "idempotency_key": "0" * 32}, "VerbInvocation")


def test_a_stale_revision_is_refused_and_changes_nothing(desk):
    item = _raise(desk)["item"]
    _raise(desk, ask="A new ask.")
    out = respond(desk, _answer(item), machine="m1", now=NOW)
    assert out["events"][0]["type"] == "equerry.item.refused"
    assert out["events"][0]["data"]["reason"] == "stale_revision"
    assert desk.items[item["id"]]["state"] == "input-required"


@pytest.mark.parametrize("change, reason", [
    ({"surface": "gate"}, "not_principal_surface"),
    ({"by": "session:release-bot"}, "not_allowed"),
    ({"item": "itm-missing"}, "not_allowed"),
])
def test_refusals(desk, change, reason):
    item = _raise(desk)["item"]
    out = respond(desk, {**_answer(item), **change}, machine="m1", now=NOW)
    assert out["events"][0]["data"]["reason"] == reason


def test_a_verb_outside_allowed_responses_is_refused(desk):
    item = _raise(desk, allowed_responses=["accept", "ignore"])["item"]
    out = respond(desk, _answer(item, "later", until="2026-11-11T08:00:00Z"), machine="m1", now=NOW)
    assert out["events"][0]["data"]["reason"] == "not_allowed"


def test_record_anywhere_apply_on_the_writer(desk):
    item = _raise(desk)["item"]
    rec = record(desk, _answer(item))  # e.g. on another machine
    assert rec["created"] and desk.items[item["id"]]["state"] == "input-required"
    assert apply(desk, machine="m1", now=NOW)["applied"] == [rec["key"]]
    assert desk.items[item["id"]]["state"] == "completed"
    assert apply(desk, machine="m1", now=NOW)["applied"] == []


def test_an_identical_retry_is_a_no_op_and_a_different_body_conflicts(desk):
    item = _raise(desk)["item"]
    answer = _answer(item, idempotency_key="k" * 32)
    record(desk, answer)
    assert record(desk, answer)["created"] is False
    assert record(desk, dict(answer, at="2026-12-05T10:00:00Z", surface="voice"))["created"] is False
    out = record(desk, dict(answer, verb="ignore"), machine="m1")
    assert out["refused"] == "key_conflict"
    assert desk.responses[answer["idempotency_key"]]["verb"] == "accept"
    assert [e["data"]["reason"] for e in _events(desk) if e["type"] == "equerry.item.refused"] == ["key_conflict"]


def test_the_key_is_stable_and_depends_on_the_answer():
    a = idempotency_key("i", 1, "accept", {"option": "x"})
    assert a == idempotency_key("i", 1, "accept", {"option": "x"})
    assert a != idempotency_key("i", 2, "accept", {"option": "x"})
    assert len(a) == 32


def test_the_tools_take_and_return_json(tmp_path):
    import json

    from equerry import tools

    root = str(tmp_path / "desk")
    item = tools.submit({"dedupe_key": "k", "title": "t", "ask": "a", "why_now": "w", "raised_by": "adapter:x"},
                        rootdir=root, machine="m1", state="input-required")["item"]
    out = tools.respond({"item": item["id"], "verb": "ignore", "revision": 1, "by": "principal", "surface": "terminal"},
                        rootdir=root, machine="m1")
    json.dumps(out)
    assert [e["type"] for e in out["events"]] == ["equerry.item.responded", "equerry.item.state_changed"]


def test_every_event_written_is_valid(desk):
    item = _raise(desk)["item"]
    respond(desk, _answer(item, "later", until="2026-12-24T09:00:00Z"), machine="m1")
    _raise(desk, ask="Approve the merge now.")
    respond(desk, _answer(desk.items[item["id"]], "ignore", by="someone", surface="tap"), machine="m1")
    events = _events(desk)
    assert events and all(equerry.is_valid(e, "Event") for e in events)


def test_a_response_applied_before_a_crash_is_not_refused_on_replay(desk):
    item = _raise(desk)["item"]
    out = respond(desk, _answer(item), machine="m1")
    (desk.rootdir / "applied" / f"{out['key']}.json").unlink()  # as if the process died before the marker
    again = apply(desk, machine="m1")
    assert again["applied"] == [out["key"]]
    assert [e["id"] for e in again["events"]] == [e["id"] for e in out["events"]]  # rebuilt, same ids
    assert len([e for e in _events(desk) if e["type"] == "equerry.item.responded"]) == 1
    assert desk.items[item["id"]]["state"] == "completed"


def test_a_bad_response_file_is_refused_and_does_not_block_the_rest(desk):
    item = _raise(desk)["item"]
    (desk.rootdir / "responses").mkdir(parents=True, exist_ok=True)
    bad = desk.rootdir / "responses" / "bad.json"
    bad.write_text('{"verb": "accept"}')
    os.utime(bad, (0, 0))  # unchanged for long: not still arriving
    (desk.rootdir / "responses" / "list.json").write_text("[1, 2]")
    os.utime(desk.rootdir / "responses" / "list.json", (0, 0))
    record(desk, _answer(item))
    out = apply(desk, machine="m1")
    assert "bad" not in out["applied"] and len(out["applied"]) == 1
    assert desk.items[item["id"]]["state"] == "completed"
    assert "bad" in desk.applied and "list" in desk.applied
    refused = [e for e in out["events"] if e["type"] == "equerry.item.refused"]
    assert len(refused) == 2 and all("invalid response file" in e["data"]["detail"] for e in refused)
    assert all(equerry.is_valid(e, "Event") for e in refused)


def test_a_response_still_arriving_is_awaited_not_lost(desk):
    item = _raise(desk)["item"]
    full = record(desk, _answer(item))
    path = desk.rootdir / "responses" / f"{full['key']}.json"
    text = path.read_text()
    path.write_text(text[: len(text) // 2])  # half copied by a sync
    assert apply(desk, machine="m1")["applied"] == []
    path.write_text(text)
    assert apply(desk, machine="m1")["applied"] == [full["key"]]
    assert desk.items[item["id"]]["state"] == "completed"


def test_a_refusal_for_a_non_string_item_is_a_valid_event(desk, tmp_path):
    from equerry.verbs import _refused

    log = EventLog(tmp_path / "ev", machine="m1")
    assert equerry.is_valid(_refused({"item": 5}, "not_allowed", "x", log, NOW), "Event")


def test_a_damaged_dedupe_entry_is_a_miss(desk):
    item = _raise(desk)["item"]
    (desk.rootdir / "dedupe").joinpath(next(iter((desk.rootdir / "dedupe").iterdir())).name).write_text("{oops")
    assert _raise(desk, title="Still the same item")["item"]["id"] == item["id"]
    assert len(list(desk.items)) == 1
    assert reindex(desk) == 1


def test_an_invalid_invocation_raises_and_records_nothing(desk):
    with pytest.raises(Exception):
        record(desk, {"item": "x"})
    assert list(desk.responses) == []


def test_a_title_change_is_kept_without_a_new_revision(desk):
    item = _raise(desk)["item"]
    out = _raise(desk, title="A clearer title")
    assert out["revised"] is False
    assert desk.items[item["id"]]["title"] == "A clearer title"
    assert desk.items[item["id"]]["revision"] == 1


def test_a_revision_asks_again_and_drops_the_principals_later(desk):
    item = _raise(desk)["item"]
    respond(desk, _answer(item, "later", until="2026-12-24T09:00:00Z"), machine="m1")
    _raise(desk, remind_at="2027-01-01T00:00:00Z")  # a raiser's remind_at does not override the principal's
    assert desk.items[item["id"]]["remind_at"] == "2026-12-24T09:00:00Z"
    _raise(desk, ask="Approve the merge now.")
    after = desk.items[item["id"]]
    assert after["revision"] == 2 and "remind_at" not in after and after["state"] == "input-required"


def test_a_revised_working_item_goes_back_to_the_principal(desk):
    item = _raise(desk, action_request={"action": "merge_pr"})["item"]
    respond(desk, _answer(item), machine="m1")
    assert desk.items[item["id"]]["state"] == "working"
    out = _raise(desk, action_request={"action": "merge_pr"}, ask="Approve the merge, rebased.")
    assert out["item"]["state"] == "input-required"
    assert "equerry.item.state_changed" in [e["type"] for e in out["events"]]


def test_an_explicit_id_that_is_terminal_raises_clearly(desk):
    item = _raise(desk, id="acme/widget#7")["item"]
    respond(desk, _answer(item, "ignore"), machine="m1")
    with pytest.raises(ValueError, match="is rejected"):
        _raise(desk, id="acme/widget#7")


def test_submit_finds_the_open_item_through_the_index_and_reindex_rebuilds_it(desk):
    item = _raise(desk)["item"]
    assert desk.dedupe[item["dedupe_key"]] == {"item": item["id"]}
    del desk.dedupe[item["dedupe_key"]]
    assert reindex(desk) == 1
    assert _raise(desk)["created"] is False


def test_submit_refuses_a_state_it_does_not_take_and_a_missing_dedupe_key(desk):
    with pytest.raises(ValueError, match="submit takes state"):
        submit(desk, {"dedupe_key": "k"}, state="completed", machine="m1", now=NOW)
    with pytest.raises(ValueError, match="dedupe_key"):
        submit(desk, {"title": "t"}, machine="m1", now=NOW)
    assert list(desk.items) == []


def test_a_response_to_a_completed_item_is_refused_as_terminal(desk):
    item = _raise(desk)["item"]
    respond(desk, _answer(item), machine="m1", now=NOW)
    out = respond(desk, _answer(item, "ignore", idempotency_key="other-key"), machine="m1", now=NOW)
    assert out["events"][0]["data"]["reason"] == "terminal_state"
    assert desk.items[item["id"]]["state"] == "completed"


def test_a_response_to_an_item_that_is_working_is_refused(desk):
    item = _raise(desk, action_request={"action": "merge_pr", "args": {"n": 42}})["item"]
    respond(desk, _answer(item), machine="m1", now=NOW)
    assert desk.items[item["id"]]["state"] == "working"
    out = respond(desk, _answer(item, "ignore", idempotency_key="again-key"), machine="m1", now=NOW)
    assert out["events"][0]["data"]["reason"] == "not_allowed"
    assert desk.items[item["id"]]["state"] == "working"


def test_a_resubmission_with_a_new_remind_at_sets_it(desk):
    _raise(desk)
    again = _raise(desk, ask="A different ask.", remind_at="2026-11-12T08:00:00Z")
    assert again["item"]["remind_at"] == "2026-11-12T08:00:00Z"


def test_ignore_may_say_why_and_only_with_a_known_reason(desk):
    item = _raise(desk)["item"]
    with pytest.raises(ValueError, match="not_for_me"):
        record(desk, _answer(item, "ignore", args={"reason": "whatever"}))
    assert not list(desk.responses)  # nothing recorded
    out = record(desk, _answer(item, "ignore", args={"reason": "not_for_me"}))
    assert out["created"] and out["invocation"]["args"] == {"reason": "not_for_me"}
    assert idempotency_key(item["id"], 1, "ignore", {"reason": "not_for_me"}) != idempotency_key(item["id"], 1, "ignore")



@pytest.mark.parametrize("args", [{"reason": None}, {"reason": "not_for_me", "x": 1}, {"x": 1}])
def test_ignore_takes_nothing_but_a_known_reason(desk, args):
    item = _raise(desk)["item"]
    with pytest.raises(ValueError, match="ignore: args"):
        record(desk, _answer(item, "ignore", args=args))


def test_a_stored_dismissal_with_a_bad_reason_is_refused_when_applied(desk):
    item = _raise(desk)["item"]
    inv = _answer(item, "ignore", args={"reason": "spam"})
    inv["idempotency_key"] = idempotency_key(item["id"], 1, "ignore", {"reason": "spam"})
    desk.responses.add(inv["idempotency_key"], inv)  # as a sync from a machine on older code would
    apply(desk, machine="m1")
    assert desk.items[item["id"]]["state"] == "input-required"
    assert any(e["type"] == "equerry.item.refused" and e["data"]["reason"] == "not_allowed" for e in _events(desk))



# --- the expected outcome, recorded with the decision (#107) -------------------------------------------------

from datetime import datetime, timezone  # noqa: E402

from equerry.items import expectations_due  # noqa: E402
from equerry.verbs import record_outcome  # noqa: E402

EXPECT = {"text": "The parser stops failing on empty files.", "check_at": "2026-11-17T06:00:00Z"}


def _at(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)


def _decided(desk, verb="accept", expect=EXPECT, **extra):
    item = _raise(desk, **extra)["item"]
    out = respond(desk, _answer(item, verb, **({"text": "Wait."} if verb == "respond" else {}), expect=expect),
                  machine="m1", now=NOW, gate=None)
    return item, out


def test_a_decision_may_carry_an_expectation_the_item_keeps(desk):
    item, out = _decided(desk)
    assert out["refused"] is None
    stored = desk.items[item["id"]]
    assert stored["expectation"] == {**EXPECT, "key": out["key"], "revision": item["revision"], "by": "principal",
                                     "at": NOW}
    assert stored["revision"] == item["revision"]
    equerry.validate(stored, "Item")
    assert [e["id"] for e in out["events"]][-1] == f"expect-{out['key']}"  # the annotated event is the record


def test_the_response_file_never_holds_the_expectation(desk):
    """So a writer of record on an older version (whose schema refuses unknown fields) still applies the answer."""
    item, out = _decided(desk)
    response = desk.responses[out["key"]]
    assert "expect" not in response
    equerry.validate(response, "VerbInvocation")
    assert (desk.rootdir / "expectations").is_dir()


def test_without_an_expectation_nothing_changes(desk):
    item = _raise(desk)["item"]
    respond(desk, _answer(item), machine="m1", now=NOW, gate=None)
    assert "expectation" not in desk.items[item["id"]]
    assert not list((desk.rootdir / "expectations").glob("*")) if (desk.rootdir / "expectations").exists() else True


def test_the_expectation_is_not_part_of_the_key_and_the_first_one_wins(desk):
    item = _raise(desk)["item"]
    first = record(desk, _answer(item), machine="m1", now=NOW)
    added = record(desk, _answer(item, expect=EXPECT), machine="m1", now=NOW)  # the same answer, with one now
    assert added["key"] == first["key"] == idempotency_key(item["id"], item["revision"], "accept")
    assert added["expect_ignored"] is False  # added once, after the fact
    other = record(desk, _answer(item, expect={**EXPECT, "text": "Something else."}), machine="m1", now=NOW)
    assert other["expect_ignored"] is True  # never silently
    apply(desk, machine="m1", now=NOW, gate=None)
    assert desk.items[item["id"]]["expectation"]["text"] == EXPECT["text"]


def test_an_expectation_that_arrives_after_its_answer_is_attached_then(desk):
    item = _raise(desk)["item"]
    respond(desk, _answer(item), machine="m1", now=NOW, gate=None)  # applied before the expectation's file synced
    assert "expectation" not in desk.items[item["id"]]
    record(desk, _answer(item, expect=EXPECT), machine="m1", now=NOW)
    out = apply(desk, machine="m1", now="2026-11-10T07:00:00Z", gate=None)
    assert out["applied"] == [] and out["events"][0]["data"]["field"] == "expectation"
    assert desk.items[item["id"]]["expectation"]["at"] == NOW  # the answer's time, not the attachment's
    assert apply(desk, machine="m1", now="2026-11-10T08:00:00Z", gate=None)["events"] == []  # once


def test_later_carries_no_expectation(desk):
    item = _raise(desk)["item"]
    with pytest.raises(ValueError, match="not later"):
        record(desk, _answer(item, "later", until="2026-11-11T06:00:00Z", expect=EXPECT), machine="m1", now=NOW)
    assert "expectation" not in desk.items[item["id"]]


@pytest.mark.parametrize("expect", [{"text": "", "check_at": "2026-11-17T06:00:00Z"}, {"text": "x"},
                                    {"text": "x", "check_at": "next week"},
                                    {"text": "x", "check_at": "2026-11-17T06:00:00Z", "y": 1},
                                    {"text": "x", "check_at": "2026-11-17T06:00:00Z", "item": "itm-other"},
                                    "the parser works"])
def test_a_malformed_expectation_is_the_callers_bug(desk, expect):
    item = _raise(desk)["item"]
    with pytest.raises(equerry.contract.ValidationError):
        record(desk, _answer(item, expect=expect), machine="m1", now=NOW)
    assert not list(desk.responses)  # nothing recorded


def test_a_raiser_cannot_write_the_expectation(desk):
    forged = {**EXPECT, "key": "k" * 32, "revision": 1, "by": "principal", "at": NOW,
              "outcome": {"text": "fine", "met": "yes", "by": "principal", "at": NOW}}
    item = _raise(desk, expectation=forged)["item"]
    assert "expectation" not in desk.items[item["id"]]  # on creation
    respond(desk, _answer(item, expect=EXPECT), machine="m1", now=NOW, gate=None)
    _raise(desk, expectation=forged, why_now="Still green.")  # a merge without a revision
    _raise(desk, expectation=forged, ask="Approve the merge now.")  # a revision
    assert desk.items[item["id"]]["expectation"]["text"] == EXPECT["text"]
    assert "outcome" not in desk.items[item["id"]]["expectation"]


def test_a_new_decision_replaces_the_expectation_and_each_outcome_keeps_its_event(desk):
    item, first = _decided(desk, "respond")
    record_outcome(desk, item["id"], text="It waited.", met="yes", by="principal", now=NOW)
    again = _raise(desk, ask="Approve the merge now.")["item"]  # the producer asks again
    second = respond(desk, _answer(again, expect={**EXPECT, "text": "Merged cleanly."}), machine="m1", now=NOW,
                     gate=None)
    stored = desk.items[item["id"]]["expectation"]
    assert stored["key"] == second["key"] and stored["revision"] == again["revision"] and "outcome" not in stored
    record_outcome(desk, item["id"], text="It did.", met="yes", by="principal", now=NOW)
    outcomes = [e["data"]["value"]["outcome"]["text"] for e in _events(desk)
                if e["type"] == "equerry.item.annotated" and "outcome" in e["data"]["value"]]
    assert outcomes == ["It waited.", "It did."]  # one event per decision, none deduped away


def test_a_decision_without_an_expectation_clears_the_earlier_one(desk):
    item, _ = _decided(desk, "respond")
    again = _raise(desk, ask="Approve the merge now.")["item"]
    respond(desk, _answer(again), machine="m1", now=NOW, gate=None)
    assert "expectation" not in desk.items[item["id"]]
    assert expectations_due(desk, now=_at("2026-12-01T00:00:00Z")) == []


def test_a_due_expectation_is_listed_until_its_outcome_is_recorded(desk):
    first, _ = _decided(desk)
    second, _ = _decided(desk, "respond", expect={**EXPECT, "check_at": "2026-11-12T06:00:00Z"},
                         dedupe_key="https://example.com/acme/widget/pull/43")
    assert expectations_due(desk, now=_at("2026-11-11T06:00:00Z")) == []
    assert [r["item"] for r in expectations_due(desk, now=_at("2026-11-12T06:00:00Z"))] == [second["id"]]
    due = expectations_due(desk, now=_at("2026-11-20T06:00:00Z"))
    assert [r["item"] for r in due] == [second["id"], first["id"]]  # the longest due first
    assert due[1]["text"] == EXPECT["text"] and due[1]["title"] == first["title"]

    out = record_outcome(desk, first["id"], text="It did.", met="yes", by="principal", machine="m1",
                         now="2026-11-18T06:00:00Z")
    stored = desk.items[first["id"]]
    assert stored["expectation"]["outcome"] == {"text": "It did.", "met": "yes", "by": "principal",
                                               "at": "2026-11-18T06:00:00Z"}
    assert stored["state"] == "completed" and stored["revision"] == first["revision"]
    assert out["event"]["id"] == f"outcome-{stored['expectation']['key']}"
    assert [e for e in _events(desk) if e["id"] == out["event"]["id"]]
    assert [r["item"] for r in expectations_due(desk, now=_at("2026-11-20T06:00:00Z"))] == [second["id"]]


def test_an_outcome_is_recorded_once_and_only_against_an_expectation(desk):
    item = _raise(desk)["item"]
    with pytest.raises(KeyError):
        record_outcome(desk, "itm-none", text="x", met="yes", by="principal", now=NOW)
    respond(desk, _answer(item), machine="m1", now=NOW, gate=None)
    with pytest.raises(ValueError, match="no expectation"):
        record_outcome(desk, item["id"], text="x", met="yes", by="principal", now=NOW)
    other, _ = _decided(desk, dedupe_key="https://example.com/acme/widget/pull/44")
    for bad in ({"met": "mostly"}, {"text": "  "}):
        with pytest.raises(ValueError):
            record_outcome(desk, other["id"], **{"text": "x", "met": "no", "by": "principal", **bad}, now=NOW)
    record_outcome(desk, other["id"], text="It did not.", met="no", by="principal", now=NOW)
    with pytest.raises(ValueError, match="already recorded"):
        record_outcome(desk, other["id"], text="Changed my mind.", met="yes", by="principal", now=NOW)
    assert desk.items[other["id"]]["expectation"]["outcome"]["met"] == "no"


def test_the_same_outcome_again_writes_its_lost_event(desk, monkeypatch):
    """A crash between the item's write and the event's: the retry writes the event, with the same id."""
    item, _ = _decided(desk)

    def crash(self, event):
        raise OSError("disk full")

    with monkeypatch.context() as m:
        m.setattr(EventLog, "append", crash)
        with pytest.raises(OSError):
            record_outcome(desk, item["id"], text="It did.", met="yes", by="principal", now=NOW)
    assert desk.items[item["id"]]["expectation"]["outcome"]["met"] == "yes"
    out = record_outcome(desk, item["id"], text="It did.", met="yes", by="principal", now="2026-11-20T00:00:00Z")
    assert out["event"]["time"] == NOW  # the outcome's own time, so the event is the same one
    assert [e["id"] for e in _events(desk)].count(out["event"]["id"]) == 1


def test_an_outcome_is_recorded_on_the_writer_of_record_only(desk, monkeypatch):
    from equerry import verbs

    item, _ = _decided(desk)
    monkeypatch.setattr(verbs, "_desk_writer", lambda desk: "another-machine")
    with pytest.raises(verbs.NotWriterOfRecord):
        record_outcome(desk, item["id"], text="x", met="yes", by="principal", now=NOW)
    assert "outcome" not in desk.items[item["id"]]["expectation"]


def test_a_malformed_expectation_file_never_breaks_apply(desk):
    item = _raise(desk)["item"]
    out = respond(desk, _answer(item), machine="m1", now=NOW, gate=None)
    (desk.rootdir / "expectations").mkdir(exist_ok=True)
    (desk.rootdir / "expectations" / f"{out['key']}.json").write_text(json.dumps({"item": item["id"], "check_at": NOW}))
    assert apply(desk, machine="m1", now=NOW, gate=None)["events"] == []  # skipped, twice
    assert apply(desk, machine="m1", now=NOW, gate=None)["events"] == []
    assert "expectation" not in desk.items[item["id"]]


def test_every_way_in_says_when_an_expectation_was_not_stored(desk, tmp_path):
    from equerry import tools

    item = _raise(desk)["item"]
    assert respond(desk, _answer(item, expect=EXPECT), machine="m1", now=NOW, gate=None)["expect_ignored"] is False
    other = {**EXPECT, "text": "Something else."}
    assert respond(desk, _answer(item, expect=other), machine="m1", now=NOW, gate=None)["expect_ignored"] is True
    root = str(desk.rootdir)
    assert tools.record(_answer(item, expect=other), rootdir=root, machine="m1")["expect_ignored"] is True
    assert tools.respond(_answer(item, expect=other), rootdir=root, machine="m1")["expect_ignored"] is True


def test_an_attachment_that_crashed_at_its_event_is_attached_with_its_event_next_time(desk, monkeypatch):
    item = _raise(desk)["item"]
    real_append = EventLog.append
    crashed = []

    def crash_once(self, event):
        if event["id"].startswith("expect-") and not crashed:
            crashed.append(event["id"])
            raise OSError("power cut")
        return real_append(self, event)

    monkeypatch.setattr(EventLog, "append", crash_once)
    with pytest.raises(OSError):
        respond(desk, _answer(item, expect=EXPECT), machine="m1", now=NOW, gate=None)
    apply(desk, machine="m1", now="2026-11-10T07:00:00Z", gate=None)
    stored = desk.items[item["id"]]["expectation"]
    assert crashed == [f"expect-{stored['key']}"]
    assert [e["id"] for e in _events(desk)].count(crashed[0]) == 1  # never an item without its event


def test_the_same_moment_in_another_spelling_is_the_same_expectation(desk):
    item = _raise(desk)["item"]
    record(desk, _answer(item, expect=EXPECT), machine="m1", now=NOW)
    again = record(desk, _answer(item, expect={**EXPECT, "check_at": "2026-11-17T07:00:00+01:00"}), machine="m1",
                   now=NOW)
    assert again["expect_ignored"] is False
    with pytest.raises(equerry.contract.ValidationError):  # in the schema's pattern, out of Python's range
        record(desk, _answer(item, expect={**EXPECT, "check_at": "0001-01-01T00:30:00+01:00"}), machine="m1", now=NOW)


def test_an_outcome_names_who_judged_it(desk):
    item, _ = _decided(desk)
    with pytest.raises(ValueError, match="who judged"):
        record_outcome(desk, item["id"], text="It did.", met="yes", by=" ", now=NOW)
    record_outcome(desk, item["id"], text="It did. ", met="yes", by="principal ", now=NOW)
    record_outcome(desk, item["id"], text="It did.", met="yes", by="principal", now=NOW)  # the same one
    assert desk.items[item["id"]]["expectation"]["outcome"]["by"] == "principal"


def test_record_outcome_off_the_writer_is_an_answer_not_a_traceback(desk, monkeypatch):
    from equerry import tools, verbs

    item, _ = _decided(desk)
    monkeypatch.setattr(verbs, "_desk_writer", lambda desk: "another-machine")
    out = tools.record_outcome(item["id"], text="x", met="yes", by="principal", rootdir=str(desk.rootdir))
    assert out["ok"] is False and "writer of record" in out["error"]


# --- follow-ups after review (#124) --------------------------------------------------------------------------


def _reads_of_expectations(monkeypatch):
    """The keys whose expectation file ``apply`` reads, in order."""
    from equerry.store import CreateOnceFiles

    read, real = [], CreateOnceFiles.__getitem__

    def spy(self, key):
        if self.rootdir.name == "expectations":
            read.append(key)
        return real(self, key)

    monkeypatch.setattr(CreateOnceFiles, "__getitem__", spy)
    return read


def test_an_attached_expectation_is_settled_and_never_read_again(desk, monkeypatch):
    item, out = _decided(desk)
    assert (desk.rootdir / "expectations-settled" / f"{out['key']}.json").exists()
    read = _reads_of_expectations(monkeypatch)
    apply(desk, machine="m1", now=NOW, gate=None)
    assert read == []


def test_a_superseded_expectation_is_settled_and_never_read_again(desk, monkeypatch):
    item = _raise(desk)["item"]
    first = respond(desk, _answer(item, "respond", text="Wait."), machine="m1", now=NOW, gate=None)
    again = _raise(desk, ask="Approve the merge now.")["item"]
    respond(desk, _answer(again), machine="m1", now=NOW, gate=None)  # the latest decision now
    record(desk, _answer(item, "respond", text="Wait.", expect=EXPECT), machine="m1", now=NOW)  # arrives late
    read = _reads_of_expectations(monkeypatch)
    assert apply(desk, machine="m1", now=NOW, gate=None)["events"] == []
    assert read == [first["key"]]  # read once, found superseded
    assert apply(desk, machine="m1", now=NOW, gate=None)["events"] == []
    assert read == [first["key"]]  # and never again
    assert "expectation" not in desk.items[item["id"]]


def test_an_expectation_waiting_for_its_answer_is_read_until_it_is_attached(desk, monkeypatch):
    item = _raise(desk)["item"]
    respond(desk, _answer(item, "later", until="2026-11-11T06:00:00Z"), machine="m1", now=NOW, gate=None)  # answered once
    rec = record(desk, _answer(item, expect=EXPECT), machine="m1", now=NOW)
    (desk.rootdir / "responses" / f"{rec['key']}.json").rename(desk.rootdir / "parked.json")  # not synced yet
    read = _reads_of_expectations(monkeypatch)
    apply(desk, machine="m1", now=NOW, gate=None)
    assert read == [rec["key"]] and not (desk.rootdir / "expectations-settled" / f"{rec['key']}.json").exists()
    (desk.rootdir / "parked.json").rename(desk.rootdir / "responses" / f"{rec['key']}.json")
    apply(desk, machine="m1", now=NOW, gate=None)
    assert desk.items[item["id"]]["expectation"]["key"] == rec["key"]


def test_an_item_that_fails_its_schema_refuses_the_expectation_once(desk):
    item = _raise(desk)["item"]
    out = respond(desk, _answer(item), machine="m1", now=NOW, gate=None)
    stored = desk.items[item["id"]]
    desk.items[item["id"]] = {**stored, "revision": 0}  # broken for a reason unrelated to the expectation
    record(desk, _answer(item, expect=EXPECT), machine="m1", now=NOW)
    first = apply(desk, machine="m1", now=NOW, gate=None)["events"]
    assert [(e["type"], e["id"]) for e in first] == [("equerry.item.refused", f"refused-expectation-{out['key']}")]
    assert "Item schema" in first[0]["data"]["detail"]
    equerry.validate(first[0], "Event")
    assert apply(desk, machine="m1", now=NOW, gate=None)["events"] == []  # once
    desk.items[item["id"]] = stored  # mended
    attached = apply(desk, machine="m1", now=NOW, gate=None)["events"]
    assert [e["id"] for e in attached] == [f"expect-{out['key']}"]


def test_an_item_file_older_than_the_applied_marks_never_settles_its_expectation(desk):
    item = _raise(desk)["item"]
    respond(desk, _answer(item, "respond", text="Wait."), machine="m1", now=NOW, gate=None)
    stale = desk.items[item["id"]]  # as a sync or a restore may leave it
    again = _raise(desk, ask="Approve the merge now.")["item"]
    later = "2026-11-10T07:00:00Z"
    out = respond(desk, _answer(again), machine="m1", now=later, gate=None)
    record(desk, _answer(again, expect=EXPECT), machine="m1", now=later)
    current = desk.items[item["id"]]
    desk.items[item["id"]] = stale
    assert apply(desk, machine="m1", now=later, gate=None)["events"] == []
    assert not (desk.rootdir / "expectations-settled" / f"{out['key']}.json").exists()
    desk.items[item["id"]] = current  # the item file catches up
    apply(desk, machine="m1", now=later, gate=None)
    assert desk.items[item["id"]]["expectation"]["key"] == out["key"]


def test_a_lost_settled_mark_is_written_again_with_no_new_event(desk):
    item, out = _decided(desk)
    mark = desk.rootdir / "expectations-settled" / f"{out['key']}.json"
    mark.unlink()  # a crash between the item write and the mark
    assert apply(desk, machine="m1", now=NOW, gate=None)["events"] == []
    assert json.loads(mark.read_text()) == {"settled": "attached"}


def test_an_expectation_beside_a_later_or_a_refused_answer_is_settled(desk):
    item = _raise(desk)["item"]
    later = respond(desk, _answer(item, "later", until="2026-11-11T06:00:00Z"), machine="m1", now=NOW, gate=None)
    again = _raise(desk, ask="Approve the merge now.")["item"]
    stale = respond(desk, _answer(item), machine="m1", now=NOW, gate=None)  # revision 1 after the re-raise
    assert again["revision"] == 2 and desk.items[item["id"]]["last_response"]["key"] == later["key"]
    expectations, settled = desk.rootdir / "expectations", desk.rootdir / "expectations-settled"
    for key in (later["key"], stale["key"]):  # hand-written: record refuses an expectation with later
        (expectations / f"{key}.json").write_text(json.dumps({**EXPECT, "item": item["id"]}))
    apply(desk, machine="m1", now=NOW, gate=None)
    assert json.loads((settled / f"{later['key']}.json").read_text()) == {"settled": "later"}
    assert "expectation" not in desk.items[item["id"]]  # never attached to a later
    assert desk.applied[stale["key"]] == {"at": NOW, "refused": True}  # refused when applied
    assert json.loads((settled / f"{stale['key']}.json").read_text()) == {"settled": "refused"}
    junk = "0123456789abcdef0123456789abcdef"  # a response file that never reads: refused once it is old
    (desk.rootdir / "responses" / f"{junk}.json").write_text("[]")
    os.utime(desk.rootdir / "responses" / f"{junk}.json", (0, 0))
    (expectations / f"{junk}.json").write_text(json.dumps({**EXPECT, "item": "itm-gone"}))
    apply(desk, machine="m1", now=NOW, gate=None)
    assert desk.applied[junk].get("refused") is True
    apply(desk, machine="m1", now=NOW, gate=None)
    assert json.loads((settled / f"{junk}.json").read_text()) == {"settled": "refused"}  # no item, and never one


def test_respond_request_is_verb_invocation_with_item_and_an_optional_expect():
    defs = equerry.schema()["$defs"]
    request, invocation = defs["RespondRequest"], defs["VerbInvocation"]
    assert {k: v for k, v in request["properties"].items() if k != "expect"} == invocation["properties"]
    assert set(request["required"]) == set(invocation["required"]) - {"idempotency_key"} | {"item"}
    assert request["additionalProperties"] is False and request["properties"]["expect"] == {"$ref": "#/$defs/Expect"}
    assert defs["Expect"]["properties"] == {k: v for k, v in defs["ResponseExpectation"]["properties"].items()
                                            if k != "item"}


def test_what_a_surface_sends_with_an_expectation_validates_and_is_recorded(desk):
    item = _raise(desk)["item"]
    sent = _answer(item, expect=EXPECT)
    equerry.validate(sent, "RespondRequest")
    assert equerry.errors(sent, "VerbInvocation")  # the stored form has no expect
    assert equerry.errors({k: v for k, v in sent.items() if k != "item"}, "RespondRequest")
    assert equerry.errors({**sent, "expect": {**EXPECT, "item": item["id"]}}, "RespondRequest")
    rec = record(desk, sent, machine="m1", now=NOW)
    assert rec["refused"] is None and rec["expect_ignored"] is False


def test_answers_applied_in_one_call_settle_by_their_order_not_their_time(desk):
    item = _raise(desk)["item"]
    first = respond(desk, _answer(item, "later", until="2026-11-11T06:00:00Z"), machine="m1", now=NOW, gate=None)
    second = record(desk, _answer(item, expect=EXPECT), machine="m1", now=NOW)
    expectation = desk.rootdir / "expectations" / f"{second['key']}.json"
    expectation.rename(desk.rootdir / "parked.json")  # arrives later
    apply(desk, machine="m1", now=NOW, gate=None)  # the same at as the first's mark
    assert desk.applied[second["key"]] == {"at": NOW, "after": first["key"]}
    current = desk.items[item["id"]]
    desk.items[item["id"]] = {**current, "last_response": {**current["last_response"], "key": first["key"]}}  # stale
    (desk.rootdir / "parked.json").rename(expectation)
    assert apply(desk, machine="m1", now=NOW, gate=None)["events"] == []
    assert not (desk.rootdir / "expectations-settled" / f"{second['key']}.json").exists()  # it waits
    desk.items[item["id"]] = current  # the item file catches up
    apply(desk, machine="m1", now=NOW, gate=None)
    assert desk.items[item["id"]]["expectation"]["key"] == second["key"]


def test_a_later_answer_supersedes_whatever_the_clocks_say(desk):
    item = _raise(desk)["item"]
    mine = respond(desk, _answer(item, "respond", text="Wait."), machine="m1", now="2026-11-10T09:00:00Z", gate=None)
    again = _raise(desk, ask="Approve the merge now.")["item"]
    respond(desk, _answer(again), machine="m1", now="2026-11-10T08:00:00Z", gate=None)  # another machine, behind
    record(desk, _answer(item, "respond", text="Wait.", expect=EXPECT), machine="m1", now=NOW)  # arrives late
    apply(desk, machine="m1", now="2026-11-10T07:00:00Z", gate=None)  # a clock behind the first
    settled = desk.rootdir / "expectations-settled" / f"{mine['key']}.json"
    assert json.loads(settled.read_text()) == {"settled": "superseded"}


def test_a_mark_with_no_after_leaves_the_expectation_waiting(desk):
    item = _raise(desk)["item"]
    mine = respond(desk, _answer(item, "respond", text="Wait."), machine="m1", now=NOW, gate=None)
    again = _raise(desk, ask="Approve the merge now.")["item"]
    other = respond(desk, _answer(again), machine="m1", now=NOW, gate=None)
    mark = desk.rootdir / "applied" / f"{other['key']}.json"
    mark.write_text(json.dumps({"at": NOW}))  # as an older version wrote it
    record(desk, _answer(item, "respond", text="Wait.", expect=EXPECT), machine="m1", now=NOW)
    apply(desk, machine="m1", now=NOW, gate=None)
    assert not (desk.rootdir / "expectations-settled" / f"{mine['key']}.json").exists()


def test_a_chain_of_several_answers_leads_back_to_a_superseded_one(desk):
    item = _raise(desk)["item"]
    mine = respond(desk, _answer(item, "respond", text="Wait."), machine="m1", now=NOW, gate=None)
    for n in range(3):  # three answers after it, each re-raised first
        again = _raise(desk, ask=f"Approve the merge now ({n}).")["item"]
        respond(desk, _answer(again, "respond", text=f"Not yet {n}."), machine="m1", now=NOW, gate=None)
    record(desk, _answer(item, "respond", text="Wait.", expect=EXPECT), machine="m1", now=NOW)
    apply(desk, machine="m1", now=NOW, gate=None)
    settled = desk.rootdir / "expectations-settled" / f"{mine['key']}.json"
    assert json.loads(settled.read_text()) == {"settled": "superseded"}


def test_a_cycle_in_the_marks_ends_the_walk(desk):
    item = _raise(desk)["item"]
    mine = respond(desk, _answer(item, "respond", text="Wait."), machine="m1", now=NOW, gate=None)
    again = _raise(desk, ask="Approve the merge now.")["item"]
    other = respond(desk, _answer(again), machine="m1", now=NOW, gate=None)
    applied = desk.rootdir / "applied"
    (applied / f"{other['key']}.json").write_text(json.dumps({"at": NOW, "after": "x"}))  # hand-made: other -> x -> other
    (applied / "x.json").write_text(json.dumps({"at": NOW, "after": other["key"]}))
    record(desk, _answer(item, "respond", text="Wait.", expect=EXPECT), machine="m1", now=NOW)
    apply(desk, machine="m1", now=NOW, gate=None)  # returns
    assert not (desk.rootdir / "expectations-settled" / f"{mine['key']}.json").exists()


def test_a_replay_after_a_crash_keeps_the_answer_it_replaced(desk):
    item = _raise(desk)["item"]
    first = respond(desk, _answer(item, "later", until="2026-11-11T06:00:00Z"), machine="m1", now=NOW, gate=None)
    second = respond(desk, _answer(item), machine="m1", now=NOW, gate=None)
    assert desk.items[item["id"]]["last_response"]["after"] == first["key"]
    mark = desk.rootdir / "applied" / f"{second['key']}.json"
    mark.unlink()  # a crash between the item write and the mark
    apply(desk, machine="m1", now=NOW, gate=None)
    assert json.loads(mark.read_text()) == {"at": NOW, "after": first["key"]}


def test_the_walk_reads_each_applied_mark_once_per_apply(desk, monkeypatch):
    from equerry import verbs

    item = _raise(desk)["item"]
    keys = [respond(desk, _answer(item, "respond", text="Wait."), machine="m1", now=NOW, gate=None)["key"]]
    for n in range(3):
        again = _raise(desk, ask=f"Approve the merge now ({n}).")["item"]
        keys.append(respond(desk, _answer(again, "respond", text=f"Not yet {n}."), machine="m1", now=NOW, gate=None)["key"])
    for key in keys[:3]:  # three late expectations on one chain
        (desk.rootdir / "expectations" / f"{key}.json").write_text(json.dumps({**EXPECT, "item": item["id"]}))
    read, real = [], verbs._applied
    monkeypatch.setattr(verbs, "_applied", lambda desk, key: read.append(key) or real(desk, key))
    apply(desk, machine="m1", now=NOW, gate=None)
    assert len(read) == len(set(read))  # each mark read once, whatever the number of expectations
    settled = desk.rootdir / "expectations-settled"
    assert all(json.loads((settled / f"{k}.json").read_text()) == {"settled": "superseded"} for k in keys[:3])


def test_an_answer_redone_after_a_crash_and_another_answer_is_not_applied_twice(desk):
    item = _raise(desk)["item"]
    respond(desk, _answer(item, "later", until="2026-11-11T06:00:00Z"), machine="m1", now=NOW, gate=None)
    crashed = respond(desk, _answer(item, "later", until="2026-11-12T06:00:00Z", at="2026-11-10T06:00:00Z"),
                      machine="m1", now=NOW, gate=None)
    (desk.rootdir / "applied" / f"{crashed['key']}.json").unlink()  # a crash before its mark
    newer = respond(desk, _answer(item, "later", until="2026-11-13T06:00:00Z", at="2026-11-10T05:59:00Z"),
                    machine="m1", now=NOW, gate=None)  # answered earlier: applied before the crashed one is redone
    assert desk.items[item["id"]]["last_response"]["key"] == newer["key"]
    assert desk.items[item["id"]]["remind_at"] == "2026-11-13T06:00:00Z"  # the crashed one did not win again
    assert desk.applied[newer["key"]]["after"] == crashed["key"]
