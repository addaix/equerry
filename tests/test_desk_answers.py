"""Answers the desk could not take: an item file that does not read, a narrowed answer list, ``later`` until it changes."""

import json
import os
import time
from datetime import datetime, timezone

import pytest

import equerry
from equerry.consent import Gate
from equerry.events import EventLog
from equerry.items import get_item, open_items
from equerry.store import file_name, mk_desk
from equerry.verbs import UNREADABLE_GRACE_S, apply, record, respond, submit

NOW = "2026-12-07T06:00:00Z"
AT = datetime(2026, 12, 7, 6, tzinfo=timezone.utc)
ALL = ["accept", "edit", "respond", "ignore", "later"]


@pytest.fixture
def desk(tmp_path):
    return mk_desk(tmp_path / "desk")


def _raise(desk, key="k", *, gate=None, state="input-required", **extra):
    fields = {"title": "Merge it", "ask": "Approve the merge.", "why_now": "CI is green.", "raised_by": "session:ci",
              "dedupe_key": key, **extra}
    return submit(desk, fields, state=state, machine="m1", now=NOW, gate=gate)["item"]


def _answer(item, verb="accept", **extra):
    return {"item": item["id"], "verb": verb, "revision": item["revision"], "by": "principal", "surface": "tap", **extra}


def _refusals(desk):
    return [e for e in EventLog(desk.rootdir / "events", machine="m1").read() if e["type"] == "equerry.item.refused"]


# --- an item file that does not read ------------------------------------------------------------

BROKEN = {"cut short": b'{"id": "itm', "not text": b"\xff\xfe\x00", "not an object": b"[1, 2]", "null": b"null", "too deep": b"[" * 200_000,
          **{name: json.dumps({"id": "itm-x", "state": "input-required", "revision": 1, **bad}).encode() for name, bad in {
              "state of another type": {"state": ["input-required"]}, "revision of another type": {"revision": None},
              "half a revision": {"revision": 1.5}, "last_response of another type": {"last_response": "accept"},
              "no answers": {"allowed_responses": None}, "owner of another type": {"owner": ["x"]},
              "half a character": {"title": "\ud83d"}}.items()},
          "empty": b"{}", "no state": b'{"id": "itm-x", "revision": 1}', "no revision": b'{"id": "itm-x", "state": "input-required"}'}


def _break(desk, item, content, *, age=0):
    path = desk.items.rootdir / file_name(item["id"])
    whole = path.read_bytes()
    path.write_bytes(content)
    os.utime(path, (time.time() - age,) * 2)
    return path, whole


@pytest.mark.parametrize("content", BROKEN.values(), ids=BROKEN)
def test_one_item_that_does_not_read_does_not_stop_the_other_answers(desk, content):
    bad, good = _raise(desk, "a"), _raise(desk, "b")
    for item, at in ((bad, "2026-12-07T06:00:01Z"), (good, "2026-12-07T06:00:02Z")):
        record(desk, _answer(item, at=at), machine="m1")
    path, _ = _break(desk, bad, content)
    apply(desk, machine="m1", now=NOW)
    assert get_item(desk, good["id"])["state"] == "completed"
    assert path.read_bytes() == content  # never written over


@pytest.mark.parametrize("content", BROKEN.values(), ids=BROKEN)
def test_its_answer_waits_and_applies_once_the_file_reads_again(desk, content):
    item = _raise(desk)
    record(desk, _answer(item), machine="m1")
    path, whole = _break(desk, item, content)
    out = apply(desk, machine="m1", now=NOW)
    assert (out["applied"], out["events"], _refusals(desk)) == ([], [], []) and len(out["waiting"]) == 1
    path.write_bytes(whole)
    assert len(apply(desk, machine="m1", now=NOW)["applied"]) == 1
    assert get_item(desk, item["id"])["state"] == "completed"


@pytest.mark.parametrize("odd", [{"revision": 1.0}, {"last_response": None}, {"last_response": []}, {"owner": None}, {"owner": 3}, {"owner": True},
                                 {"allowed_responses": "accept"}, {"allowed_responses": {"accept": 1}}, {"id": None},
                                 {"expectation": None}, {"expectation": "soon"}], ids=str)
def test_an_odd_item_that_can_still_be_answered_is(desk, odd):
    """What a hand edit or another program may write, and an answer never needed otherwise."""
    item = _raise(desk)
    path = desk.items.rootdir / file_name(item["id"])
    path.write_text(json.dumps({**json.loads(path.read_text()), **odd}))
    out = respond(desk, _answer(item, expect={"text": "It builds.", "check_at": "2026-12-08T06:00:00Z"}), machine="m1", now=NOW)
    assert (out["waiting"], out["refused"]) == (False, None)
    after = json.loads(path.read_text())
    assert after["state"] == "completed"
    assert apply(desk, machine="m1", now=NOW)["waiting"] == []


