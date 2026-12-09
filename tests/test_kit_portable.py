"""The code that runs on a person's machine must run on a stock Mac interpreter (3.9), and without dol."""

import ast
import importlib
import os
import subprocess
import sys
from pathlib import Path

import pytest

import equerry.kit
from equerry.kit import checks, state as st
from equerry.kit.adopt import run_adopt
from equerry.kit.data import bootstrap
from kit_support import copy_install, make_home, make_source

KIT = Path(equerry.kit.__file__).parent
STOCK = Path("/usr/bin/python3")


def _stock_is_old() -> bool:
    if not STOCK.exists():
        return False
    out = subprocess.run([str(STOCK), "-c", "import sys; print(sys.version_info[:2] < (3, 11))"],
                         capture_output=True, text=True)
    return out.stdout.strip() == "True"


def test_every_kit_module_parses_as_python_3_9():
    files = list(KIT.rglob("*.py"))
    assert len(files) > 10
    for path in files:
        ast.parse(path.read_text(), filename=str(path), feature_version=(3, 9))


def test_no_kit_module_needs_tomllib_or_other_late_stdlib():
    for path in KIT.rglob("*.py"):
        tree = ast.parse(path.read_text())
        names = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        names |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
        assert "tomllib" not in names, path


def test_probes_run_the_configured_python_not_the_interpreter_running_the_updater(tmp_path):
    v1 = make_source(tmp_path / "v1", tag="1")
    home = make_home(tmp_path)
    copy_install(home, v1)
    assert run_adopt(home=home, source=v1).status == "applied"
    lay = st.layout(home)
    assert checks.PYTHON == "python3"
    problems = checks.run_checks(home=home, base=lay.current, python="no-such-python-xyz")
    assert any("cannot run no-such-python-xyz" in p for p in problems)
    assert checks.run_checks(home=home, base=lay.current) == []


@pytest.mark.skipif(not _stock_is_old(), reason="no stock /usr/bin/python3 older than 3.11")
def test_a_full_update_runs_through_the_bootstrap_under_the_stock_python(tmp_path):
    v1 = make_source(tmp_path / "v1", tag="1")
    home = make_home(tmp_path)
    copy_install(home, v1)
    run_adopt(home=home, source=v1)
    v2 = make_source(tmp_path / "v2", tag="2", version="1.0.1")
    env = {"PATH": "/usr/bin:/bin", "HOME": str(home)}  # python3 is the stock 3.9 here, for the probes too

    def runner(cmd, **kw):
        extra = ["--source", str(v2), "--yes"] if cmd[-1] == "update" else []
        return subprocess.run(cmd + extra, env=env, **kw)

    rc = bootstrap.worker(home, python=str(STOCK), runner=runner)
    lay = st.layout(home)
    assert rc == 0
    assert st.link_generation(lay.current) == 1
    assert st.link_generation(lay.last_good) == 1  # its own updater ran under 3.9 and verified itself
    assert st.load_state(lay)["kit_code_verified"] == [0, 1]
    assert "The rule, 2." in (home / ".claude/skills/fix-at-source/SKILL.md").read_text()


def test_atomic_has_a_stdlib_fallback_when_dol_is_missing(tmp_path, monkeypatch):
    from equerry.kit import _atomic
    monkeypatch.setitem(sys.modules, "dol", None)
    monkeypatch.setitem(sys.modules, "dol.atomic", None)
    try:
        twin = importlib.reload(_atomic)
        target = tmp_path / "real.txt"
        target.write_text("old")
        link = tmp_path / "link.txt"
        os.symlink(target, link)
        twin.atomic_write(link, b"new")
        assert target.read_text() == "new" and link.is_symlink()  # a symlink is followed, as in dol
        with twin.file_lock(tmp_path / "x") as held:
            assert held is True
        assert twin.atomic_write.__module__ == "equerry.kit._atomic"
    finally:
        monkeypatch.undo()
        importlib.reload(_atomic)
