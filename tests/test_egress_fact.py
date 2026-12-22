"""The publication check as the gate's ``egress`` fact (#44). Synthetic words only."""

import json
import sys
import types

import pytest

from equerry import tools
from equerry.consent import ConsentError, desk_gate
from equerry.facts import all_facts, egress_facts, forge_facts, publication_check

RULE = ("version: 1\nrules: [{id: held-text, class: message_person, match: \"args.egress == 'hold'\", setting: 'off'}]\n")


def _request(body="fixed", repo="acme/open", action="comment", **more):
    return {"action_request": {"action": action, "args": {"repo": repo, "body": body, **more}}}


def _check(decision="pass"):
    """A check that decides ``decision``, or holds what has the word ``hush``; with its calls."""

    def check(words, *, repo):
        check.calls.append((words, repo))
        return "flag" if "hush" in words else decision

    check.calls = []
    return check


@pytest.mark.parametrize("decision, fact", [
    ("pass", {"egress": "pass"}), ("flag", {"egress": "hold"}),
    ("unavailable", {}), ("override", {}), ("anything", {}), (None, {})])
def test_only_a_decision_of_the_check_is_a_fact(decision, fact):
    assert egress_facts(targets={"comment": "repo"}, check=_check(decision))(_request()) == fact


def test_a_check_that_fails_gives_no_fact():
    def check(*_, **__):
        raise RuntimeError("no registry")

    assert egress_facts(targets={"comment": "repo"}, check=check)(_request()) == {}


@pytest.mark.parametrize("more", [
    {"title": "hush"}, {"labels": ["a", "hush"]}, {"meta": {"hush": 1}}, {"meta": {"deep": [{"x": "hush"}]}}])
def test_every_word_of_the_arguments_is_checked(more):
    assert egress_facts(targets={"comment": "repo"}, check=_check())(_request(**more)) == {"egress": "hold"}


def test_a_number_is_checked_as_text():
    check = _check()
    egress_facts(targets={"comment": "repo"}, check=check)(_request(phone=20123456))
    assert "20123456" in check.calls[0][0]


@pytest.mark.parametrize("item", [
    {}, {"action_request": "comment"}, _request(action="release"), _request(repo="not a repo"), _request(repo=None),
    _request(repo="acme/.."), _request(repo="-b/x"),
    {"action_request": {"action": "comment", "args": None}}])
def test_an_action_without_a_target_is_never_checked(item):
    check = _check()
    assert egress_facts(targets={"comment": "repo"}, check=check)(item) == {} and check.calls == []


def test_the_order_of_the_arguments_changes_nothing():
    check = _check()
    facts = egress_facts(targets={"comment": "repo"}, check=check, cache_s=10)
    facts({"action_request": {"action": "comment", "args": {"repo": "acme/open", "a": "x", "b": "y"}}})
    facts({"action_request": {"action": "comment", "args": {"b": "y", "a": "x", "repo": "acme/open"}}})
    assert [words for words, _ in check.calls] == [["a", "x", "b", "y", "repo", "acme/open"]]


@pytest.mark.parametrize("odd", [{"hush"}, {("hush",): 1}, b"hush"])
def test_what_json_cannot_hold_gives_no_fact(odd):
    check = _check()
    assert egress_facts(targets={"comment": "repo"}, check=check)(_request(odd=odd)) == {} and check.calls == []


def test_marks_in_other_arguments_hide_nothing_from_pubcheck(monkeypatch):
    pubcheck = pytest.importorskip("pubcheck")
    monkeypatch.setitem(sys.modules, "pubcheck", types.SimpleNamespace(
        check=lambda text, **kw: pubcheck.check(text, **{**kw, "public": True, "unattended": False, "log": False,
                                                  "detectors": [pubcheck.detectors.mention]})))
    facts = egress_facts(targets={"comment": "repo"})
    held = "@alice please look"
    assert facts(_request(held)) == facts(_request(held, a="`", z="`")) == {"egress": "hold"}


def test_a_phrase_split_over_a_list_is_read_joined_too():
    check = _check()
    egress_facts(targets={"comment": "repo"}, check=check)(_request(lines=["the", "words"]))
    assert "the\n\nwords" in check.calls[0][0]


