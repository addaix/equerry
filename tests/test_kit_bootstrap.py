"""The bootstrap: quick, daily, runs the last good updater, rolls back by itself, honours pause."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from equerry.kit import state as st
from equerry.kit.adopt import run_adopt
from equerry.kit.data import bootstrap
from equerry.kit.place import switch_generation
from equerry.kit.release import build_release
from equerry.kit.update import run_update, set_paused, stage_release
from kit_support import copy_install, make_home, make_source

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def installed(tmp_path):
    v1 = make_source(tmp_path / "v1", tag="1")
    home = make_home(tmp_path)
    copy_install(home, v1)
    run_adopt(home=home, source=v1)
    return home, tmp_path, v1


def _sync_runner(source):
    """Run the updater the bootstrap would, offline: the same command with a local source."""
    def runner(cmd, **kw):
        extra = ["--source", str(source)] if cmd[-1] == "update" else []
        return subprocess.run(cmd + extra, **kw)
    return runner


def test_layout_constants_match_the_kit():
    assert (bootstrap.SOURCE, bootstrap.DATA_REL, bootstrap.ONE_DAY_S) == (st.SOURCE, st.DATA_REL, st.ONE_DAY_S)
    paths = bootstrap._paths(Path("/h"))
    lay = st.layout("/h")
    assert paths["current"] == lay.current and paths["state"] == lay.state_file and paths["ledger"] == lay.ledger_file
    assert paths["notice"] == lay.notice_file


def test_it_spawns_at_most_once_a_day_and_prints_a_pending_notice(installed, capsys):
    home, _, _ = installed
    lay = st.layout(home)
    st.notify(lay, "equerry kit: updated to 1.0.1.")
    spawned = []
    clock = [1_000_000.0]
    assert bootstrap.main(["--home", str(home)], spawn=spawned.append, now=lambda: clock[0]) == 0
    shown = json.loads(capsys.readouterr().out)
    assert shown == {"systemMessage": "equerry kit: updated to 1.0.1."} and len(spawned) == 1
    bootstrap.main(["--home", str(home)], spawn=spawned.append, now=lambda: clock[0] + 60)
    assert len(spawned) == 1
    bootstrap.main(["--home", str(home)], spawn=spawned.append, now=lambda: clock[0] + bootstrap.ONE_DAY_S + 1)
    assert len(spawned) == 2


def test_it_does_nothing_when_paused_or_not_installed(installed, tmp_path):
    home, _, _ = installed
    set_paused(True, home=home)
    spawned = []
    bootstrap.main(["--home", str(home)], spawn=spawned.append)
    bootstrap.main(["--home", str(make_home(tmp_path / "other"))], spawn=spawned.append)
    assert spawned == []


def test_the_default_spawn_returns_without_waiting(installed, monkeypatch):
    home, _, _ = installed
    started = []
    monkeypatch.setattr(bootstrap.subprocess, "Popen", lambda cmd, **kw: started.append((cmd, kw)))
    bootstrap.main(["--home", str(home)])
    cmd, kw = started[0]
    assert "--worker" in cmd and kw["start_new_session"] is True


def test_a_release_with_a_broken_updater_cannot_stop_the_rollback(installed):
    home, tmp, v1 = installed
    lay = st.layout(home)
    bad = make_source(tmp / "bad", tag="2", broken_kit=True)
    release = build_release(bad)
    number = stage_release(lay, release, bad)  # staged and switched by hand, skipping preflight
    switch_generation(lay, lay.current, number)
    assert st.link_generation(lay.last_good) == 0
    code = bootstrap.worker(home, runner=_sync_runner(v1))
    assert code == 0  # the updater of last-good ran, saw the unhealthy current and went back
    assert st.link_generation(lay.current) == 0
    assert "rolled-back" in [r["action"] for r in st.read_ledger(lay)]


def test_if_the_last_good_updater_itself_fails_the_bootstrap_renames_current_back(installed):
    home, tmp, _ = installed
    lay = st.layout(home)
    v2 = make_source(tmp / "v2", tag="2", version="1.0.1")
    release = build_release(v2)
    number = stage_release(lay, release, v2)
    switch_generation(lay, lay.current, number)
    (lay.generation(0) / "kit_code/equerry_kit/update.py").write_text("not python (\n")
    assert bootstrap.worker(home, runner=_sync_runner(v2)) != 0
    assert st.link_generation(lay.current) == 0
    row = [r for r in st.read_ledger(lay) if r["action"] == "rolled-back"][-1]
    assert row["by"] == "bootstrap" and "last good" in row["why"]


def test_a_timeout_counts_as_failure(installed):
    home, tmp, _ = installed
    lay = st.layout(home)
    v2 = make_source(tmp / "v2", tag="2", version="1.0.1")
    switch_generation(lay, lay.current, stage_release(lay, build_release(v2), v2))

    def slow(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 1)

    assert bootstrap.worker(home, runner=slow) == bootstrap.TIMEOUT_RC
    assert st.link_generation(lay.current) == 0


def test_the_installed_bootstrap_runs_end_to_end_with_stdlib_only(installed):
    """Run bin/update as the SessionStart entry would, under a clean interpreter, then its worker."""
    home, tmp, v1 = installed
    lay = st.layout(home)
    env = {"PATH": os.environ["PATH"], "HOME": str(home)}
    quick = subprocess.run([sys.executable, "-I", str(lay.bootstrap)], env=env, capture_output=True, text=True, timeout=30)
    assert quick.returncode == 0 and (lay.data_dir / "last-run").exists()
    worker = subprocess.run([sys.executable, "-I", str(lay.bootstrap), "--worker", "--home", str(home)],
                            env=env, capture_output=True, text=True, timeout=120)
    # the updater of last-good ran needs the network (it would clone), so only its launch is asserted
    assert worker.returncode in (0, 1) and st.link_generation(lay.current) == 0
    assert run_update(home=home, source=v1, yes=True).status == "up-to-date"
