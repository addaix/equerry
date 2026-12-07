"""attempt hands an action out once per action and args, judges by the stricter verdict, and only on the desk's writer."""

import json

import pytest

from equerry import tools
from equerry.consent import Gate
from equerry.store import mk_desk
from equerry.verbs import NotWriterOfRecord, attempt, respond, submit

NOW = "2026-12-07T06:00:00Z"
ASK = {"title": "Open the PR", "ask": "Open it.", "why_now": "Tests pass.", "raised_by": "session:dev"}


@pytest.fixture
def desk(tmp_path):
    return mk_desk(tmp_path / "desk")


def _accepted(desk, *, ask="Open it.", args=None, gate=None):
    fields = {**ASK, "ask": ask, "dedupe_key": "k", "action_request": {"action": "open_pr", "args": args or {}}}
    item = submit(desk, fields, state="input-required", machine="m1", now=NOW, gate=gate or Gate())["item"]
    respond(desk, {"item": item["id"], "verb": "accept", "revision": item["revision"], "by": "principal",
                   "surface": "tap"}, machine="m1", now=NOW, gate=gate or Gate())
    return desk.items[item["id"]]


def _attempt(desk, item, by="session:a", **kw):
    return attempt(desk, item["id"], by=by, machine=kw.pop("machine", "m1"), now=NOW, **kw)


def test_the_same_actor_asking_twice_gets_it_once(desk):
    item = _accepted(desk)
    assert _attempt(desk, item)["ok"]
    again = _attempt(desk, item)
    assert not again["ok"] and "handed out" in again["reason"]


def test_a_re_accept_after_a_reworded_resubmit_runs_again_but_never_unknowingly(desk):
    item = _accepted(desk)
    first = _attempt(desk, item, by="session:a")
    assert first["ok"] and first["before"] == []
    reworded = _accepted(desk, ask="Please open it.")  # a new revision, and a new accept by the principal
    assert reworded["revision"] == 2
    out = _attempt(desk, reworded, by="session:b")
    assert out["ok"] and out["before"] == [{"at": NOW, "by": "session:a", "revision": 1}]
    assert not _attempt(desk, reworded, by="session:c")["ok"]  # but once per answer


def test_new_args_are_a_new_action(desk):
    item = _accepted(desk)
    assert _attempt(desk, item)["ok"]
    changed = _accepted(desk, args={"draft": True})
    assert _attempt(desk, changed, by="session:b")["ok"]


def test_a_stored_verdict_never_outlives_a_narrowing(desk):
    item = _accepted(desk)
    narrower = Gate(layers=[("host", {"reversible": "off"})])
    out = _attempt(desk, item, gate=narrower)
    assert not out["ok"] and out["events"][0]["data"]["reason"] == "off_by_consent"


def test_only_the_writer_the_desk_names_hands_actions_out_whatever_the_caller_says(desk, monkeypatch):
    monkeypatch.setenv("EQUERRY_MACHINE", "Mac.local")  # cleans to "mac"
    (desk.rootdir / "gate.json").write_text(json.dumps({"writer": "mac"}))
    item = _accepted(desk)
    monkeypatch.setenv("EQUERRY_MACHINE", "laptop")
    for gate in (None, Gate()):  # an explicit gate never drops the writer check
        elsewhere = _attempt(desk, item, machine="mac", gate=gate)  # the log label is not the machine
        assert not elsewhere["ok"] and "writer" in elsewhere["reason"]
    with pytest.raises(NotWriterOfRecord):
        submit(desk, {**ASK, "dedupe_key": "x"}, machine="mac", now=NOW, gate=None)
    monkeypatch.setenv("EQUERRY_MACHINE", "mac")
    assert _attempt(desk, item, machine="anything")["ok"]


def test_a_gated_desk_without_a_writer_hands_nothing_out(desk):
    item = _accepted(desk)
    (desk.rootdir / "gate.json").write_text(json.dumps({"table": "default"}))
    out = _attempt(desk, item)
    assert not out["ok"] and "writer of record" in out["reason"]


def test_something_odd_at_the_claims_path_refuses(desk, monkeypatch):
    import equerry.verbs as verbs
    item = _accepted(desk)

    def broken(self, key, doc):
        raise IsADirectoryError(key)  # a directory, or anything unreadable, where the claim goes

    monkeypatch.setattr(verbs.CreateOnceFiles, "add", broken)
    out = _attempt(desk, item)
    assert not out["ok"] and "handed out" in out["reason"]


def test_a_writer_that_is_not_a_machine_id_is_refused(desk):
    (desk.rootdir / "gate.json").write_text(json.dumps({"writer": "Not A Machine!"}))
    with pytest.raises(ValueError, match="writer"):
        tools.attempt("itm-x", by="session:a", rootdir=str(desk.rootdir))
