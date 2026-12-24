"""One damaged file stops nothing else, and the person is told which file it is."""

import json
import os
import sys
import time
from pathlib import Path

import pytest

from equerry.kit import state as st
from equerry.kit.adopt import run_adopt
from equerry.kit.cli import main as kit
from equerry.kit.data import bootstrap
from equerry.kit.update import set_paused
from equerry.store import mk_desk
from equerry.verbs import apply, record, respond, submit
from kit_support import copy_install, make_home, make_source

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hooks"))
import fix_at_source as fas  # noqa: E402

NOW = "2026-11-09T10:00:00Z"
DAMAGED = {
    "empty": b"", "cut": b'{"paused": true, "held": [', "null": b"null", "a list": b"[]", "a string": b'"x"', "no text": b"\xff\xfe{",
    "too deep": b"[" * 200_000, "held is null": b'{"held": null}', "paused is text": b'{"paused": "no"}',
}


@pytest.fixture
def installed(tmp_path):
    source = make_source(tmp_path / "v1", tag="1")
    home = make_home(tmp_path)
    copy_install(home, source)
    assert run_adopt(home=home, source=source).status == "applied"
    return home, source


# --- the kit's state.json ---------------------------------------------------------------------

@pytest.mark.parametrize("data", DAMAGED.values(), ids=DAMAGED)
def test_every_command_names_a_damaged_state_and_what_to_do(installed, capsys, data):
    home, source = installed
    lay = st.layout(home)
    lay.state_file.write_bytes(data)
    for command in (["status"], ["status", "--json"], ["check"], ["resume"], ["pause"], ["adopt", "--source", str(source)],
                    ["update", "--source", str(source)], ["rollback"], ["uninstall"], ["accept", "x"], ["decline", "x"]):
        assert kit(["--home", str(home), *command]) == 1, command
        said = capsys.readouterr().out
        assert "state.json is damaged" in said and "equerry kit adopt" in said and str(home) not in said, command
    assert lay.state_file.read_bytes() == data  # never overwritten


def test_what_the_message_says_works(installed, capsys):
    home, source = installed
    lay = st.layout(home)
    set_paused(True, home=home)
    lay.state_file.write_bytes(b"")
    lay.state_file.rename(lay.state_file.with_name("state.json.damaged"))
    assert kit(["--home", str(home), "adopt", "--source", str(source)]) == 0
    capsys.readouterr()
    assert kit(["--home", str(home), "status"]) == 0 and kit(["--home", str(home), "check"]) == 0
    assert "held:" not in capsys.readouterr().out


@pytest.mark.parametrize("data", DAMAGED.values(), ids=DAMAGED)
def test_a_session_start_reads_a_damaged_state_as_paused_and_says_so_once_a_day(installed, capsys, data):
    home, _ = installed
    lay = st.layout(home)
    set_paused(True, home=home)
    lay.state_file.write_bytes(data)
    st.notify(lay, "equerry kit: something else.")
    spawned, clock = [], [1_000_000.0]

    def start():
        assert bootstrap.main(["--home", str(home)], spawn=spawned.append, now=lambda: clock[0]) == 0
        out = capsys.readouterr().out
        return json.loads(out)["systemMessage"] if out else ""

    first = start()
    assert "state.json is damaged" in first and "something else" in first and len(first) <= bootstrap.NOTICE_LIMIT
    assert start() == ""
    clock[0] += bootstrap.ONE_DAY_S + 1
    assert "state.json is damaged" in start()
    assert spawned == []


def test_a_worker_leaves_everything_as_it_is_while_the_state_is_damaged(installed):
    home, _ = installed
    lay = st.layout(home)
    lay.state_file.write_bytes(b"{")
    before = (os.readlink(lay.current), lay.ledger_file.read_text())
    ran = []
    assert bootstrap.worker(home, runner=lambda *a, **kw: ran.append(a)) == 0
    assert ran == [] and (os.readlink(lay.current), lay.ledger_file.read_text()) == before


def test_no_state_at_all_is_not_damaged(tmp_path):
    lay = st.layout(tmp_path)
    assert st.load_state(lay) == st.default_state()
    assert bootstrap._state(bootstrap._paths(tmp_path)) == {}


# --- an unfinished last line ------------------------------------------------------------------

@pytest.mark.parametrize("cut", ['{"action": "appl', '{"action": "applied", "ts": "x"}', "null\n", "{}\n", "\n"])
def test_a_cut_ledger_line_takes_no_other_with_it(installed, capsys, cut):
    home, _ = installed
    lay = st.layout(home)
    lay.ledger_file.write_text(cut)
    st.log(lay, "first")
    lay.ledger_file.write_text(lay.ledger_file.read_text() + cut)
    bootstrap._ledger(bootstrap._paths(home), "second")
    lay.ledger_file.write_text(lay.ledger_file.read_text() + cut)
    actions = [r["action"] for r in st.read_ledger(lay)]
    assert [a for a in actions if a != "applied"] == ["first", "second"]
    assert kit(["--home", str(home), "status"]) == 0
    assert "last change" in capsys.readouterr().out


