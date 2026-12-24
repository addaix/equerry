"""The repository and channel given to ``adopt`` are saved, and ``update`` follows them."""

import json
import subprocess

import pytest

import equerry.kit.adopt as adopt_mod
import equerry.kit.state as st
import equerry.kit.update as update_mod
from equerry.kit.adopt import run_adopt
from equerry.kit.update import run_update
from kit_support import make_home, make_source

KIT_URL = "https://github.com/addaix/equerry"


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def test_update_follows_the_channel_adopt_was_given(tmp_path, monkeypatch):
    repo = make_source(tmp_path / "v1")
    home = make_home(tmp_path)
    fetched = []

    def fake_fetch(url, ref, dest):
        fetched.append((url, ref))
        return repo

    monkeypatch.setattr(adopt_mod, "fetch_source", fake_fetch)
    monkeypatch.setattr(update_mod, "fetch_source", fake_fetch)
    assert run_adopt(home=home, url="https://example.org/kit", ref="main").status == "applied"
    run_update(home=home)
    assert fetched == [("https://example.org/kit", "main"), ("https://example.org/kit", "main")]


def test_an_explicit_ref_on_update_wins(tmp_path, monkeypatch):
    repo = make_source(tmp_path / "v1")
    home = make_home(tmp_path)
    fetched = []
    monkeypatch.setattr(update_mod, "fetch_source", lambda url, ref, dest: fetched.append(ref) or repo)
    run_adopt(home=home, source=repo)
    run_update(home=home, ref="next")
    assert fetched == ["next"]


def test_with_no_ref_adopt_and_update_follow_main(tmp_path):
    """The documented install, against a repository whose only branch is ``main``."""
    repo = make_source(tmp_path / "v1")
    if not (repo / ".git").exists():
        _git(repo, "init", "--quiet", "--initial-branch=main")
    _git(repo, "add", "--all")
    _git(repo, "-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "--quiet", "--allow-empty", "-m", "v1")
    home = make_home(tmp_path)
    outcome = run_adopt(home=home, url=str(repo))
    assert outcome.status == "applied", outcome.message
    assert st.load_state(st.layout(home))["channel"] == "main"
    assert run_update(home=home).status == "up-to-date"


MISSING = object()


@pytest.mark.parametrize(
    "saved, followed",
    [
        ({"channel": "stable", "source_url": None}, "main"),
        ({"channel": "stable", "source_url": KIT_URL}, "main"),
        ({"channel": "stable", "source_url": f"{KIT_URL}.git"}, "main"),
        ({"channel": None, "source_url": None}, "main"),
        ({"channel": "stable", "source_url": "https://example.org/kit"}, "stable"),  # another repository may have one
        ({"channel": "next", "source_url": KIT_URL}, "next"),
        ({"channel": "stable", "source_url": KIT_URL, "schema": 2}, "stable"),  # chosen since, with --ref
        ({"channel": "stable", "source_url": KIT_URL, "schema": 3}, "stable"),  # and from a later kit
        ({"channel": "stable", "source_url": KIT_URL, "schema": None}, "main"),
        ({"channel": "stable", "source_url": KIT_URL, "schema": "2"}, "stable"),  # damaged by hand
        ({"channel": "stable", "source_url": KIT_URL, "schema": 2.0}, "stable"),
        ({"channel": "stable", "source_url": KIT_URL, "schema": "two"}, "main"),
        ({"channel": "stable", "source_url": KIT_URL, "schema": -1}, "main"),
        ({"channel": "stable", "source_url": KIT_URL, "schema": MISSING}, "main"),
    ],
)
def test_the_default_earlier_installs_saved_is_followed_as_main(tmp_path, monkeypatch, saved, followed):
    repo = make_source(tmp_path / "v1")
    home = make_home(tmp_path)
    run_adopt(home=home, source=repo)
    state_file = st.layout(home).state_file
    written = {**json.loads(state_file.read_text()), "schema": 1, **saved}
    state_file.write_text(json.dumps({key: value for key, value in written.items() if value is not MISSING}))
    fetched = []
    monkeypatch.setattr(update_mod, "fetch_source", lambda url, ref, dest: fetched.append(ref) or repo)
    run_update(home=home, yes=True)
    assert fetched == [followed]
    st.edit_state(st.layout(home), lambda state: None)
    assert json.loads(state_file.read_text())["channel"] == followed, "it is saved, for whichever updater runs next"
    assert json.loads(state_file.read_text())["schema"] == (3 if saved.get("schema") == 3 else 2)


def test_a_stable_ref_given_to_adopt_is_followed(tmp_path):
    repo = make_source(tmp_path / "v1")
    home = make_home(tmp_path)
    run_adopt(home=home, source=repo, ref="stable")
    assert st.load_state(st.layout(home))["channel"] == "stable"
