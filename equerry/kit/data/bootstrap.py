"""The kit's bootstrap: one small, stdlib-only script, installed once, called from one SessionStart entry.

It returns at once (the real work is spawned detached), at most once a day, and prints one line
only when the last run left a notice. The updater it runs is the one carried by the *last good*
generation (``last-good/kit_code``), never the release being applied; if that run exits non-zero or
times out, this script renames ``current`` back to ``last-good`` itself and writes a ledger line. A
release therefore cannot disable its own rollback.

It imports nothing from the kit, so it keeps the layout constants below by hand (a test checks they
match ``equerry.kit.state``). The spawn, the runner and the clock are injectable so a test can run it
synchronously.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

SOURCE = "equerry"
DATA_REL = ".local/share/equerry-kit"
ONE_DAY_S = 24 * 3600
UPDATER_TIMEOUT_S = 300
TIMEOUT_RC = -1
PYTHON = "python3"
KIT_CODE = "kit_code"
RUN_UPDATER = ("import sys; sys.path.insert(0, sys.argv[1]); "
               "from equerry_kit.cli import main; sys.exit(main(sys.argv[2:]))")


def _paths(home):
    data = Path(home) / DATA_REL
    source = data / "sources" / SOURCE
    return {"data": data, "current": source / "current", "last_good": source / "last-good",
            "state": data / "state.json", "ledger": data / "ledger.jsonl",
            "stamp": data / "last-run", "notice": data / "notice", "shown": data / "notice.shown"}


def _ledger(paths, action, **detail):
    line = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "action": action, "by": "bootstrap", **detail}
    with open(paths["ledger"], "a", encoding="utf-8") as handle:
        handle.write(json.dumps(line, sort_keys=True) + "\n")


def run_updater(home, *, runner=subprocess.run, timeout=UPDATER_TIMEOUT_S):
    """Run ``update`` from the last good generation's updater code; returns its exit code."""
    paths = _paths(home)
    code = paths["last_good"] / KIT_CODE
    cmd = [PYTHON, "-I", "-c", RUN_UPDATER, str(code), "--home", str(home), "update"]
    try:
        return runner(cmd, timeout=timeout, capture_output=True).returncode
    except subprocess.TimeoutExpired:
        return TIMEOUT_RC
    except OSError:
        return 127


def roll_back(home, *, why):
    """Rename ``current`` back to ``last-good`` (one atomic rename); False if they already agree."""
    paths = _paths(home)
    good = os.path.realpath(paths["last_good"])
    if not os.path.isdir(good) or good == os.path.realpath(paths["current"]):
        return False
    link = paths["current"]
    tmp = link.with_name(f".{link.name}.bootstrap.tmp")
    if tmp.is_symlink():
        tmp.unlink()
    os.symlink(os.readlink(paths["last_good"]), tmp)
    os.replace(tmp, link)
    _ledger(paths, "rolled-back", why=why)
    return True


def worker(home, *, runner=subprocess.run, timeout=UPDATER_TIMEOUT_S):
    """The detached part: run the updater; if it fails or times out, roll back by ourselves."""
    rc = run_updater(home, runner=runner, timeout=timeout)
    if rc != 0:
        roll_back(home, why=f"the updater of the last good generation failed (exit {rc})")
    return rc


def spawn_detached(home):
    """Start the worker in its own session, with no terminal, and return immediately."""
    subprocess.Popen([PYTHON, os.path.abspath(__file__), "--worker", "--home", str(home)],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


def _is_paused(paths):
    try:
        return bool(json.loads(paths["state"].read_text()).get("paused"))
    except (OSError, ValueError):
        return False


def _print_notice(paths):
    if paths["notice"].is_file():
        print(paths["notice"].read_text().strip())
        os.replace(paths["notice"], paths["shown"])


def main(argv=None, *, home=None, spawn=spawn_detached, now=time.time):
    """SessionStart entry point: print a pending notice, then (at most daily, unless paused) spawn the worker."""
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--home" in argv:
        home = argv[argv.index("--home") + 1]
    home = Path(home) if home else Path.home()
    paths = _paths(home)
    if "--worker" in argv:
        return 0 if worker(home) == 0 else 1
    if not paths["current"].is_symlink():
        return 0
    _print_notice(paths)
    if _is_paused(paths):
        return 0
    if paths["stamp"].exists() and now() - paths["stamp"].stat().st_mtime < ONE_DAY_S:
        return 0
    paths["stamp"].write_text(str(int(now())))
    spawn(home)
    return 0


if __name__ == "__main__":
    sys.exit(main())