def _damage(desk, item, **odd):
    path = desk.items.rootdir / file_name(item["id"])
    doc = {**json.loads(path.read_text()), **odd}
    path.write_text(json.dumps({k: v for k, v in doc.items() if v != "absent"}))
    return path


@pytest.mark.parametrize("lost", ["revision", "by", "at"])
def test_an_answer_that_lost_a_field_on_its_item_stops_no_other_expectation(desk, lost):
    expect = {"text": "It builds.", "check_at": "2026-12-08T06:00:00Z"}
    odd, good = _raise(desk, "a"), _raise(desk, "b")
    for item in (odd, good):
        respond(desk, _answer(item), machine="m1", now=NOW)
    last = get_item(desk, odd["id"])["last_response"]
    _damage(desk, odd, last_response={k: v for k, v in last.items() if k != lost})
    for item in (odd, good):
        record(desk, _answer(item, expect=expect), machine="m1")
    apply(desk, machine="m1", now=NOW)
    apply(desk, machine="m1", now=NOW)
    assert get_item(desk, good["id"])["expectation"]["text"] == "It builds."
    assert len(_refusals(desk)) == 1  # said once


@pytest.mark.parametrize("odd, attached", [({"id": "itm-other"}, True), ({"expectation": "soon"}, True), ({"expectation": ["x"]}, True),
                                           ({"id": "absent"}, False), ({"id": None}, False)], ids=str)
def test_an_expectation_goes_to_the_item_its_answer_names(desk, odd, attached):
    item = _raise(desk)
    respond(desk, _answer(item), machine="m1", now=NOW)
    path = _damage(desk, item, **odd)
    record(desk, _answer(item, expect={"text": "It builds.", "check_at": "2026-12-08T06:00:00Z"}), machine="m1")
    [event] = apply(desk, machine="m1", now=NOW)["events"]
    assert event["subject"] == item["id"]
    assert event["type"] == ("equerry.item.annotated" if attached else "equerry.item.refused")
    after = json.loads(path.read_text()).get("expectation")
    assert (isinstance(after, dict) and after["text"] == "It builds.") is attached


def test_an_item_file_that_cannot_be_opened_waits_too(desk):
    item = _raise(desk)
    path = desk.items.rootdir / file_name(item["id"])
    path.rename(desk.rootdir / "away")
    path.mkdir()  # reading it is an OSError
    out = respond(desk, _answer(item), machine="m1", now=NOW)
    assert (out["waiting"], out["events"]) == (True, [])


def test_the_answers_to_one_item_stay_in_order_when_its_file_reads_again_meanwhile(desk, monkeypatch):
    item = _raise(desk)
    for day in ("08", "20"):
        record(desk, _answer(item, "later", until=f"2026-12-{day}T06:00:00Z", at=f"2026-12-07T06:00:{day}Z"), machine="m1")
    real, reads = type(desk.items).get_versioned, []

    def once(self, key):
        reads.append(key)
        if len(reads) == 1:
            raise ValueError("cut short")
        return real(self, key)
    with monkeypatch.context() as patch:
        patch.setattr(type(desk.items), "get_versioned", once)
        out = apply(desk, machine="m1", now=NOW)
    assert out["applied"] == [] and len(out["waiting"]) == 2
    assert len(apply(desk, machine="m1", now=NOW)["applied"]) == 2
    assert get_item(desk, item["id"])["remind_at"] == "2026-12-20T06:00:00Z"


def test_an_answer_that_waits_says_so_each_time_and_adds_nothing_to_the_log(desk):
    """The answer is the principal's and the file may be mended by hand: it is never marked applied, nor refused."""
    item = _raise(desk)
    _break(desk, item, BROKEN["cut short"], age=UNREADABLE_GRACE_S + 60)
    before = [p.read_bytes() for p in sorted((desk.rootdir / "events").rglob("*")) if p.is_file()]
    out = respond(desk, _answer(item), machine="m1", now=NOW)
    assert (out["waiting"], out["events"], out["refused"]) == (True, [], None)
    for _ in range(3):
        assert apply(desk, machine="m1", now=NOW)["waiting"] == [out["key"]]
    assert [p.read_bytes() for p in sorted((desk.rootdir / "events").rglob("*")) if p.is_file()] == before
    assert respond(desk, _answer(_raise(desk, "other")), machine="m1", now=NOW)["waiting"] is False


