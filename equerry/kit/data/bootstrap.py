"""The kit's bootstrap: one small, stdlib-only script, installed once, called from one SessionStart entry.

It returns at once (the real work is spawned detached), at most once a day, and shows the person
one line only when the last run left a notice (as SessionStart JSON with a ``systemMessage``, which
the person sees and the model does not). It runs on a stock interpreter (3.9 or later, ``python3``).

The updater it runs is the code of the newest *verified* generation (one whose own updater has
completed a run), falling back to the previous verified one; never the release being applied. If
every run fails or times out, this script renames ``current`` back to ``last-good`` itself and writes
a ledger line. After a run that left a new generation live, it runs that generation's own self-check
once; only a success lets the generation become ``last-good``. A release therefore cannot disable
its own rollback, and the channel never has a last-good with an unproven updater.

One non-blocking lock covers a whole worker run (two sessions starting together get one worker),
and the daily stamp is claimed atomically. It imports nothing from the kit, so it keeps the layout
constants below by hand (a test checks they match ``equerry.kit.state``). The spawn, the runner and
the clock are injectable so a test can run it synchronously.
"""

import contextlib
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
NOTICE_LIMIT = 400
DAMAGED = ("equerry kit: ~/%s/state.json is missing or damaged, so updates are paused. Put a good copy back, or move "
           "the file away and run `equerry kit adopt`: it keeps what is live." % DATA_REL)
RUN_UPDATER = ("import sys; sys.path.insert(0, sys.argv[1]); "
               "from equerry_kit.cli import main; sys.exit(main(sys.argv[2:]))")


def _paths(home):
    data = Path(home) / DATA_REL
    source = data / "sources" / SOURCE
    return {"data": data, "source": source, "generations": source / "generations",
            "current": source / "current", "last_good": source / "last-good",
            "state": data / "state.json", "ledger": data / "ledger.jsonl", "stamp": data / "last-run",
            "notice": data / "notice", "shown": data / "notice.shown", "lock": data / "worker.lock"}


def _ledger(paths, action, **detail):
    line = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "action": action, "by": "bootstrap", **detail}
    text = json.dumps(line, sort_keys=True) + "\n"
    with open(paths["ledger"], "ab+") as handle:
        if handle.seek(0, os.SEEK_END):  # a line that was cut short takes no other with it
            handle.seek(-1, os.SEEK_END)
            text = text if handle.read(1) == b"\n" else "\n" + text
        handle.write(text.encode("utf-8"))


def _is_text(value):
    return isinstance(value, str)


def _is_text_or_none(value):
    return value is None or isinstance(value, str)


def _is_object_or_none(value):
    return value is None or isinstance(value, dict)


def _list_of(ok):
    return lambda value: isinstance(value, list) and all(map(ok, value))


def _object_of(ok):
    return lambda value: isinstance(value, dict) and all(map(ok, value.values()))


def _is_accepted(value):
    """Whether ``value`` is a set of accepted capabilities: lists of text, and a few hashes."""
    return value is None or isinstance(value, dict) and all(
        _is_text_or_none(v) if k.endswith("_sha256") else _list_of(_is_text)(v) for k, v in value.items())


#: What the updater relies on in the state, by key (``schema`` reads as the first when it is none).
STATE_RULES = {
    "paused": lambda v: isinstance(v, bool), "uninstalled": lambda v: isinstance(v, bool),
    "kit_code_verified": _list_of(lambda v: type(v) is int), "accepted_widenings": _list_of(_is_text),
    "held": _list_of(lambda v: isinstance(v, dict) and _is_text(v.get("item"))
                     and _list_of(_is_text)(v.get("widened", []))),
    "declined": _list_of(_is_text), "regions": _object_of(_is_text_or_none),
    "entries": _object_of(_list_of(lambda v: isinstance(v, dict) and _is_text(v.get("event"))
                                   and isinstance(v.get("hook"), dict) and _is_text(v["hook"].get("command")))),
    "accepted": _is_accepted, "release": _is_object_or_none, "channel": _is_text_or_none,
    "source_url": _is_text_or_none, "block_mode": _is_text, "signer": _is_text_or_none,
}


def read_state(path):
    """``(state, problem)`` of the file ``path``: what it holds and ``""``, or ``None`` and what is wrong with it
    in a few words. ``(None, "")`` when there is no such file. The one reading of the state there is."""
    try:
        if not path.is_file():  # a folder, a pipe (which would wait for a writer), a link to nothing
            return None, "it is not a file" if os.path.lexists(path) else ""
        state = json.loads(path.read_bytes())
    except FileNotFoundError:
        return None, ""
    except (ValueError, RecursionError):
        return None, "it is not JSON"
    except OSError:
        return None, "it cannot be read"
    if not isinstance(state, dict):
        return None, "it is not an object"
    for key, ok in STATE_RULES.items():
        if key in state and not ok(state[key]):
            return None, "`%s` does not hold what it should" % key
    return state, ""


def _state(paths):
    """The kit's state; ``None`` when its file is damaged, or missing from an install; ``{}`` when nothing is installed."""
    state, problem = read_state(paths["state"])
    return {} if state is None and not problem and not paths["current"].is_symlink() else state


@contextlib.contextmanager
def _flock(path):
    """A non-blocking exclusive lock on ``path``; yields whether it was taken (always True without fcntl)."""
    try:
        import fcntl
    except ImportError:
        yield True
        return
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def _generation(link):
    try:
        name = Path(os.readlink(link)).name
    except OSError:
        return None
    return int(name) if name.isdigit() else None


