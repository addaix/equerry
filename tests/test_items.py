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
    a = {"id": "a", "severity": "fyi", "band": "risk", "created": "not a time"}
    b = {"id": "b", "severity": "fyi", "band": "risk", "created": "2026-12-01T00:00:00Z"}
    assert sorted([a, b], key=rank_key) == [b, a]  # same severity and band: the unknown time is last
    assert sorted([{"id": "u", "severity": "whatever"}, {"id": "f", "severity": "fyi"}], key=rank_key)[0]["id"] == "f"
    assert rank_key({"id": "s", "said": "a string, not a mapping"})  # no crash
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


def test_the_orders_hold_every_value_of_the_schema():
    from equerry.contract import schema
    from equerry.items import BAND_ORDER, SEVERITY_ORDER
    props = schema()["$defs"]["Item"]["properties"]
    assert set(SEVERITY_ORDER) == set(props["severity"]["enum"])
    assert set(BAND_ORDER) == set(props["band"]["enum"])


def test_only_items_awaiting_an_answer_are_listed(desk):
    asked = _put(desk, "asked")
    acting = _put(desk, "acting", action_request={"action": "open_pr", "args": {}})
    respond(desk, {"item": acting["id"], "verb": "accept", "revision": 1, "by": "principal", "surface": "tap"}, machine="m1")
    assert get_item(desk, acting["id"])["state"] == "working"
    pending = submit(desk, {**ASK, "dedupe_key": "pending"}, state="submitted", machine="m1")["item"]
    assert [i["id"] for i in open_items(desk, now=NOW)] == [asked["id"]]
    assert pending["id"] in {i["id"] for i in open_items(desk, now=NOW, states=frozenset({"submitted"}))}


@pytest.mark.parametrize("remind_at, held", [
    ("2026-12-06T13:00:00Z", True),
    ("2026-12-06T13:00:00+02:00", False),  # 11:00 UTC: already back
    ("2026-12-06T13:00:00", True),  # naive: UTC
    ("tomorrow", False),  # unreadable: shown, never hidden forever
])
def test_put_off_reads_times_as_moments(remind_at, held):
    from equerry.items import put_off
    assert put_off({"remind_at": remind_at}, now=NOW) is held
    assert put_off({"remind_at": remind_at}, now=NOW.replace(tzinfo=None)) is held  # a naive now is UTC


def test_a_bad_limit_or_a_bad_file_never_blinds_the_list(desk, tmp_path):
    item = _put(desk, "ok")
    (desk.items.rootdir / "garbage.json").write_text("[1, 2]")
    (desk.items.rootdir / "broken.json").write_text("{trunc")
    (desk.items.rootdir / "dir.json").mkdir()
    assert [i["id"] for i in open_items(desk, now=NOW)] == [item["id"]]
    with pytest.raises(ValueError):
        open_items(desk, limit=-1)
    with pytest.raises(ValueError):
        tools.list_items(rootdir=str(desk.rootdir), limit=-1)


def test_an_unreadable_item_is_said_without_the_desks_path(desk):
    from equerry.store import file_name
    (desk.items.rootdir / file_name("itm-bad")).write_text("{trunc")
    out = tools.get_item("itm-bad", rootdir=str(desk.rootdir))
    assert out["found"] is False and "cannot be read" in out["error"]
    assert str(desk.rootdir) not in out["error"]
    assert str(desk.rootdir) not in tools.get_item("itm-none", rootdir=str(desk.rootdir))["error"]


def test_reading_a_missing_desk_reports_it_and_creates_nothing(tmp_path):
    root = tmp_path / "typo-desk"
    listed = tools.list_items(rootdir=str(root))
    assert listed["ok"] is False and str(tmp_path) not in listed["error"]
    got = tools.get_item("x", rootdir=str(tmp_path / "typo2"))
    assert got["found"] is False and "no desk" in got["error"] and str(tmp_path) not in got["error"]
    assert list(tmp_path.iterdir()) == []
