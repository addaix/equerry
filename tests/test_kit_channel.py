"""The repository and channel given to ``adopt`` are saved, and ``update`` follows them."""


import equerry.kit.adopt as adopt_mod
import equerry.kit.update as update_mod
from equerry.kit.adopt import run_adopt
from equerry.kit.update import run_update
from kit_support import make_home, make_source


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
