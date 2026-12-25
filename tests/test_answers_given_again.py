"""An answer given again after another one took its place, the decision clock after a ``later`` was replaced,
and an index rebuilt beside an item that cannot be read (#180)."""

import json

import pytest

from equerry.store import mk_desk
from equerry.telemetry import decisions, read_log
from equerry.verbs import apply, reindex, respond, submit

DAY = "2026-12-{:02d}T08:00:00Z"
ASK = {"title": "Pick one", "ask": "Pick one.", "why_now": "Today.", "raised_by": "session:tests", "dedupe_key": "pick"}


@pytest.fixture
def desk(tmp_path):
    return mk_desk(tmp_path)


def _raise(desk, **fields):
    return submit(desk, dict(ASK, **fields), state="input-required", machine="m1", now=DAY.format(1))["item"]


def _say(desk, item, verb, day, *, now=None, **fields):
    at = DAY.format(day)
    return respond(desk, {"item": item["id"], "revision": item["revision"], "verb": verb, "by": "principal",
                          "surface": "terminal", "at": at, **fields}, machine="m1", now=now or at)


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