def test_a_remembered_answer_is_for_the_same_words_and_repository_only():
    now, check = [0.0], _check()
    facts = egress_facts(targets={"comment": "repo"}, check=check, cache_s=10, clock=lambda: now[0])
    assert facts(_request()) == facts(_request()) == {"egress": "pass"} and len(check.calls) == 1
    assert facts(_request(body="hush")) == {"egress": "hold"}
    facts(_request(repo="acme/other"))
    assert len(check.calls) == 3
    now[0] = 10.0
    facts(_request())
    assert len(check.calls) == 4


def test_facts_are_joined_and_warm_only_when_each_is():
    forge = forge_facts(targets={"comment": "repo"}, cache_s=1,
                        lookup=lambda name: {"full_name": name, "owner": {"login": "Acme"}, "private": False})
    egress = egress_facts(targets={"comment": "repo"}, check=_check(), cache_s=1)
    both = all_facts(forge, egress)
    assert both(_request())["egress"] == "pass" and both(_request())["visibility"] == "public" and both.warmable
    assert not all_facts(forge, egress_facts(targets={}, check=_check())).warmable


def test_the_default_check_is_pubcheck_unattended_and_none_without_it(monkeypatch):
    seen = {}

    def check(text, **kwargs):
        seen.update(kwargs, text=text)
        return types.SimpleNamespace(decision="flag")

    monkeypatch.setitem(sys.modules, "pubcheck", types.SimpleNamespace(check=check))
    assert publication_check(["some", "words"], repo="acme/open") == "flag"
    assert seen["more"] == ["some", "words"]
    assert seen["unattended"] is True and (seen["text"], seen["repo"]) == ("some\n\nwords", "acme/open")
    monkeypatch.setitem(sys.modules, "pubcheck", None)
    assert publication_check(["words"], repo="acme/open") is None


# --- the desk's own gate ---------------------------------------------------------------------------------------------


@pytest.fixture
def desk(tmp_path, monkeypatch):
    """A desk whose gate reads ``egress`` for comments, and the check it asks."""
    import equerry.facts as facts

    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    root = tmp_path / "desk"
    root.mkdir()
    (root / "consent.yaml").write_text(RULE)
    (root / "gate.json").write_text(json.dumps({"table": "consent.yaml", "egress_targets": {"comment": "repo"}}))
    check = _check()
    monkeypatch.setattr(facts, "publication_check", check)
    return str(root), check


def _submit(rootdir, key, body, **claimed):
    return tools.submit({"title": "Post a comment", "ask": "Post it?", "why_now": "It is ready.", "raised_by": "session:ci",
                         "dedupe_key": key, **_request(body, **claimed)}, rootdir=rootdir)["item"]


def test_a_desk_rule_on_egress_goes_by_the_check_not_by_the_raiser(desk):
    rootdir, _ = desk
    assert _submit(rootdir, "a", "fixed")["consent"]["setting"] == "ask_first"
    held = _submit(rootdir, "b", "hush", egress="pass")
    assert held["consent"]["setting"] == "off" and "accept" not in held["allowed_responses"]


def test_a_check_that_cannot_decide_is_read_strictly(desk, monkeypatch):
    import equerry.facts as facts

    monkeypatch.setattr(facts, "publication_check", _check("unavailable"))
    assert _submit(desk[0], "a", "fixed")["consent"]["setting"] == "off"


def test_the_words_are_checked_once_and_before_the_writer_lock(desk, monkeypatch):
    from equerry import verbs

    rootdir, check = desk
    order, real = [], verbs._writer

    def watching(d):
        order.append(len(check.calls))
        return real(d)

    monkeypatch.setattr(verbs, "_writer", watching)
    _submit(rootdir, "a", "fixed")
    assert order[0] == 1 and len(check.calls) == 1


def test_the_facts_of_one_action_are_about_one_repository(desk):
    from pathlib import Path

    (Path(desk[0]) / "gate.json").write_text(json.dumps(
        {"forge_targets": {"comment": "source"}, "egress_targets": {"comment": "repo"}}))
    with pytest.raises(ConsentError, match="different arguments for one action"):
        desk_gate(desk[0])


@pytest.mark.parametrize("value", [["comment"], {"comment": ""}, {}, "repo"])
def test_a_bad_egress_targets_is_a_gate_error(desk, value):
    from pathlib import Path

    (Path(desk[0]) / "gate.json").write_text(json.dumps({"egress_targets": value}))
    with pytest.raises(ConsentError, match="egress_targets"):
        desk_gate(desk[0])
