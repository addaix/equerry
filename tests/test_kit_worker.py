"""The daily worker, when the updater ran but there was nothing it could apply: what is live stays."""

import json
import os
import re
import shutil
import subprocess

import pytest

from equerry.kit import cli, state as st, update as up
from equerry.kit.adopt import run_adopt
from equerry.kit.data import bootstrap
from equerry.kit.release import write_release
from equerry.kit.update import run_update
from kit_support import copy_install, make_home, make_source


@pytest.fixture
def updated(tmp_path):
    """A home whose person ran ``update --yes``: generation 1 is live, its own updater has not run yet."""
    v1 = make_source(tmp_path / "v1", tag="1")
    home = make_home(tmp_path)
    copy_install(home, v1)
    run_adopt(home=home, source=v1)
    v2 = make_source(tmp_path / "v2", tag="2", version="1.0.1")
    assert run_update(home=home, source=v2, yes=True).status == "applied"
    assert _links(home) == (1, 0)
    return home, tmp_path


def _links(home):
    lay = st.layout(home)
    return st.link_generation(lay.current), st.link_generation(lay.last_good)


def _runner(*extra, ran=None, **options):
    """Run what the bootstrap runs, ``extra`` added to its ``update``."""
    def runner(cmd, **kw):
        done = subprocess.run([*cmd, *(extra if cmd[-1] == "update" else ())], **kw, **options)
        if ran is not None:
            ran.append((cmd[-1], done.returncode))
        return done
    return runner


def _refused_release(tmp):
    """A release whose files are not the ones its manifest names."""
    source = make_source(tmp / "v3", tag="3", version="1.0.2")
    write_release(source)
    (source / "hooks/fix_at_source.py").write_text("import sys\nsys.exit(0)  # another\n")
    return source


def test_a_source_that_cannot_be_fetched_leaves_the_live_version(updated):
    home, tmp = updated
    ran = []
    assert bootstrap.worker(home, runner=_runner("--url", str(tmp / "no-such-repository"), ran=ran)) == 0
    assert _links(home) == (1, 1)  # still live, and its own first run made it last-good
    assert ran == [("update", 0), ("selfcheck", 0)]
    actions = [(r["action"], r.get("why")) for r in st.read_ledger(st.layout(home))]
    assert ("error", "could not fetch the release source") in actions
    assert "rolled-back" not in [a for a, _ in actions]


def test_a_machine_without_git_leaves_the_live_version(updated):
    home, tmp = updated
    tools = tmp / "bin"
    tools.mkdir()
    (tools / "python3").symlink_to(shutil.which("python3"))
    assert bootstrap.worker(home, runner=_runner(env={**os.environ, "PATH": str(tools)})) == 0
    assert _links(home) == (1, 1)


def test_a_release_that_is_refused_leaves_the_live_version(updated):
    home, tmp = updated
    assert bootstrap.worker(home, runner=_runner("--source", str(_refused_release(tmp)))) == 0
    assert _links(home) == (1, 1)
    assert "refused" in [r["action"] for r in st.read_ledger(st.layout(home))]


def test_a_live_version_that_fails_its_own_first_run_still_goes_back(updated):
    home, tmp = updated
    broken = make_source(tmp / "v3", tag="3", version="1.0.2", failing_selfcheck=True)
    assert run_update(home=home, source=broken, yes=True).status == "applied"
    assert bootstrap.worker(home, runner=_runner("--url", str(tmp / "no-such-repository"))) != 0
    assert _links(home) == (0, 0)


def test_the_persons_own_update_still_fails_when_nothing_could_be_fetched(updated, capsys):
    home, tmp = updated
    assert cli.main(["--home", str(home), "update", "--url", str(tmp / "no-such-repository")]) == 1
    assert "could not fetch" in capsys.readouterr().out


@pytest.mark.parametrize("problem", [FileNotFoundError(2, "No such file or directory", "git"),
                                     subprocess.TimeoutExpired(["git", "clone"], 120)])
def test_a_fetch_that_cannot_run_or_never_ends_is_one_message(monkeypatch, tmp_path, problem):
    def run(*args, **kw):
        raise problem
    monkeypatch.setattr(up.subprocess, "run", run)
    with pytest.raises(RuntimeError, match="^could not fetch the release source$"):
        up.fetch_source("url", "main", tmp_path / "src")


@pytest.mark.parametrize("content", ['["x"]', "[" * 200_000, '{"hooks": 3}'], ids=["a list", "too deep", "another type"])
def test_a_release_that_cannot_be_read_is_refused(updated, content):
    home, tmp = updated
    source = make_source(tmp / "v3", tag="3", version="1.0.2")
    (source / "hooks/registrations.json").write_text(content)
    assert run_update(home=home, source=source, yes=True).status == "refused"
    (source / "release.json").write_text(content)
    assert run_update(home=home, source=source, yes=True).status == "refused"
    assert run_adopt(home=make_home(tmp / "other"), source=source).status == "error"
    assert _links(home) == (1, 0)


def test_an_updater_that_can_apply_nothing_gives_way_to_the_one_before(updated):
    """Once a generation is last-good, a nonzero exit undoes nothing: the bootstrap tries the updater before it."""
    home, tmp = updated
    bootstrap.worker(home, runner=_runner("--url", str(tmp / "nothing")))
    assert _links(home) == (1, 1)
    ran = []
    bootstrap.worker(home, runner=_runner("--source", str(_refused_release(tmp)), ran=ran))
    assert ran == [("update", 1), ("update", 1)]  # generation 1's, then generation 0's
    assert _links(home) == (1, 1)


@pytest.mark.parametrize("bad", ["version", "files", "timeout"])
def test_a_release_with_a_value_of_another_type_is_refused_and_not_kept(updated, bad):
    home, tmp = updated
    source = make_source(tmp / "v3", tag="3", version="1.0.2")
    if bad == "timeout":
        rows = source / "hooks/registrations.json"
        rows.write_text(re.sub(r'"timeout": *\d+', '"timeout": "soon"', rows.read_text()))
        assert "soon" in rows.read_text()
    write_release(source)
    manifest = json.loads((source / "release.json").read_text())
    if bad == "version":
        manifest["version"] = 2
    elif bad == "files":
        next(c for c in manifest["components"] if c["kind"] == "instruction")["files"] = []
    (source / "release.json").write_text(json.dumps(manifest))
    assert run_update(home=home, source=source, yes=True).status == "refused"
    assert _links(home) == (1, 0) and st.generation_numbers(st.layout(home)) == [0, 1]


def test_a_self_check_that_stops_halfway_is_run_again(updated, monkeypatch):
    home, tmp = updated

    def stop(*args, **kw):
        raise KeyboardInterrupt
    with monkeypatch.context() as patch:
        patch.setattr(up, "switch_generation", stop)
        with pytest.raises(KeyboardInterrupt):
            up.run_selfcheck(home=home, number=1)
    bootstrap.worker(home, runner=_runner("--url", str(tmp / "nothing")))
    assert _links(home) == (1, 1)


def test_a_full_disk_during_the_trial_does_not_hold_the_release(updated, monkeypatch):
    home, tmp = updated
    source = make_source(tmp / "v3", tag="3", version="1.0.2")

    def full(*args, **kw):
        raise OSError(28, "No space left on device")
    with monkeypatch.context() as patch:
        patch.setattr(up, "preflight", full)
        assert run_update(home=home, source=source, yes=True).status == "refused"
    assert _links(home) == (1, 0) and st.generation_numbers(st.layout(home)) == [0, 1]
    assert run_update(home=home, source=source, yes=True).status == "applied"
