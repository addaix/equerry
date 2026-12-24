"""The tool catalogue: the schema file is the one source of truth, and reading an entry runs nothing."""

import copy
import json
import os
import subprocess

import pytest
import yaml

from equerry import catalogue
from equerry.__main__ import main

TOOL = {"name": "example", "repo": "https://example.org/tool", "use": "An example.", "answers": ["an example is needed"],
        "install": ["example-install"], "uninstall": ["example-uninstall"], "installed_check": "example --version",
        "changes": {"skills": [], "agents": [], "hooks": [], "settings": [], "system_packages": [], "data": []},
        "vetted": {"version": "1.2", "date": "2026-12-01", "by": "a reviewer"}}


def _doc(*tools):
    return {"schema": "equerry/catalogue/v1", "tools": list(tools)}


def _file(path, *tools):
    path.write_text(yaml.safe_dump(_doc(*tools)))
    return path


def _with(where, value):
    entry = copy.deepcopy(TOOL)
    *parents, last = where.split("/")
    at = entry
    for key in parents:
        at = at[key]
    if value is None:
        del at[last]
    else:
        at[last] = value
    return entry


def test_the_shipped_catalogue_is_valid_and_asks_first():
    entries = catalogue.load()
    assert "printerkit" in [t["name"] for t in entries]
    assert {t["consent"] for t in entries} == {"ask_first"}
    assert "PreToolUse" in " ".join(catalogue.tool("printerkit")["changes"]["hooks"])


def test_installing_asks_first_by_the_consent_table():
    from equerry.consent import decide, default_table
    assert decide("install_tool", table=default_table()).setting == "ask_first"


@pytest.mark.parametrize("where, value", [
    ("changes/hooks", None), ("changes/system_packages", None), ("vetted", None), ("vetted/by", None), ("uninstall", None),
    ("consent", "allowed"), ("install", "example-install"), ("install", []), ("install", ["a\nb"]), ("install", ["a\n"]),
    ("install", ["a \u202eb"]), ("install", ["a\u200b"]), ("name", "example\n"), ("name", "../x"), ("repo", "http://example.org"),
    ("vetted/date", "2026-13-01"), ("vetted/version", 1.2), ("surprise", 1)])
def test_a_malformed_entry_is_refused(where, value):
    with pytest.raises(catalogue.CatalogueError) as refused:
        catalogue.validate(_doc(_with(where, value)))
    assert "example-install" not in str(refused.value)


@pytest.mark.parametrize("text", ["", "- 1", "tools: 5", "schema: equerry/catalogue/v1\ntools: [5]", "a: 1\na: 2", "a: &x 1\nb: *x",
                                  "schema: equerry/catalogue/v2\ntools: []", "tools: [{vetted: 1}]", "{", "[" * 5000])
def test_a_file_that_is_no_catalogue_is_refused(text):
    with pytest.raises(catalogue.CatalogueError):
        catalogue.read_text(text)


def test_a_date_is_read_with_or_without_quotes():
    text = yaml.safe_dump(_doc(TOOL))
    assert "'2026-12-01'" in text
    for written in (text, text.replace("'2026-12-01'", "2026-12-01")):
        [entry] = catalogue.read_text(written)
        assert entry["vetted"]["date"] == "2026-12-01" and entry["consent"] == "ask_first"


def test_a_tool_given_twice_in_one_file_is_refused():
    with pytest.raises(catalogue.CatalogueError, match="twice: example"):
        catalogue.validate(_doc(TOOL, TOOL))


def test_a_hosts_entry_takes_the_whole_place_of_the_shipped_one(tmp_path):
    ours = {**TOOL, "name": "printerkit"}
    entries = {t["name"]: t for t in catalogue.load([_file(tmp_path / "a.yaml", TOOL), _file(tmp_path / "b.yaml", ours)])}
    assert set(entries) == {"example", "printerkit"}
    assert entries["printerkit"] == {**ours, "consent": "ask_first"}


def test_a_hosts_file_that_cannot_be_read_is_named_and_refused(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("tools: {")
    for path in (bad, tmp_path / "absent.yaml", tmp_path):
        with pytest.raises(catalogue.CatalogueError, match=path.name):
            catalogue.load([path])


def _run(capsys, *argv):
    code = main(["catalogue", *map(str, argv)])
    return code, json.loads(capsys.readouterr().out)


def test_the_command_reads_and_runs_nothing(tmp_path, capsys, monkeypatch):
    def ran(*args, **kw):
        raise AssertionError("a command was run")
    for module, name in ((subprocess, "Popen"), (os, "system"), (os, "posix_spawn")):
        monkeypatch.setattr(module, name, ran)
    off = _file(tmp_path / "off.yaml", {**TOOL, "consent": "off"})
    code, listed = _run(capsys, "list")
    assert code == 0 and [t["name"] for t in listed] == ["printerkit"]
    assert listed[0]["hooks"] and listed[0]["system_packages"] == [] and "install" not in listed[0]
    assert "example" not in [t["name"] for t in _run(capsys, "list", "--file", off)[1]]  # off here: not offered
    assert _run(capsys, "show", "example", "--file", off)[1]["install"] == ["example-install"]
    assert _run(capsys, "check", "--file", off) == (0, {"ok": True, "checked": ["example", "printerkit"]})
    assert _run(capsys, "show", "nothing")[0] == 1
    for wrong in (["show"], ["list", "printerkit"]):
        with pytest.raises(SystemExit):
            main(["catalogue", *wrong])


def test_a_project_cards_tool_ids_are_catalogue_names():
    from equerry import projects
    ids = projects.schema()["$defs"]["Name"]
    names = catalogue.schema()["$defs"]["Name"]
    assert ids["maxLength"] == names["maxLength"] and names["pattern"].startswith(ids["pattern"])