@pytest.mark.parametrize("content", BROKEN.values(), ids=BROKEN)
def test_an_expectation_on_an_item_that_does_not_read_waits_too(desk, content):
    bad, good = _raise(desk, "a"), _raise(desk, "b")
    expect = {"text": "It builds.", "check_at": "2026-12-08T06:00:00Z"}
    respond(desk, _answer(bad), machine="m1", now=NOW)
    record(desk, _answer(bad, expect=expect), machine="m1")
    _break(desk, bad, content)
    respond(desk, _answer(good, expect=expect), machine="m1", now=NOW)
    assert get_item(desk, good["id"])["expectation"]["text"] == "It builds."


def test_an_answer_to_an_item_that_does_not_exist_is_still_refused(desk):
    item = {"id": "itm-nope", "revision": 1}
    [event] = respond(desk, _answer(item), machine="m1", now=NOW)["events"]
    assert event["data"]["detail"] == "no such item"


# --- the answers an item takes, once its action is gone -------------------------------------------

def _off_then_plain(desk, **extra):
    """An item the gate routed ``off``, which its raiser then submits again with no action."""
    off = _raise(desk, state="submitted", gate=Gate(), action_request={"action": "set_secret", "args": {}})
    assert "accept" not in off["allowed_responses"]
    return _raise(desk, state="submitted", gate=Gate(), **extra)


def test_an_item_submitted_again_without_its_action_takes_every_answer(desk):
    item = _off_then_plain(desk)
    assert "consent" not in item and item.get("allowed_responses", ALL) == ALL
    respond(desk, _answer(item), machine="m1", now=NOW, gate=Gate())
    assert get_item(desk, item["id"])["state"] == "completed"


def test_it_takes_the_answers_its_raiser_names(desk):
    item = _off_then_plain(desk, allowed_responses=["accept", "ignore"])
    assert item["allowed_responses"] == ["accept", "ignore"]


def test_the_list_a_raiser_gave_an_item_no_gate_routed_stays(desk):
    """Only the gate's narrowing is taken back: a field left out of a plain resubmission is kept."""
    _raise(desk, gate=Gate(), allowed_responses=["accept", "ignore"])
    assert _raise(desk, gate=Gate(), title="Another title")["allowed_responses"] == ["accept", "ignore"]
    assert _raise(desk, gate=Gate(), ask="Another ask.")["allowed_responses"] == ["accept", "ignore"]


# --- later, until it changes ----------------------------------------------------------------------

def _listed(desk, **options):
    return [i["id"] for i in open_items(desk, now=AT, **options)]


def test_later_until_it_changes_hides_the_item_until_its_next_revision(desk):
    item = _raise(desk)
    respond(desk, _answer(item, "later", until="on_change"), machine="m1", now=NOW)
    stored = get_item(desk, item["id"])
    assert equerry.is_valid(stored, "Item") and stored["state"] == "input-required"
    assert _listed(desk) == [] and _listed(desk, include_later=True) == [item["id"]]
    _raise(desk, title="Only the title")  # nothing to decide again
    assert _listed(desk) == []
    _raise(desk, ask="Approve the merge, now with the fix.")
    assert _listed(desk) == [item["id"]]


def test_later_until_it_changes_replaces_an_earlier_date_and_a_later_date_replaces_it(desk):
    item = _raise(desk)
    respond(desk, _answer(item, "later", until="2026-12-07T05:00:00Z"), machine="m1", now=NOW)  # already back
    respond(desk, _answer(item, "later", until="on_change"), machine="m1", now=NOW)
    assert "remind_at" not in get_item(desk, item["id"]) and _listed(desk) == []
    respond(desk, _answer(item, "later", until="2026-12-07T05:30:00Z"), machine="m1", now=NOW)
    assert _listed(desk) == [item["id"]]


def test_later_with_no_until_leaves_the_item_listed(desk):
    item = _raise(desk)
    respond(desk, _answer(item, "later"), machine="m1", now=NOW)
    assert _listed(desk) == [item["id"]]


def test_a_replay_after_a_crash_writes_the_same_events(desk):
    item = _raise(desk)
    first = respond(desk, _answer(item, "later", until="on_change"), machine="m1", now=NOW)
    (desk.applied.rootdir / f"{first['key']}.json").rename(desk.rootdir / "mark-lost")
    again = apply(desk, machine="m1", now=NOW)
    assert again["events"] == first["events"] and _listed(desk) == []
