"""An answer given again after another one took its place, the decision clock after a ``later`` was replaced,
and an index rebuilt beside an item that cannot be read (#180)."""

import json

import pytest

from equerry.contract import ValidationError
from equerry.store import mk_desk
from equerry.telemetry import decisions, read_log
from equerry.verbs import apply, idempotency_key, record, reindex, respond, submit

DAY = "2026-12-{:02d}T08:00:00Z"
ASK = {"title": "Pick one", "ask": "Pick one.", "why_now": "Today.", "raised_by": "session:tests", "dedupe_key": "pick"}


@pytest.fixture
def desk(tmp_path):
    return mk_desk(tmp_path)


def _raise(desk, **fields):
    return submit(desk, dict(ASK, **fields), state="input-required", machine="m1", now=DAY.format(1))["item"]


def _inv(item, verb, day, **fields):
    return {"item": item["id"], "revision": item["revision"], "verb": verb, "by": "principal", "surface": "terminal",
            "at": DAY.format(day), **fields}


def _say(desk, item, verb, day, *, now=None, **fields):
    return respond(desk, {**_inv(item, verb, day), **fields}, machine="m1", now=now or DAY.format(day))


def _last(desk, item):
    return desk.items[item["id"]].get("last_response") or {}


def test_an_answer_given_again_after_another_one_is_applied_again(desk):
    item = _raise(desk)
    _say(desk, item, "later", 2, until="on_change")
    _say(desk, item, "later", 3, until=DAY.format(4))
    assert _last(desk, item).get("until") != "on_change"
    again = _say(desk, item, "later", 5, until="on_change")
    assert again["created"] and [e["type"] for e in again["events"]] == ["equerry.item.responded"]
    assert _last(desk, item)["until"] == "on_change" and "remind_at" not in desk.items[item["id"]]
    for day in (6, 8):  # in turn, as often as the principal changes their mind
        _say(desk, item, "later", day, until=DAY.format(20))
        assert desk.items[item["id"]]["remind_at"] == DAY.format(20)
        assert _say(desk, item, "later", day, until="on_change", now=DAY.format(day))["events"] == []
        _say(desk, item, "later", day + 1, until="on_change")
        assert _last(desk, item)["until"] == "on_change"


def test_the_same_request_sent_twice_changes_nothing(desk):
    item = _raise(desk)
    _say(desk, item, "later", 2, until="on_change")
    _say(desk, item, "later", 3, until=DAY.format(9))
    late = _say(desk, item, "later", 2, until="on_change", now=DAY.format(4))  # the first one, sent once more
    assert (late["created"], late["events"], late["in_effect"]) == (False, [], False)
    assert desk.items[item["id"]]["remind_at"] == DAY.format(9)
    first = _say(desk, item, "later", 5, until="on_change")
    twice = _say(desk, item, "later", 5, until="on_change")
    assert first["created"] and not twice["created"] and twice["in_effect"] and twice["events"] == []
    tapped = _say(desk, item, "later", 6, until="on_change")  # it is in effect: nothing to apply
    assert not tapped["created"] and tapped["in_effect"] and len(list(desk.responses)) == 3


def test_an_answer_that_was_refused_and_would_be_allowed_now_is_applied(desk):
    item = _raise(desk, allowed_responses=["ignore", "later"])
    refused = _say(desk, item, "accept", 2)
    assert [e["type"] for e in refused["events"]] == ["equerry.item.refused"] and not refused["in_effect"]
    stored = desk.items[item["id"]]
    desk.items[item["id"]] = {**stored, "allowed_responses": ["accept", "later"]}
    again = _say(desk, item, "accept", 3)
    assert again["created"] and again["in_effect"]
    assert desk.items[item["id"]]["state"] == "completed"


def test_an_answer_refused_again_says_so_each_time(desk):
    item = _raise(desk, allowed_responses=["ignore", "later"])
    for day in (2, 3, 4):
        said = _say(desk, item, "accept", day)
        assert [e["type"] for e in said["events"]] == ["equerry.item.refused"] and not said["in_effect"]


def test_answers_given_again_replay_after_a_crash(desk):
    item = _raise(desk)
    _say(desk, item, "later", 2, until="on_change")
    _say(desk, item, "later", 3, until=DAY.format(4))
    key = _say(desk, item, "later", 5, until="on_change")["key"]
    before = desk.items[item["id"]]
    (desk.applied.rootdir / f"{key}.json").rename(desk.rootdir / "gone")
    out = apply(desk, machine="m1", now=DAY.format(6))
    assert out["applied"] == [key] and desk.items[item["id"]] == before


