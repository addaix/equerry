"""The decision baseline: latency from the revision shown, classes, runs of accepts."""

import pytest

from equerry import tools
from equerry.store import mk_desk
from equerry.telemetry import decision_stats, decisions, longest_accept_run, read_log
from equerry.verbs import respond, submit

ASK = {"title": "t", "ask": "a", "why_now": "w", "raised_by": "session:s"}


@pytest.fixture
def desk(tmp_path):
    return mk_desk(tmp_path / "desk")


def _item(desk, key, now, **fields):
    return submit(desk, {**ASK, "dedupe_key": key, **fields}, state="input-required", machine="m1", now=now)["item"]


def _answer(desk, item, verb, at, *, revision=1, by="principal", surface="tap", **extra):
    inv = {"item": item["id"], "verb": verb, "revision": revision, "by": by, "surface": surface, "at": at, **extra}
    return respond(desk, inv, machine="m1", now=at)


def test_latency_runs_from_the_revision_the_principal_saw(desk):
    _item(desk, "k", "2026-12-06T09:00:00Z", action_class="publish")
    item2 = submit(desk, {**ASK, "dedupe_key": "k", "ask": "a changed ask"}, state="input-required",
                   machine="m1", now="2026-12-06T10:00:00Z")["item"]
    assert item2["revision"] == 2
    _answer(desk, item2, "accept", "2026-12-06T10:00:30Z", revision=2)
    [row] = decisions(read_log(desk))
    assert (row["revision"], row["latency_s"], row["action_class"]) == (2, 30.0, "publish")


def test_stats_by_class_and_surface_and_only_the_principals_answers(desk):
    a = _item(desk, "a", "2026-12-06T09:00:00Z", action_class="reversible")
    b = _item(desk, "b", "2026-12-06T09:00:00Z", action_class="publish")
    c = _item(desk, "c", "2026-12-06T09:00:00Z")
    d = _item(desk, "d", "2026-12-06T09:00:00Z", action_class="reversible")
    _answer(desk, a, "accept", "2026-12-06T09:00:03Z")
    _answer(desk, b, "ignore", "2026-12-06T09:10:00Z", surface="voice")
    _answer(desk, c, "accept", "2026-12-06T09:20:00Z")
    _answer(desk, d, "accept", "2026-12-06T09:30:00Z", by="session:bot")  # refused: never in the log
    rows = decisions(read_log(desk))
    stats = decision_stats(rows)
    assert stats["answered"] == 3 and stats["by_others"] == 0
    assert decision_stats([*rows, {**rows[0], "by": "session:other"}])["by_others"] == 1
    assert stats["by_class"]["reversible"] == {"answered": 1, "verbs": {"accept": 1}, "accept_rate": 1.0,
                                               "median_latency_s": 3.0, "quick_share": 1.0}
    assert stats["by_class"]["publish"]["accept_rate"] == 0.0
    assert stats["by_class"]["unclassified"]["answered"] == 1
    assert stats["by_surface"]["voice"]["answered"] == 1
    assert stats["quick_share"] == round(1 / 3, 3)


def test_the_longest_run_of_accepts():
    verbs = ["accept", "accept", "ignore", "accept", "accept", "accept", "later"]
    assert longest_accept_run({"verb": v} for v in verbs) == 3
    assert longest_accept_run([]) == 0


def test_unknown_times_give_no_latency_and_an_empty_log_gives_none():
    events = [{"type": "equerry.item.responded", "subject": "x", "time": "garbage",
               "data": {"item": "x", "verb": "accept", "revision": 1, "by": "principal", "surface": "tap"}}]
    [row] = decisions([*events, "not an event", {"type": "equerry.item.revised", "data": {"revision": "x", "patch": "?"}}])
    assert row["latency_s"] is None
    empty = decision_stats([])
    assert empty["answered"] == 0 and empty["accept_rate"] is None and empty["median_latency_s"] is None


def test_the_tool_reads_the_desk(tmp_path):
    root = str(tmp_path / "desk")
    desk = mk_desk(root)
    _answer(desk, _item(desk, "a", "2026-12-06T09:00:00Z"), "accept", "2026-12-06T09:01:00Z")
    out = tools.decision_stats(rootdir=root, quick_seconds=120)
    assert out["answered"] == 1 and out["quick_share"] == 1.0
    assert tools.decision_stats(rootdir=root, since="2026-12-07T00:00:00Z")["answered"] == 0
