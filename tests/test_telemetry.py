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
    assert (row["revision"], row["latency_s"]) == (2, 30.0)  # from the revision, not the first submission
    assert row["action_class"] is None  # the revision left the class out: submit removed it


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
    assert stats["answered"] == 3 and stats["by_others"] == 0 and stats["latency_unknown"] == 0
    assert decision_stats([*rows, {**rows[0], "by": "session:other"}])["by_others"] == 1
    assert stats["by_class"]["reversible"] == {"answered": 1, "put_off": 0, "verbs": {"accept": 1}, "accept_rate": 1.0, "not_for_me": 0, "precision": None,
                                               "median_latency_s": 3.0, "quick_share": 1.0, "latency_unknown": 0}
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
    garbage = ["not an event", {"type": "equerry.item.revised", "subject": "x", "data": {"revision": "x", "patch": 5}},
               {"type": "equerry.item.responded", "data": {"item": ["x"], "verb": ["accept"], "revision": 1}},
               {"type": "equerry.item.routed", "subject": "x", "data": {"action_class": {"a": 1}}},
               {"type": "equerry.item.submitted", "data": {"item": "x"}}]
    submitted = {"type": "equerry.item.submitted", "time": "2026-12-06T09:00:00Z",
                 "data": {"item": {"id": "x", "revision": 1, "state": "input-required"}}}
    [row] = decisions([submitted, *garbage, *events])
    assert row["shown_at"] == "2026-12-06T09:00:00Z" and row["latency_s"] is None  # the answer's time is garbage
    empty = decision_stats([])
    assert empty["answered"] == 0 and empty["accept_rate"] is None and empty["median_latency_s"] is None


def test_the_tool_reads_the_desk(tmp_path):
    root = str(tmp_path / "desk")
    desk = mk_desk(root)
    _answer(desk, _item(desk, "a", "2026-12-06T09:00:00Z"), "accept", "2026-12-06T09:01:00Z")
    out = tools.decision_stats(rootdir=root, quick_seconds=120)
    assert out["ok"] and out["answered"] == 1 and out["quick_share"] == 1.0
    assert tools.decision_stats(rootdir=root, since="2026-12-07T00:00:00Z")["answered"] == 0
    missing = tmp_path / "typo"
    assert tools.decision_stats(rootdir=str(missing))["ok"] is False and not missing.exists()


def _ev(kind, time, subject="x", **data):
    return {"type": kind, "time": time, "subject": subject, "id": f"{kind}-{time}", "source": "/t", "data": data}


def test_the_clock_starts_when_the_item_is_put_before_the_principal():
    events = [_ev("equerry.item.submitted", "2026-12-06T09:00:00Z", item={"id": "x", "revision": 1, "state": "submitted"}),
              _ev("equerry.item.state_changed", "2026-12-06T11:00:00Z", **{"from": "submitted", "to": "input-required"}),
              _ev("equerry.item.responded", "2026-12-06T11:00:04Z", item="x", verb="accept", revision=1, by="principal",
                  surface="tap", idempotency_key="k1")]
    [row] = decisions(events)
    assert (row["shown_at"], row["latency_s"]) == ("2026-12-06T11:00:00Z", 4.0)


def test_later_restarts_the_clock_and_is_counted_apart(desk):
    item = _item(desk, "l", "2026-12-06T09:00:00Z")
    _answer(desk, item, "later", "2026-12-06T09:00:05Z", until="2026-12-07T09:00:00Z")
    _answer(desk, item, "accept", "2026-12-07T09:00:03Z")
    rows = decisions(read_log(desk))
    assert [(r["verb"], r["latency_s"]) for r in rows] == [("later", 5.0), ("accept", 3.0)]
    stats = decision_stats(rows)
    assert (stats["answered"], stats["put_off"], stats["accept_rate"]) == (1, 1, 1.0)
    assert stats["longest_accept_run"] == 1


def test_a_surface_clock_slightly_behind_counts_as_zero(desk):
    item = _item(desk, "k", "2026-12-06T09:00:10Z")
    _answer(desk, item, "accept", "2026-12-06T09:00:08Z")
    [row] = decisions(read_log(desk))
    assert row["latency_s"] == 0.0
    far = [{**e, "data": {**e["data"], "at": "2026-12-06T08:00:00Z"}} if e["type"] == "equerry.item.responded" else e
           for e in read_log(desk)]
    assert decisions(far)[0]["latency_s"] is None and decision_stats(decisions(far))["latency_unknown"] == 1


