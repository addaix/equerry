"""One damaged file stops nothing else, and the person is told which file it is."""

import json
import os
import sys
import time
from pathlib import Path

import pytest

from equerry.kit import state as st
from equerry.kit import adopt as adopt_module
from equerry.kit.adopt import run_adopt, run_uninstall
from equerry.kit.cli import main as kit
from equerry.kit.data import bootstrap
from equerry.kit.update import accept, rollback, run_update, set_paused
from equerry.store import mk_desk
from equerry.verbs import apply, record, respond, submit
from kit_support import copy_install, make_home, make_source

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hooks"))
import fix_at_source as fas  # noqa: E402

NOW = "2026-11-09T10:00:00Z"
DAMAGED = {
    "empty": b"", "cut": b'{"paused": true, "held": [', "null": b"null", "a list": b"[]", "a string": b'"x"', "no text": b"\xff\xfe{",
    "too deep": b"[" * 200_000, "held is null": b'{"held": null}', "paused is text": b'{"paused": "no"}',
    "a held number": b'{"held": [1]}', "a held item without a name": b'{"held": [{}]}', "a declined object": b'{"declined": [{}]}',
    "a verified text": b'{"kit_code_verified": ["1"]}', "entries of text": b'{"entries": {"settings:hooks": "x"}}',
    "a region that is a list": b'{"regions": {"x": []}}', "a release that is text": b'{"release": "x"}',
    "accepted is text": b'{"accepted": "x"}', "an accepted number": b'{"accepted": {"skills": 3}}',
    "accepted events are null": b'{"accepted": {"hook_events": null}}', "a source that is a number": b'{"source_url": 7}',
    "a channel that is a list": b'{"channel": [1]}', "a mode that is a number": b'{"block_mode": 3}',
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
        out, said = capsys.readouterr()
        assert out == "" and "~/.local/share/equerry-kit/state.json: " in said, command
        assert "equerry kit adopt" in said and str(home) not in said, command
    assert lay.state_file.read_bytes() == data  # never overwritten


def _lose(lay):
    lay.state_file.rename(lay.state_file.with_name("state.json.damaged"))


@pytest.fixture
def updated(installed, tmp_path):
    """Generations 0, 1 and 2, the last one live."""
    home, _ = installed
    for n in (2, 3):
        source = make_source(tmp_path / f"v{n}", tag=str(n), version=f"1.0.{n}")
        assert run_update(home=home, source=source, yes=True).status == "applied"
    return home, source


@pytest.mark.parametrize("mode", ["import", "inline"])
def test_adopt_writes_a_lost_state_again_and_keeps_what_is_live(tmp_path, capsys, mode):
    home = make_home(tmp_path)
    lay = st.layout(home)
    run_adopt(home=home, source=make_source(tmp_path / "v1", tag="1"), block_mode=mode)
    v2 = make_source(tmp_path / "v2", tag="2", version="1.0.2")
    run_update(home=home, source=v2, yes=True)
    set_paused(True, home=home)
    before, live = st.load_state(lay), {p: p.read_bytes() for p in (home / ".claude").rglob("*") if p.is_file()}
    _lose(lay)
    assert kit(["--home", str(home), "adopt", "--source", str(tmp_path / "v1")]) == 0
    assert "stays live" in capsys.readouterr().out
    after = st.load_state(lay)
    same = ("accepted", "regions", "entries", "held", "block_mode", "paused", "kit_code_verified")
    assert {k: after[k] for k in same} == {**{k: before[k] for k in same}, "kit_code_verified": [st.link_generation(lay.last_good)]}
    assert (st.link_generation(lay.current), after["release"]["version"]) == (1, "1.0.2")
    assert {p: p.read_bytes() for p in (home / ".claude").rglob("*") if p.is_file()} == live
    assert kit(["--home", str(home), "status"]) == 0 and kit(["--home", str(home), "check"]) == 0
    assert kit(["--home", str(home), "resume"]) == 0
    v3 = make_source(tmp_path / "v3", tag="3", version="1.0.3")
    assert run_update(home=home, source=v3, yes=True).status == "applied" and st.load_state(lay)["held"] == []


def test_a_state_written_again_holds_what_the_person_changed(updated):
    home, source = updated
    lay = st.layout(home)
    rule = home / ".claude/CLAUDE.md"
    rule.write_text(rule.read_text().replace("@~/", "My note.\n@~/"))
    live = home / ".claude/skills/fix-at-source"
    live.unlink()
    live.mkdir()
    (live / "SKILL.md").write_text("---\nname: fix-at-source\ndescription: mine\n---\nMine.\n")
    _lose(lay)
    assert run_adopt(home=home, source=source).status == "applied"
    assert {h["item"] for h in st.load_state(lay)["held"]} == {"skill:fix-at-source", "instruction:fix-at-source"}
    assert "Mine." in (live / "SKILL.md").read_text() and "My note." in rule.read_text()


def test_an_event_the_person_removed_stays_removed_when_the_state_is_written_again(tmp_path):
    home, lay = make_home(tmp_path), st.layout(tmp_path / "home")
    run_adopt(home=home, source=make_source(tmp_path / "v1", tag="1"))
    v2 = make_source(tmp_path / "v2", tag="2", version="1.0.1", events=("SubagentStop",))
    run_update(home=home, source=v2, yes=True)
    accept("release", home=home)
    run_update(home=home, source=v2, yes=True)
    path = home / ".claude/settings.json"
    settings = json.loads(path.read_text())
    del settings["hooks"]["SubagentStop"]
    path.write_text(json.dumps(settings))
    _lose(lay)
    assert run_adopt(home=home, source=v2).status == "applied"
    assert [h["item"] for h in st.load_state(lay)["held"]] == ["settings:hooks"]
    assert "SubagentStop" not in json.loads(path.read_text())["hooks"]


def _settings(home, change):
    path = home / ".claude/settings.json"
    settings = json.loads(path.read_text())
    change(settings["hooks"])
    path.write_text(json.dumps(settings))


@pytest.mark.parametrize("what", ["timeout", "a key beside it", "removed", "not json", "home moved", "home behind a link"])
def test_an_install_with_another_bootstrap_entry_was_not_uninstalled(updated, tmp_path, what):
    home, _ = updated
    _lose(st.layout(home))
    if what == "timeout":
        _settings(home, lambda hooks: hooks["SessionStart"][0]["hooks"][0].update(timeout=20))
    elif what == "a key beside it":
        _settings(home, lambda hooks: hooks["SessionStart"][0].update(note="mine"))
    elif what == "removed":
        _settings(home, lambda hooks: hooks.pop("SessionStart"))
    elif what == "not json":
        (home / ".claude/settings.json").write_text("{")
    elif what == "home moved":
        home = home.rename(tmp_path / "moved")
    else:
        (tmp_path / "way").symlink_to(home)
        home = tmp_path / "way"
    before = (home / ".claude/settings.json").read_bytes()
    lay = st.layout(home)
    held = what in ("timeout", "not json")
    assert run_adopt(home=home, source=make_source(tmp_path / "v4", tag="4", version="1.0.4")).status == "applied"
    state = st.load_state(lay)
    assert st.link_generation(lay.current) == 2 and state["paused"] and not state["uninstalled"]
    assert held == ("settings:bootstrap" in {h["item"] for h in state["held"]})
    after = (home / ".claude/settings.json").read_bytes()
    if held or what == "a key beside it":
        assert after == before
    else:
        assert str(lay.bootstrap) in after.decode()
    assert "Body 3" in (home / ".claude/skills/fix-at-source/SKILL.md").read_text()


@pytest.mark.parametrize("left", ["block", "hook link", "entry"])
def test_one_sign_of_a_live_install_is_enough(tmp_path, left):
    home, lay = make_home(tmp_path), st.layout(tmp_path / "home")
    v1 = make_source(tmp_path / "v1", tag="1")
    run_adopt(home=home, source=v1)
    for path in ("skills/fix-at-source", "skills/equerry-project", "hooks/fix_at_source.py"):
        live = home / ".claude" / path
        if live.is_symlink() and not (left == "hook link" and path.startswith("hooks")):
            live.unlink()
            live.write_text("mine")
    if left != "entry":
        _settings(home, lambda hooks: hooks["SessionStart"][0]["hooks"][0].update(timeout=20))
    if left != "block":
        (home / ".claude/CLAUDE.md").write_text("Mine.\n")
    _lose(lay)
    run_adopt(home=home, source=make_source(tmp_path / "v2", tag="2", version="1.0.2"))
    assert st.load_state(lay)["release"]["version"] == "1.0.1" or st.load_state(lay)["paused"]
    assert "Body 1" in (lay.current / "skills/fix-at-source/SKILL.md").read_text()


def test_a_link_of_the_person_s_own_is_no_sign_of_one(updated, tmp_path):
    home, source = updated
    lay = st.layout(home)
    (home / ".claude/skills/mine").symlink_to(lay.current / "skills/fix-at-source")
    run_uninstall(home=home)
    _lose(lay)
    assert run_adopt(home=home, source=source).status == "applied"
    assert not st.load_state(lay)["paused"] and st.generation_numbers(lay) == [0]


def test_an_uninstall_cut_short_and_its_state_lost_leaves_no_copy_held(updated, monkeypatch):
    home, source = updated
    lay = st.layout(home)

    def stop(*_, **__):
        raise KeyboardInterrupt
    with monkeypatch.context() as m, pytest.raises(KeyboardInterrupt):
        m.setattr(adopt_module, "drop_unshipped", stop)
        run_uninstall(home=home)
    assert not (home / ".claude/skills/fix-at-source").is_symlink()
    _lose(lay)
    run_adopt(home=home, source=source)
    assert st.load_state(lay)["held"] == [] and (home / ".claude/skills/fix-at-source").is_symlink()


def test_a_release_rolled_back_stays_held_when_the_state_is_written_again(updated):
    home, source = updated
    lay = st.layout(home)
    st.edit_state(lay, lambda s: s.update(kit_code_verified=[0, 1]))
    rollback(home=home)
    live = st.link_generation(lay.current)
    _lose(lay)
    said = run_adopt(home=home, source=source)
    assert "release:1.0.3" in said.message
    set_paused(False, home=home)
    assert run_update(home=home, source=source, yes=True).status == "held" and st.link_generation(lay.current) == live


def test_the_state_written_again_has_what_adopt_was_given(updated, tmp_path):
    home, source = updated
    lay = st.layout(home)
    _lose(lay)
    signers = tmp_path / "signers"
    signers.write_text("x")
    kit(["--home", str(home), "adopt", "--source", str(source), "--url", "https://example.org/fork", "--ref", "v1",
         "--block-mode", "inline", "--allowed-signers", str(signers)])
    state = st.load_state(lay)
    assert (state["source_url"], state["channel"], state["block_mode"]) == ("https://example.org/fork", "v1", "inline")
    assert lay.signers_file.read_text() == "x"


@pytest.mark.parametrize("at", ["install_bootstrap", "regions.write_settings", "drop_unshipped", "component", "st.log"])
def test_an_adopt_stopped_at_its_end_is_no_lost_state(tmp_path, monkeypatch, at):
    home, lay = make_home(tmp_path), st.layout(tmp_path / "home")
    v1 = make_source(tmp_path / "v1", tag="1")
    given = dict(home=home, source=v1, url="https://example.org/fork", ref="v1")
    real = adopt_module.install_bootstrap
    stopped = []

    def stop(*_, **__):
        stopped.append(at)
        raise KeyboardInterrupt

    def then_stop(*args, **kw):
        real(*args, **kw)
        if at != "install_bootstrap":
            m.setattr(f"equerry.kit.adopt.{at}", stop)
        else:
            stop()
    with monkeypatch.context() as m, pytest.raises(KeyboardInterrupt):
        m.setattr(adopt_module, "install_bootstrap", then_stop)
        run_adopt(**given)
    assert stopped and lay.bootstrap.is_file() and not st.lost_state(lay)
    run_adopt(**given)
    state = st.load_state(lay)
    assert (state["source_url"], state["channel"]) == ("https://example.org/fork", "v1")
    assert not state["paused"] and state["accepted"] and state["held"] == []


def test_a_signers_file_that_is_not_there_stops_adopt_until_it_is(tmp_path):
    home, v1 = make_home(tmp_path), make_source(tmp_path / "v1", tag="1")
    signers = tmp_path / "signers"
    with pytest.raises(FileNotFoundError):
        run_adopt(home=home, source=v1, url="https://example.org/fork", allowed_signers=signers)
    signers.write_text("x")
    assert run_adopt(home=home, source=v1, url="https://example.org/fork", allowed_signers=signers).status == "applied"
    lay = st.layout(home)
    assert lay.signers_file.read_text() == "x" and not st.load_state(lay)["paused"]


@pytest.mark.parametrize("mode", ["import", "inline"])
def test_a_later_release_s_block_is_the_kit_s_after_a_rollback(tmp_path, mode):
    home, lay = make_home(tmp_path), st.layout(tmp_path / "home")
    run_adopt(home=home, source=make_source(tmp_path / "v1", tag="1"), block_mode=mode)
    v2 = make_source(tmp_path / "v2", tag="2", version="1.0.2")
    run_update(home=home, source=v2, yes=True)
    rollback(home=home)
    _lose(lay)
    run_adopt(home=home, source=v2)
    state = st.load_state(lay)
    assert [h["item"].split(" ")[0] for h in state["held"]] == ["release:1.0.2"]
    assert state["block_mode"] == mode and st.link_generation(lay.current) == 0


def test_an_edited_inline_block_leaves_the_mode(tmp_path):
    home, lay = make_home(tmp_path), st.layout(tmp_path / "home")
    v1 = make_source(tmp_path / "v1", tag="1")
    run_adopt(home=home, source=v1, block_mode="inline")
    rule = home / ".claude/CLAUDE.md"
    lines = rule.read_text().splitlines()
    rule.write_text("\n".join([lines[0], "Mine.", *lines[1:]]) + "\n")
    _lose(lay)
    run_adopt(home=home, source=v1)
    assert st.load_state(lay)["block_mode"] == "inline" and "Mine." in rule.read_text()


def test_a_live_generation_that_cannot_be_read_has_a_way_out(updated, capsys):
    home, source = updated
    lay = st.layout(home)
    _lose(lay)
    (lay.current / "release.json").write_text("{")
    assert kit(["--home", str(home), "adopt", "--source", str(source)]) == 1
    out = capsys.readouterr()
    assert "~/.local/share/equerry-kit/sources/equerry away" in out.out + out.err and not lay.state_file.exists()
    lay.source_dir.rename(tmp := lay.source_dir.with_name("away"))
    assert run_adopt(home=home, source=source).status == "applied" and tmp.is_dir()
    assert (home / ".claude/skills/fix-at-source/SKILL.md").is_file()
    assert {h["item"] for h in st.load_state(lay)["held"]} <= {"instruction:fix-at-source"}  # no release names that block


def test_a_held_item_without_a_reason_is_shown(installed, capsys):
    home, _ = installed
    st.edit_state(st.layout(home), lambda s: s["held"].append({"item": "x"}))
    assert kit(["--home", str(home), "status"]) == 0 and "held: x" in capsys.readouterr().out


def test_a_state_lost_after_an_uninstall_is_a_new_install(updated):
    home, source = updated
    run_uninstall(home=home)
    _lose(st.layout(home))
    assert run_adopt(home=home, source=source).status == "applied"
    lay = st.layout(home)
    assert st.generation_numbers(lay) == [0] and st.load_state(lay)["held"] == []
    assert (home / ".claude/skills/fix-at-source").is_symlink()


def test_an_install_without_its_state_is_read_as_paused(updated, capsys):
    home, _ = updated
    lay = st.layout(home)
    _lose(lay)
    spawned, ran, before = [], [], os.readlink(lay.current)
    assert bootstrap.main(["--home", str(home)], spawn=spawned.append) == 0
    assert "missing or damaged" in json.loads(capsys.readouterr().out)["systemMessage"]
    assert bootstrap.worker(home, runner=lambda *a, **kw: ran.append(a)) == 0
    assert (spawned, ran, os.readlink(lay.current)) == ([], [], before)
    for command in (["status"], ["resume"], ["update"], ["rollback"]):
        assert kit(["--home", str(home), *command]) == 1
        assert "it is missing" in capsys.readouterr().err
    assert not lay.state_file.exists()


def _not_a_file(path, kind):
    if kind == "folder":
        path.mkdir()
    elif kind == "pipe":
        os.mkfifo(path)
    else:
        path.symlink_to("nowhere" if kind == "link to nothing" else path.name)


@pytest.mark.parametrize("kind", ["folder", "pipe", "link to nothing", "link to itself"])
def test_a_state_that_is_no_file_is_damaged(installed, capsys, kind):
    home, _ = installed
    lay = st.layout(home)
    _lose(lay)
    _not_a_file(lay.state_file, kind)
    spawned = []
    assert bootstrap.main(["--home", str(home)], spawn=spawned.append) == 0
    assert "missing or damaged" in capsys.readouterr().out and spawned == []
    assert kit(["--home", str(home), "resume"]) == 1 and "it is not a file" in capsys.readouterr().err


@pytest.mark.parametrize("data", DAMAGED.values(), ids=DAMAGED)
def test_a_session_start_reads_a_damaged_state_as_paused_and_says_so_once_a_day(installed, capsys, data):
    home, _ = installed
    lay = st.layout(home)
    set_paused(True, home=home)
    lay.state_file.write_bytes(data)
    long = "equerry kit: something else. " + "x" * 300 + " See `equerry kit status`."
    st.notify(lay, long)
    spawned, clock = [], [1_000_000.0]

    def start():
        assert bootstrap.main(["--home", str(home)], spawn=spawned.append, now=lambda: clock[0]) == 0
        out = capsys.readouterr().out
        return json.loads(out)["systemMessage"] if out else ""

    assert start() == bootstrap.DAMAGED and start() == long and start() == ""
    clock[0] += bootstrap.ONE_DAY_S + 1
    assert start() == bootstrap.DAMAGED and len(bootstrap.DAMAGED) <= bootstrap.NOTICE_LIMIT
    assert spawned == []


def test_a_stamp_from_a_clock_that_was_ahead_silences_nothing(installed, capsys):
    home, _ = installed
    lay = st.layout(home)
    (lay.data_dir / "last-run").write_text(str(int(time.time()) + 366 * st.ONE_DAY_S))
    spawned = []
    for _ in range(2):
        bootstrap.main(["--home", str(home)], spawn=spawned.append)
    assert len(spawned) == 1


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


def test_a_ledger_line_cut_inside_a_letter_takes_no_other_with_it(tmp_path):
    lay = st.layout(tmp_path)
    st.log(lay, "first", item="blåbær")
    lay.ledger_file.write_bytes(lay.ledger_file.read_bytes() + "{\"action\": \"å".encode()[:-1])
    st.log(lay, "second")
    assert [r["action"] for r in st.read_ledger(lay)] == ["first", "second"]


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


@pytest.mark.parametrize("entry", ["null", "{", "[" * 200_000])
def test_no_second_item_is_made_while_the_open_one_may_be_unreadable(tmp_path, entry):
    desk = mk_desk(tmp_path)
    first = _raise(desk, "a")
    path = tmp_path / "items" / f"{first['id']}.json"
    whole = path.read_text()
    path.write_text(whole[: len(whole) // 2])
    (tmp_path / "dedupe" / "a.json").write_text(entry)
    with pytest.raises(ValueError, match=first["id"]):
        _raise(desk, "a")
    assert _raise(desk, "b")["id"] != first["id"]  # another key goes on
    path.write_text(whole)
    assert _raise(desk, "a")["id"] == first["id"]


def test_a_closed_item_is_not_the_open_one(tmp_path):
    desk = mk_desk(tmp_path)
    first = _raise(desk, "a")
    respond(desk, _answer(first, "key-one-"), machine="m1", now=NOW)
    (tmp_path / "dedupe" / "a.json").write_text("null")
    second = _raise(desk, "a")
    assert second["id"] != first["id"] and desk.dedupe["a"] == {"item": second["id"]}


def test_an_answer_nested_too_deep_holds_no_other(tmp_path):
    desk = mk_desk(tmp_path)
    two = _raise(desk, "b")
    deep = tmp_path / "responses" / "key-zero.json"
    deep.write_text("[" * 200_000)
    respond(desk, _answer(two, "key-two-"), machine="m1", now=NOW)
    assert desk.items[two["id"]]["state"] == "completed"


@pytest.mark.parametrize("damage", ["cut", "null", "[]", "[" * 200_000])
def test_an_open_item_that_cannot_be_read_is_named(tmp_path, damage):
    desk = mk_desk(tmp_path)
    first = _raise(desk, "a")
    path = tmp_path / "items" / f"{first['id']}.json"
    whole = path.read_text()
    path.write_text(whole[: len(whole) // 2] if damage == "cut" else damage)
    with pytest.raises(ValueError, match=first["id"]):
        _raise(desk, "a")
    assert path.exists() and _raise(desk, "b")["id"] != first["id"]


def test_an_index_entry_without_its_item_is_a_miss_whatever_else_is_damaged(tmp_path):
    desk = mk_desk(tmp_path)
    other = _raise(desk, "b")
    (tmp_path / "items" / f"{other['id']}.json").write_text("{")
    desk.dedupe["a"] = {"item": "never-written"}
    assert _raise(desk, "a")["dedupe_key"] == "a"


@pytest.mark.parametrize("entry", ['{"item": ""}', '{"item": "\\ud800"}', '{"item": 7}', "{}"])
def test_an_index_entry_that_names_nothing_makes_no_second_item(tmp_path, entry):
    desk = mk_desk(tmp_path)
    first = _raise(desk, "a")
    (tmp_path / "dedupe" / "a.json").write_text(entry)
    assert _raise(desk, "a")["id"] == first["id"] and desk.dedupe["a"] == {"item": first["id"]}
