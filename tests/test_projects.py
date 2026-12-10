"""Project cards and the registry: the schema file is the one source of truth, a card is untrusted input."""

import copy
from pathlib import Path

import pytest

from equerry import projects

EX = Path(__file__).parents[1] / "equerry" / "schemas" / "examples"


def _entry(name, aliases=(), **kw):
    return {"schema": "equerry/project-entry/v1", "name": name, "aliases": list(aliases),
            "repo": f"example-org/{name}", "status": "active", **kw}


def _write(dir_, entry):
    import yaml

    (dir_ / f"{entry['name']}.yaml").write_text(yaml.safe_dump(entry))


def test_example_card_is_valid():
    card = projects.load_card(EX / "project.card.yaml")
    assert card["name"] == "garden-plan"


def test_example_entry_is_valid():
    assert projects.load_entry(EX / "project.entry.yaml")["path"] == "$PP/ada-garden-plan"


def test_unknown_key_refused():
    card = projects.read_card_text((EX / "project.card.yaml").read_text())
    bad = {**card, "surprise": 1}
    with pytest.raises(projects.ProjectError, match="surprise"):
        projects.validate(bad)


def test_absolute_path_refused():
    for path in ("/Users/x/proj", "~/proj", "$PP/../etc"):
        with pytest.raises(projects.ProjectError):
            projects.validate({**_entry("a"), "path": path})
    for repo in ("owner/..", "owner/.", "owner/..."):
        with pytest.raises(projects.ProjectError):
            projects.validate({**_entry("a"), "repo": repo})


def test_shell_string_in_tools_refused():
    card = projects.read_card_text((EX / "project.card.yaml").read_text())
    bad = copy.deepcopy(card)
    bad["tools"] = [{"id": "correspond", "why": "x", "install": "uv tool install correspond"}]
    with pytest.raises(projects.ProjectError, match="install"):
        projects.validate(bad)
    bad["tools"] = ["uv tool install correspond"]
    with pytest.raises(projects.ProjectError):
        projects.validate(bad)


def test_duplicate_key_and_alias_refused():
    with pytest.raises(projects.ProjectError):
        projects.read_card_text("name: a\nname: b\n")
    with pytest.raises(projects.ProjectError):
        projects.read_card_text("a: &x 1\nb: *x\n")


def test_resolve_unique_by_name_and_alias(tmp_path):
    _write(tmp_path, _entry("alpha", ["first"]))
    _write(tmp_path, _entry("beta", ["Second One"]))
    reg = projects.load_registry(tmp_path)
    assert projects.resolve("alpha", reg)["name"] == "alpha"
    assert projects.resolve("second one", reg)["name"] == "beta"


def test_resolve_ambiguous_lists_candidates(tmp_path):
    _write(tmp_path, _entry("alpha", ["x"]))
    _write(tmp_path, _entry("beta", ["x"]))
    with pytest.raises(projects.ProjectError, match="alpha.*beta"):
        projects.resolve("x", projects.load_registry(tmp_path))


def test_resolve_none(tmp_path):
    _write(tmp_path, _entry("alpha"))
    with pytest.raises(projects.ProjectError, match="no project"):
        projects.resolve("zzz", projects.load_registry(tmp_path))


def test_path_derived_from_repo_when_omitted():
    assert projects.entry_path(_entry("alpha")) == "$PP/alpha"
    assert projects.entry_path({**_entry("alpha"), "path": "$PP/g/g_x"}) == "$PP/g/g_x"