def test_since_keeps_the_clock_of_an_item_shown_before_it(desk):
    item = _item(desk, "k", "2026-12-06T09:00:00Z")
    _answer(desk, item, "accept", "2026-12-06T10:00:00Z")
    stats = decision_stats(decisions(read_log(desk)), since="2026-12-06T09:30:00Z")
    assert stats["answered"] == 1 and stats["median_latency_s"] == 3600.0


def test_a_replay_under_another_machine_counts_once(desk):
    item = _item(desk, "k", "2026-12-06T09:00:00Z")
    _answer(desk, item, "accept", "2026-12-06T09:00:05Z")
    events = list(read_log(desk))
    replay = [{**e, "source": "/equerry/desk/m2"} for e in events if e["type"] == "equerry.item.responded"]
    assert len(decisions([*events, *replay])) == 1


def test_runs_follow_moments_not_text():
    rows = [{"verb": "accept", "answered_at": "2026-12-06T09:30:00Z"}, {"verb": "ignore", "answered_at": "2026-12-06T10:00:00Z"},
            {"verb": "accept", "answered_at": "2026-12-06T10:30:00+02:00"}]  # 08:30 UTC: the first
    from equerry.telemetry import _moment
    ordered = sorted(rows, key=lambda r: _moment(r["answered_at"]))
    assert longest_accept_run(ordered) == 2


def test_a_dismissal_that_says_not_for_me_is_counted_apart_and_gives_the_precision(desk):
    items = [_item(desk, k, "2026-12-06T09:00:00Z") for k in "abcd"]
    _answer(desk, items[0], "accept", "2026-12-06T09:00:10Z")
    _answer(desk, items[1], "ignore", "2026-12-06T09:00:20Z")  # a dismissal: it was for me, I just do not act
    _answer(desk, items[2], "ignore", "2026-12-06T09:00:30Z", args={"reason": "not_for_me"})
    _answer(desk, items[3], "later", "2026-12-06T09:00:40Z", until="on_change")
    assert [r["reason"] for r in decisions(read_log(desk))] == [None, None, "not_for_me", None]
    stats = decision_stats(decisions(read_log(desk)))
    assert stats["not_for_me"] == 1 and stats["answered"] == 3 and stats["precision"] == 0.667  # a later decides nothing


def test_precision_is_unknown_without_answers(desk):
    assert decision_stats([])["precision"] is None and decision_stats([])["not_for_me"] == 0


def test_precision_is_unknown_until_some_answer_carries_the_label(desk):
    item = _item(desk, "a", "2026-12-06T09:00:00Z")
    _answer(desk, item, "accept", "2026-12-06T09:00:10Z")
    stats = decision_stats(decisions(read_log(desk)))
    assert stats["answered"] == 1 and stats["precision"] is None  # 1.0 here would measure nothing


def test_a_reason_is_read_only_from_a_dismissal(desk):
    item = _item(desk, "a", "2026-12-06T09:00:00Z")
    _answer(desk, item, "accept", "2026-12-06T09:00:10Z", args={"reason": "zzz"})
    assert [r["reason"] for r in decisions(read_log(desk))] == [None]


def test_a_clean_window_shows_a_real_precision_once_the_label_exists_anywhere(desk):
    old = _item(desk, "old", "2026-11-01T09:00:00Z")
    _answer(desk, old, "ignore", "2026-11-01T09:00:10Z", args={"reason": "not_for_me"})  # the label exists, before the window
    new = [_item(desk, k, "2026-12-06T09:00:00Z") for k in "ab"]
    _answer(desk, new[0], "accept", "2026-12-06T09:00:10Z")
    _answer(desk, new[1], "ignore", "2026-12-06T09:00:20Z")
    stats = decision_stats(decisions(read_log(desk)), since="2026-12-01T00:00:00Z")
    assert stats["answered"] == 2 and stats["not_for_me"] == 0 and stats["precision"] == 1.0  # a real 100%, not unknown
    assert stats["by_surface"]["tap"]["precision"] == 1.0 and stats["by_class"]["unclassified"]["precision"] == 1.0


def test_a_surface_that_never_carried_the_label_has_no_precision(desk):
    old = _item(desk, "old", "2026-11-01T09:00:00Z")
    _answer(desk, old, "ignore", "2026-11-01T09:00:10Z", args={"reason": "not_for_me"})  # on the tap surface
    new = _item(desk, "new", "2026-12-06T09:00:00Z")
    _answer(desk, new, "accept", "2026-12-06T09:00:10Z", surface="voice")
    stats = decision_stats(decisions(read_log(desk)), since="2026-12-01T00:00:00Z")
    assert stats["precision"] == 1.0 and stats["by_surface"]["voice"]["precision"] is None
