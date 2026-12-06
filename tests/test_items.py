"""The read half of the interface: open items ranked, put-off items held back, one item by id."""

import json
from datetime import datetime, timezone

import pytest

from equerry import tools
from equerry.items import get_item, open_items, rank_key
from equerry.store import mk_desk
from equerry.verbs import respond, submit

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
ASK = {"title": "t", "ask": "a", "why_now": "w", "raised_by": "session:s"}


@pytest.fixture
def desk(tmp_path):
    return mk_desk(tmp_path / "desk")


def _put(desk, key, **fields):
    return submit(desk, {**ASK, "dedupe_key": key, **fields}, state="input-required", machine="m1",
                  now="2026-12-06T08:00:00Z")["item"]


def test_ranked_by_severity_then_band_then_newest_claim(desk):
    fyi = _put(desk, "fyi", severity="fyi", band="decide")
    risk = _put(desk, "risk", severity="today", band="risk")
    decide_old = _put(desk, "old", severity="today", band="decide", said={"at": "2026-12-01T00:00:00Z", "basis": "b"})
    decide_new = _put(desk, "new", severity="today", band="decide", said={"at": "2026-12-05T00:00:00Z", "basis": "b"})
    assert [i["id"] for i in open_items(desk, now=NOW)] == [decide_new["id"], decide_old["id"], risk["id"], fyi["id"]]
    assert [i["id"] for i in open_items(desk, now=NOW, limit=2)] == [decide_new["id"], decide_old["id"]]


def test_unknown_values_sort_last_and_ties_are_stable():
    a = {"id": "a", "severity": "whatever", "created": "not a time"}
    b = {"id": "b", "severity": "fyi", "created": "2026-12-01T00:00:00Z"}
    assert sorted([a, b], key=rank_key) == [b, a]
    assert rank_key({"id": "x"}) < rank_key({"id": "y"})


def test_answered_items_leave_and_put_off_ones_wait_until_their_time(desk):
    done = _put(desk, "done")
    respond(desk, {"item": done["id"], "verb": "accept", "revision": 1, "by": "principal", "surface": "tap"}, machine="m1")
    later = _put(desk, "later")
    respond(desk, {"item": later["id"], "verb": "later", "revision": 1, "by": "principal", "surface": "tap",
                   "until": "2026-12-07T09:00:00Z"}, machine="m1")
    assert open_items(desk, now=NOW) == []
    assert [i["id"] for i in open_items(desk, now=NOW, include_later=True)] == [later["id"]]
    back = datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc)
    assert [i["id"] for i in open_items(desk, now=back)] == [later["id"]]
    assert get_item(desk, done["id"])["state"] == "completed"


def test_a_missing_item_names_its_id(desk):
    with pytest.raises(KeyError, match="itm-nope"):
        get_item(desk, "itm-nope")


def test_the_tools_read_the_same_desk(tmp_path):
    root = str(tmp_path / "desk")
    item = tools.submit({**ASK, "dedupe_key": "k"}, rootdir=root, machine="m1", state="input-required")["item"]
    assert [i["id"] for i in tools.list_items(rootdir=root)] == [item["id"]]
    assert tools.get_item(item["id"], rootdir=root)["item"]["title"] == "t"
    assert tools.get_item("itm-nope", rootdir=root)["found"] is False
    assert json.dumps(tools.list_items(rootdir=root, limit=1))  # JSON-ready, as every tool
