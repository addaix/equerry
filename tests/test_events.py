"""The event log: per-machine files, CloudEvents lines, tolerant reading."""

import json

import pytest

import equerry
from equerry.events import EventLog, cloudevent, machine_id


def _ev(i, *, time, type="equerry.source.checked", source="/equerry/desk/m1"):
    return cloudevent(type, {"source": "adapter:x", "ok": True}, source=source, id=f"ev-{i}", time=time)


def test_an_event_is_a_valid_cloudevent():
    assert equerry.is_valid(_ev(1, time="2026-11-10T06:00:00Z"), "Event")


def test_each_machine_writes_its_own_file(tmp_path):
    a, b = EventLog(tmp_path, machine="m1"), EventLog(tmp_path, machine="m2")
    a.append(_ev(1, time="2026-11-10T06:00:02Z"))
    b.append(_ev(2, time="2026-11-10T06:00:01Z", source="/equerry/desk/m2"))
    assert sorted(p.name for p in tmp_path.iterdir() if p.suffix == ".jsonl") == ["m1.jsonl", "m2.jsonl"]
    assert [e["id"] for e in a.read()] == ["ev-2", "ev-1"]  # oldest first, across machines


def test_reading_skips_bad_lines_and_unknown_shapes(tmp_path):
    log = EventLog(tmp_path, machine="m1")
    log.append(_ev(1, time="2026-11-10T06:00:00Z"))
    with open(log.path, "a") as f:
        f.write("not json\n[1, 2]\n")
    log.append(_ev(2, time="2026-11-10T06:00:01Z"))
    assert [e["id"] for e in log.read()] == ["ev-1", "ev-2"]


def test_a_torn_last_line_does_not_swallow_the_next_event(tmp_path):
    log = EventLog(tmp_path, machine="m1")
    log.append(_ev(1, time="2026-11-10T06:00:00Z"))
    log.close()
    with open(log.path, "a") as f:
        f.write('{"specversion": "1.0", "id": "torn')
    log.append(_ev(2, time="2026-11-10T06:00:01Z"))
    assert [e["id"] for e in log.read()] == ["ev-1", "ev-2"]


def test_unknown_types_and_fields_are_read_not_refused(tmp_path):
    log = EventLog(tmp_path, machine="m1")
    newer = dict(_ev(1, time="2026-11-10T06:00:00Z", type="equerry.item.future"), extra={"x": 1})
    log.append(newer)
    assert [e["type"] for e in log.read()] == ["equerry.item.future"]
    assert [e["id"] for e in log.read(types=["equerry.source.checked"])] == []


def test_retired_files_are_read_before_the_live_one(tmp_path):
    (tmp_path / "m1.20261101T000000.jsonl").write_text(json.dumps(_ev(0, time="2026-11-10T06:00:00Z")) + "\n")
    log = EventLog(tmp_path, machine="m1")
    log.append(_ev(1, time="2026-11-10T06:00:00Z"))
    assert [p.name for p in log.files()] == ["m1.20261101T000000.jsonl", "m1.jsonl"]
    assert [e["id"] for e in log.read()] == ["ev-0", "ev-1"]


def test_since(tmp_path):
    log = EventLog(tmp_path, machine="m1")
    log.extend([_ev(1, time="2026-11-10T06:00:00Z"), _ev(2, time="2026-11-11T06:00:00Z")])
    assert [e["id"] for e in log.read(since="2026-11-11T00:00:00Z")] == ["ev-2"]


@pytest.mark.parametrize("raw, expected", [("Mac-Studio.local", "mac-studio"), ("m1", "m1")])
def test_machine_id(raw, expected):
    assert machine_id(raw) == expected


def test_a_machine_name_with_nothing_usable_gets_a_hash():
    assert machine_id("ホスト").startswith("m-")


def test_since_skips_files_retired_before_it(tmp_path):
    (tmp_path / "m1.20261101T000000.jsonl").write_text(json.dumps(_ev(0, time="2026-10-30T06:00:00Z")) + "\n")
    log = EventLog(tmp_path, machine="m1")
    log.append(_ev(1, time="2026-11-10T06:00:00Z"))
    assert [e["id"] for e in log.read(since="2026-11-05T00:00:00Z")] == ["ev-1"]
