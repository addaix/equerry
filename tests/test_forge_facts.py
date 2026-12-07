"""Facts for the consent gate from the forge, never from the raiser (#44)."""

import json
import subprocess

import pytest

from equerry.consent import Gate, default_table, table_from
from equerry.facts import forge_facts, gh_lookup, repo_facts

REPOS = {
    "acme/site": {"full_name": "acme/site", "owner": {"login": "Acme"}, "visibility": "private", "private": True,
                  "default_branch": "main"},
    "acme/open": {"full_name": "acme/open", "owner": {"login": "Acme"}, "visibility": "public", "private": False,
                  "default_branch": "trunk"},
    "acme/inner": {"full_name": "acme/inner", "owner": {"login": "Acme"}, "visibility": "internal", "private": True},
    "acme/oldname": {"full_name": "acme/newname", "owner": {"login": "Acme"}, "private": True},  # a renamed repository
}


TARGETS = {"comment": "repo", "merge_pr": "target_repo"}


def lookup(name):
    return REPOS.get(name)


def test_the_facts_come_from_the_forges_answer():
    assert repo_facts("acme/site", lookup=lookup) == {
        "owner": "Acme", "repo": "acme/site", "visibility": "private", "default_branch": "main"}
    assert repo_facts("acme/open", lookup=lookup)["visibility"] == "public"
    assert repo_facts("acme/inner", lookup=lookup)["visibility"] == "internal"


def test_a_renamed_repository_is_known_by_the_name_the_forge_gives():
    facts = repo_facts("acme/oldname", lookup=lookup)
    assert facts["repo"] == "acme/newname" and facts["visibility"] == "private"  # derived from the private flag


@pytest.mark.parametrize("repo", ["", "nope", "a/b/c", "acme/missing", "../etc", None, 7, "acme/site; rm -rf", "acme/site\n", "../user", "acme/..", "./site"])
def test_whatever_cannot_be_resolved_is_left_out_never_guessed(repo):
    assert repo_facts(repo, lookup=lookup) == {}


def test_a_failing_or_garbled_lookup_is_no_facts_not_an_error():
    def boom(name):
        raise OSError("offline")

    assert repo_facts("acme/site", lookup=boom) == {}
    assert repo_facts("acme/site", lookup=lambda n: ["not", "a", "mapping"]) == {}
    assert repo_facts("acme/site", lookup=lambda n: {"owner": {"login": 3}, "visibility": "secret"}) == {}


def _table():
    return table_from({"version": 1, "own_orgs": ["acme"]}, base=default_table())


def _verdict(repo, claimed=None):
    gate = Gate(table=_table(), facts=forge_facts(targets=TARGETS, lookup=lookup))
    args = {"repo": repo, "body": "hi", **(claimed or {})}
    return gate.verdict({"action_request": {"action": "comment", "args": args}})


def test_the_gate_resolves_visibility_from_the_forge_so_a_claim_cannot_widen():
    assert _verdict("acme/site").setting == "allowed"  # private, own: comment_own
    assert _verdict("acme/open").setting != "allowed"  # public: comment_public
    assert _verdict("acme/open", claimed={"visibility": "private", "owner": "acme"}).setting != "allowed"


def test_an_unresolved_repository_leaves_the_gate_to_its_strictest_reading():
    assert _verdict("acme/missing").setting != "allowed"
    assert Gate(table=_table(), facts=forge_facts(targets=TARGETS, lookup=lookup)).verdict(
        {"action_request": {"action": "comment", "args": {"body": "no repo named"}}}).setting != "allowed"


def test_gh_lookup_runs_gh_api_with_a_bounded_call_and_reads_its_json(monkeypatch):
    seen = []

    def run(cmd, **kw):
        seen.append((cmd, kw))
        return subprocess.CompletedProcess(cmd, 0, json.dumps(REPOS["acme/site"]), "")

    monkeypatch.setattr(subprocess, "run", run)
    assert gh_lookup("acme/site")["visibility"] == "private"
    cmd, kw = seen[0]
    assert cmd[:3] == ["gh", "api", "repos/acme/site"] and kw["timeout"] > 0 and kw["check"] is False


@pytest.mark.parametrize("outcome", ["missing", "fail", "garbage", "timeout"])
def test_gh_lookup_never_raises(monkeypatch, outcome):
    def run(cmd, **kw):
        if outcome == "missing":
            raise FileNotFoundError("gh")
        if outcome == "timeout":
            raise subprocess.TimeoutExpired(cmd, 1)
        return subprocess.CompletedProcess(cmd, 1 if outcome == "fail" else 0, "not json" if outcome == "garbage" else "", "")

    monkeypatch.setattr(subprocess, "run", run)
    assert gh_lookup("acme/site") is None


def _facts_for(action, args):
    return forge_facts(targets=TARGETS, lookup=lookup)({"action_request": {"action": action, "args": args}})


def test_only_the_argument_an_action_names_as_its_target_is_looked_up():
    """A raiser naming an own private repo on an action aimed elsewhere must not widen it (review)."""
    assert _facts_for("comment", {"repo": "acme/site"})["visibility"] == "private"
    assert _facts_for("merge_pr", {"repo": "acme/site", "target_repo": "acme/open"})["visibility"] == "public"
    assert _facts_for("publish_page", {"repo": "acme/site", "target": "public-site"}) == {}  # unlisted action: none
    assert _facts_for("merge_pr", {"repo": "acme/site"}) == {}  # its own target argument is absent
    gate = Gate(table=_table(), facts=forge_facts(targets=TARGETS, lookup=lookup))
    assert gate.verdict({"action_request": {"action": "publish_page", "args": {"repo": "acme/site", "target": "public-site"}}}
                        ).setting != "allowed"


def test_the_targets_map_is_required():
    with pytest.raises(TypeError):
        forge_facts(lookup=lookup)


def test_a_cache_answers_a_repeat_within_its_time_failures_included():
    calls, now = [], [100.0]

    def counting(name):
        calls.append(name)
        return REPOS.get(name)

    facts = forge_facts(targets=TARGETS, lookup=counting, cache_s=60, clock=lambda: now[0])
    item = {"action_request": {"action": "comment", "args": {"repo": "acme/site"}}}
    assert facts(item) == facts(item) and calls == ["acme/site"]
    now[0] += 61
    facts(item)
    assert calls == ["acme/site", "acme/site"]  # expired: asked again
    missing = {"action_request": {"action": "comment", "args": {"repo": "acme/missing"}}}
    facts(missing), facts(missing)
    assert calls.count("acme/missing") == 1  # a failure is remembered too: not asked again inside the same call
    now[0] += 61
    facts(missing)
    assert calls.count("acme/missing") == 2


def test_no_cache_by_default():
    calls = []
    facts = forge_facts(targets=TARGETS, lookup=lambda n: calls.append(n) or REPOS.get(n))
    item = {"action_request": {"action": "comment", "args": {"repo": "acme/site"}}}
    facts(item), facts(item)
    assert len(calls) == 2