def code_dir(paths, number):
    """The updater code carried by generation ``number``."""
    return paths["generations"] / str(number) / KIT_CODE


def run_updater(home, number, command="update", *, python=PYTHON, runner=subprocess.run,
                timeout=UPDATER_TIMEOUT_S):
    """Run ``command`` from generation ``number``'s updater code; returns its exit code."""
    paths = _paths(home)
    cmd = [python, "-I", "-c", RUN_UPDATER, str(code_dir(paths, number)), "--home", str(home), command]
    try:
        return runner(cmd, timeout=timeout, capture_output=True).returncode
    except subprocess.TimeoutExpired:
        return TIMEOUT_RC
    except OSError:
        return 127


def roll_back(home, *, why, locked=False):
    """Rename ``current`` back to ``last-good`` (one atomic rename); False if they already agree or the
    lock is held by a running worker. ``locked`` says the caller holds the worker lock already."""
    paths = _paths(home)
    with contextlib.ExitStack() as stack:
        if not locked and not stack.enter_context(_flock(paths["lock"])):
            return False
        good = os.path.realpath(paths["last_good"])
        if not os.path.isdir(good) or good == os.path.realpath(paths["current"]):
            return False
        link = paths["current"]
        tmp = link.with_name(".%s.bootstrap.tmp" % link.name)
        if tmp.is_symlink():
            tmp.unlink()
        os.symlink(os.readlink(paths["last_good"]), tmp)
        os.replace(tmp, link)
        _ledger(paths, "rolled-back", why=why)
        return True


def _candidates(paths):
    """Generations whose updater to try, newest verified first; last-good if none is recorded."""
    verified = [n for n in (_state(paths) or {}).get("kit_code_verified", []) if code_dir(paths, n).is_dir()]
    found = sorted(verified, reverse=True)
    good = _generation(paths["last_good"])
    if good is not None and good not in found and code_dir(paths, good).is_dir():
        found.append(good)
    return found


def worker(home, *, python=PYTHON, runner=subprocess.run, timeout=UPDATER_TIMEOUT_S):
    """The detached part. Under the worker lock: run the updater of the newest verified generation (the
    previous one if it fails); if none works, roll back by ourselves. Then, if the live generation has
    not yet been verified, run its own self-check once; a failure rolls it back. While the state is
    damaged no updater can run, which says nothing of the generations: nothing is run or rolled back."""
    paths = _paths(home)
    with _flock(paths["lock"]) as got:
        if not got or _state(paths) is None:
            return 0
        rc = 1
        for number in _candidates(paths):
            rc = run_updater(home, number, python=python, runner=runner, timeout=timeout)
            if rc == 0:
                break
        if _state(paths) is None:
            return rc
        if rc != 0:
            roll_back(home, why="the updater of the last good generation failed (exit %s)" % rc, locked=True)
            return rc
        live = _generation(paths["current"])
        if live is not None and live not in (_state(paths) or {}).get("kit_code_verified", []):
            rc = run_updater(home, live, "selfcheck", python=python, runner=runner, timeout=timeout)
            if rc != 0:
                roll_back(home, why="the new generation's updater failed its first run (exit %s)" % rc, locked=True)
        return rc


def spawn_detached(home):
    """Start the worker in its own session, with no terminal, and return immediately."""
    subprocess.Popen([PYTHON, os.path.abspath(__file__), "--worker", "--home", str(home)],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


def _say(text):
    """Show ``text`` to the person only: SessionStart JSON with a ``systemMessage`` and nothing that reaches
    the model's context."""
    print(json.dumps({"systemMessage": text.strip()[:NOTICE_LIMIT]}))


def _show_notice(paths):
    """Show a pending notice, once."""
    if paths["notice"].is_file():
        text = paths["notice"].read_text(encoding="utf-8", errors="replace")
        _say("".join(c if " " <= c <= "~" or c == "\n" else "?" for c in text))
        os.replace(paths["notice"], paths["shown"])


def _claim_run(paths, now):
    """Atomically check the daily stamp and write it; True for exactly one of several callers."""
    paths["stamp"].parent.mkdir(parents=True, exist_ok=True)
    try:
        import fcntl
    except ImportError:
        fcntl = None
    with open(paths["stamp"], "a+") as handle:
        if fcntl is not None:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                return False
        handle.seek(0)
        raw = handle.read().strip()
        try:
            if raw and 0 <= now() - float(raw) < ONE_DAY_S:  # not one that a wrong clock left ahead
                return False
        except ValueError:
            pass
        handle.seek(0)
        handle.truncate()
        handle.write(str(int(now())))
        handle.flush()
        return True


def main(argv=None, *, home=None, spawn=spawn_detached, now=time.time, python=PYTHON):
    """SessionStart entry point: show a pending notice, then (at most daily, unless paused) spawn the worker."""
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--home" in argv:
        home = argv[argv.index("--home") + 1]
    home = Path(home) if home else Path.home()
    paths = _paths(home)
    if "--worker" in argv:
        return 0 if worker(home, python=python) == 0 else 1
    if not paths["current"].is_symlink():
        return 0
    state = _state(paths)
    if state is None and _claim_run(paths, now):  # read as paused; said once a day, and a notice waits its turn
        _say(DAMAGED)
        return 0
    _show_notice(paths)
    if state is None:
        return 0
    if state.get("paused") or not _claim_run(paths, now):
        return 0
    spawn(home)
    return 0


if __name__ == "__main__":
    sys.exit(main())