def test_a_cut_digest_or_log_line_takes_no_other_with_it(tmp_path):
    settings = {**fas.load_settings(), "digest": str(tmp_path / "sub" / "landed.jsonl")}
    row = {k: "x" for k in fas.DIGEST_FIELDS}
    fas.digest_add({**row, "rule": "one"}, settings=settings)
    digest = Path(settings["digest"])
    digest.write_text(digest.read_text() + '{"rule": "two')
    for rule in ("three", "four"):
        fas.digest_add({**row, "rule": rule}, settings=settings)
    assert [r["rule"] for r in fas.digest_rows(settings=settings)] == ["one", "three", "four"]
    log = tmp_path / "events.jsonl"
    log.write_text('{"event": "cu')
    fas.log({}, "a", log_file=log)
    fas.log({}, "b", log_file=log)
    assert [json.loads(line)["event"] for line in log.read_text().splitlines()[1:]] == ["a", "b"]


# --- a wrong clock ------------------------------------------------------------------------------

def _row(n, *, days=0.0):
    at = time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(time.time() + days * st.ONE_DAY_S))
    return json.dumps({"ts": at, "action": "old", "n": n}) + "\n"


def test_actions_while_the_clock_is_a_year_ahead_empty_nothing(tmp_path, monkeypatch):
    lay = st.layout(tmp_path)
    lay.data_dir.mkdir(parents=True)
    lay.ledger_file.write_text("".join(_row(n, days=n - 300) for n in range(0, 300, 10)))
    real = time.time
    ahead = time.time() + 366 * st.ONE_DAY_S
    monkeypatch.setattr(st.time, "strftime", lambda f, *a, s=time.strftime: s(f, *(a or (time.localtime(ahead),))))
    monkeypatch.setattr(st.time, "time", lambda: ahead)
    st.log(lay, "applied")
    st.log(lay, "verified")
    monkeypatch.setattr(st.time, "time", real)
    monkeypatch.undo()
    st.log(lay, "later")
    assert [r["action"] for r in st.read_ledger(lay)] == ["old"] * 30 + ["applied", "verified", "later"]


def test_a_year_after_a_wrong_clock_old_lines_go_again(tmp_path):
    lay = st.layout(tmp_path)
    lay.data_dir.mkdir(parents=True)
    rows = [_row(1, days=-800), _row(2, days=-430), *(_row(n, days=n - 403) for n in range(3, 400, 100))]
    lay.ledger_file.write_text("".join(rows))
    st.log(lay, "verified")
    assert [r.get("n") for r in st.read_ledger(lay)] == [103, 203, 303, None]


# --- the desk -----------------------------------------------------------------------------------

ITEM = {"title": "t", "ask": "a", "why_now": "w", "raised_by": "s", "allowed_responses": ["accept", "ignore"]}


def _raise(desk, key):
    return submit(desk, {**ITEM, "dedupe_key": key}, state="input-required", machine="m1", now=NOW)["item"]


def _answer(item, key):
    return {"item": item["id"], "verb": "accept", "by": "principal", "surface": "terminal", "revision": 1, "idempotency_key": key, "at": NOW}


def test_an_answer_that_cannot_be_read_holds_no_other(tmp_path):
    desk = mk_desk(tmp_path)
    one, two = _raise(desk, "a"), _raise(desk, "b")
    folder = tmp_path / "responses" / "key-zero.json"
    folder.mkdir()
    os.utime(folder, (0, 0))
    out = respond(desk, _answer(two, "key-two-"), machine="m1", now=NOW)
    assert out["events"] and not out["waiting"] and desk.items[two["id"]]["state"] == "completed"
    assert apply(desk, machine="m1", now=NOW)["waiting"] == ["key-zero"]  # it waits, neither refused nor marked
    assert "key-zero" not in desk.applied
    folder.rmdir()
    record(desk, _answer(one, "key-zero"), machine="m1", now=NOW)
    assert apply(desk, machine="m1", now=NOW)["applied"] == ["key-zero"]
    assert desk.items[one["id"]]["state"] == "completed"


@pytest.mark.parametrize("entry", ["null", "[]", "{}", '""', "0", '{"item": null}', '{"item": 7}', '{"item": "gone"}', '{"item": "a/b"}'])
def test_a_damaged_index_entry_makes_no_second_open_item(tmp_path, entry):
    desk = mk_desk(tmp_path)
    first = _raise(desk, "a")
    (tmp_path / "items" / "itm-damaged.json").write_text("[")
    path = tmp_path / "dedupe" / "a.json"
    assert path.exists()
    path.write_text(entry)
    assert _raise(desk, "a")["id"] == first["id"]
    assert desk.dedupe["a"] == {"item": first["id"]}