def _file(store, name):
    return next(p for p in store.rootdir.glob("*.json") if p.stem == name or name in p.read_text())


def test_an_older_answer_that_arrives_while_the_item_cannot_be_read_changes_nothing(desk):
    item = _raise(desk)
    _say(desk, item, "later", 2, until="on_change")
    _say(desk, item, "later", 5, until=DAY.format(20))
    path = _file(desk.items, item["id"])
    whole = path.read_text()
    path.write_text(whole[:20])
    late = _say(desk, item, "later", 3, until="on_change", now=DAY.format(6))
    assert (late["created"], late["in_effect"]) == (False, False)
    path.write_text(whole)
    apply(desk, machine="m1", now=DAY.format(7))
    assert desk.items[item["id"]]["remind_at"] == DAY.format(20)


def test_what_was_recorded_elsewhere_is_applied_before_an_answer_is_said_again(desk):
    item = _raise(desk)
    _say(desk, item, "later", 2, until="on_change")
    record(desk, _inv(item, "later", 3, until=DAY.format(20)), machine="m2", now=DAY.format(3))
    again = _say(desk, item, "later", 4, until="on_change")
    assert again["created"] and again["in_effect"] and _last(desk, item)["until"] == "on_change"


def test_an_answer_recorded_before_a_crash_does_not_undo_the_next_one(desk):
    item = _raise(desk)
    _say(desk, item, "later", 2, until="on_change")
    _say(desk, item, "later", 3, until=DAY.format(20))
    key = idempotency_key(item["id"], 1, "later", until="on_change")
    record(desk, _inv(item, "later", 5, until="on_change", idempotency_key=f"{key}-2"), machine="m1", now=DAY.format(5))
    said = _say(desk, item, "later", 6, until=DAY.format(20))
    assert said["created"] and said["in_effect"] and desk.items[item["id"]]["remind_at"] == DAY.format(20)


def test_an_answer_without_a_time_is_repeated_by_one_that_has_it(desk):
    item = _raise(desk)
    first = _inv(item, "later", 2, until="on_change")
    del first["at"]
    respond(desk, first, machine="m1", now=DAY.format(2))
    _say(desk, item, "later", 3, until=DAY.format(20))
    assert respond(desk, first, machine="m1", now=DAY.format(4))["in_effect"] is False  # sent twice, or said again?
    assert _say(desk, item, "later", 5, until="on_change")["in_effect"]


def test_an_answer_to_an_earlier_revision_is_not_in_effect(desk):
    item = _raise(desk)
    _say(desk, item, "later", 2, until="on_change")
    assert _raise(desk, ask="Pick one of three.")["revision"] == 2
    said = _say(desk, item, "later", 3, until="on_change")
    assert (said["created"], said["in_effect"]) == (False, False)


@pytest.mark.parametrize("key", ["", "k" * 300])
def test_reindex_goes_on_past_a_key_no_file_can_have(desk, key):
    good, odd = _raise(desk), _raise(desk, dedupe_key="odd")
    path = _file(desk.items, odd["id"])
    path.write_text(json.dumps(dict(json.loads(path.read_text()), dedupe_key=key)))
    del desk.dedupe["pick"]
    assert reindex(desk) == 1 and desk.dedupe["pick"] == {"item": good["id"]}


def test_a_request_sent_again_is_recorded_once_whatever_came_of_it(desk):
    item = _raise(desk, allowed_responses=["ignore", "later"])
    for _ in range(3):
        _say(desk, item, "accept", 2)
    assert len(list(desk.responses)) == 1
    _say(desk, item, "later", 3, until="on_change")
    _say(desk, item, "later", 4, until=DAY.format(20))
    second = _say(desk, item, "later", 5, until="on_change")
    _say(desk, item, "later", 6, until=DAY.format(20))
    late = _say(desk, item, "later", 5, until="on_change")  # the second one, sent once more
    assert (late["key"], late["created"], late["in_effect"]) == (second["key"], False, False)


