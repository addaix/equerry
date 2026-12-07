"""attempt hands an action out once per action and args, judges by the stricter verdict, and only on the desk's writer."""

import json

import pytest

from equerry import tools
from equerry.consent import Gate
from equerry.store import mk_desk
from equerry.verbs import attempt, respond, submit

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


def test_a_wording_only_resubmit_does_not_hand_the_action_out_again(desk):
    item = _accepted(desk)
    assert _attempt(desk, item, by="session:a")["ok"]
    reworded = _accepted(desk, ask="Please open it.")
    assert reworded["revision"] == 2
    out = _attempt(desk, reworded, by="session:b")
    assert not out["ok"] and "handed out" in out["reason"]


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


def test_only_the_writer_the_gate_names_hands_actions_out(desk):
    (desk.rootdir / "gate.json").write_text(json.dumps({"writer": "mac"}))
    item = _accepted(desk)
    elsewhere = _attempt(desk, item, machine="laptop")
    assert not elsewhere["ok"] and "writer" in elsewhere["reason"]
    assert _attempt(desk, item, machine="mac")["ok"]


def test_a_writer_that_is_not_a_machine_id_is_refused(desk):
    (desk.rootdir / "gate.json").write_text(json.dumps({"writer": "Not A Machine!"}))
    with pytest.raises(ValueError):
        tools.attempt("itm-x", by="session:a", rootdir=str(desk.rootdir))