def test_an_answer_recorded_and_not_applied_is_applied_when_it_is_sent_again(desk):
    item = _raise(desk)
    record(desk, _inv(item, "later", 2, until="on_change"), machine="m1", now=DAY.format(2))
    said = _say(desk, item, "later", 2, until="on_change")
    assert not said["created"] and said["in_effect"]
    assert [e["type"] for e in said["events"]] == ["equerry.item.responded"]


def test_a_key_of_the_caller_s_own_is_kept(desk):
    item = _raise(desk)
    _say(desk, item, "later", 2, until="on_change")
    _say(desk, item, "later", 3, until=DAY.format(20))
    said = _say(desk, item, "later", 4, until="on_change", idempotency_key="chosen-by-the-caller")
    assert said["key"] == "chosen-by-the-caller" and said["created"] and said["in_effect"]
    known = idempotency_key(item["id"], 1, "later", until="on_change")
    _say(desk, item, "later", 5, until=DAY.format(21))
    assert _say(desk, item, "later", 6, until="on_change", idempotency_key=known)["key"] == f"{known}-2"


@pytest.mark.parametrize("wrong", [{"surface": "nowhere"}, {"at": "today"}, {"expect": 3}, {"more": 1}])
def test_an_answer_that_is_not_valid_applies_nothing(desk, wrong):
    item = _raise(desk)
    _say(desk, item, "later", 2, until="on_change")
    record(desk, _inv(item, "later", 3, until=DAY.format(20)), machine="m2", now=DAY.format(3))
    with pytest.raises(ValidationError):
        _say(desk, item, "later", 4, until="on_change", now=DAY.format(4), **wrong)
    assert len(list(desk.applied)) == 1


def test_a_date_that_a_later_answer_replaced_does_not_start_the_clock(desk):
    item = _raise(desk)
    _say(desk, item, "later", 2, until=DAY.format(8))
    _say(desk, item, "later", 3, until="on_change")
    _say(desk, item, "accept", 10)
    row = [r for r in decisions(read_log(desk)) if r["verb"] == "accept"][0]
    assert row["shown_at"] == DAY.format(1)


def test_a_date_that_ran_out_before_the_next_later_still_starts_it(desk):
    item = _raise(desk)
    _say(desk, item, "later", 2, until=DAY.format(4))
    _say(desk, item, "later", 5, until="on_change")
    rows = {r["answered_at"]: r["shown_at"] for r in decisions(read_log(desk))}
    assert rows[DAY.format(5)] == DAY.format(4)


def test_the_order_of_the_events_of_one_answer_does_not_matter(desk):
    item = _raise(desk)
    _say(desk, item, "later", 2, until=DAY.format(8))
    _say(desk, item, "accept", 10)
    log = list(read_log(desk))
    i = next(i for i, e in enumerate(log) if e["type"] == "equerry.item.annotated")
    for events in (log, [*log[: i - 1], log[i], log[i - 1], *log[i + 1 :]], [*log[: i + 1], *log[i - 1 :]]):
        assert [r["shown_at"] for r in decisions(events) if r["verb"] == "accept"] == [DAY.format(8)]


def test_events_written_again_under_another_machine_change_no_clock(desk):
    item = _raise(desk)
    _say(desk, item, "later", 2, until=DAY.format(8))
    log = list(read_log(desk))
    again = [dict(e, source="/equerry/desk/m2") for e in log if e["type"] != "equerry.item.submitted"]
    _say(desk, item, "later", 3, until="on_change")
    _say(desk, item, "accept", 10)
    rows = decisions([*log, *again, *list(read_log(desk))[len(log) :]])
    assert [r["shown_at"] for r in rows if r["verb"] == "accept"] == [DAY.format(1)]


def test_reindex_goes_on_past_an_item_that_cannot_be_read(desk):
    good, bad = _raise(desk), _raise(desk, dedupe_key="other")
    path = next(p for p in desk.items.rootdir.glob("*.json") if json.loads(p.read_text())["id"] == bad["id"])
    path.write_text('{"id": "cut sh')
    del desk.dedupe["pick"]
    assert reindex(desk) == 2
    assert desk.dedupe["pick"] == {"item": good["id"]}
    assert desk.dedupe["other"] == {"item": bad["id"]}  # what it said of the item that cannot be read stays
    with pytest.raises(ValueError, match=bad["id"]):
        _raise(desk, dedupe_key="other")
    assert _raise(desk)["id"] == good["id"]
