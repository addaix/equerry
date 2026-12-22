"""The kit's ledger stays under its cap: the last entries, of the last days."""

import contextlib
import json
import subprocess
import sys
import time

import pytest

from equerry.kit import state as st


def _row(n, *, days_ago=0.0):
    at = time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(time.time() - days_ago * st.ONE_DAY_S))
    return json.dumps({"ts": at, "action": "old", "n": n}) + "\n"


@pytest.fixture
def lay(tmp_path):
    lay = st.layout(tmp_path)
    lay.data_dir.mkdir(parents=True)
    return lay


def test_the_ledger_keeps_the_last_entries(lay, monkeypatch):
    monkeypatch.setattr(st, "LEDGER_ENTRIES", 5)
    for n in range(12):
        st.log(lay, "verified", generation=n)
        assert len(st.read_ledger(lay)) == min(n + 1, 5)
    assert [r["generation"] for r in st.read_ledger(lay)] == [7, 8, 9, 10, 11]


def test_the_ledger_drops_what_is_too_old_and_keeps_the_newest(lay):
    lay.ledger_file.write_text(_row(1, days_ago=st.LEDGER_DAYS + 2) + "not json\n" + _row(2, days_ago=st.LEDGER_DAYS + 1)
                               + _row(3, days_ago=st.LEDGER_DAYS - 1) + _row(4))
    st.log(lay, "verified")
    assert [r.get("n", r["action"]) for r in st.read_ledger(lay)] == [3, 4, "verified"]


def test_one_line_with_a_wrong_clock_drops_nothing_after_it(lay):
    lay.ledger_file.write_text(_row(1) + _row(2) + _row(3, days_ago=20_000) + "[" * 200_000 + "\n" + _row(4))
    st.log(lay, "verified")
    assert len(lay.ledger_file.read_text().splitlines()) == 6


def test_without_a_lock_the_ledger_is_only_appended_to(lay, monkeypatch):
    monkeypatch.setattr(st, "LEDGER_ENTRIES", 2)
    monkeypatch.setattr(st, "file_lock", lambda path: contextlib.nullcontext(False))
    for n in range(4):
        st.log(lay, "verified", generation=n)
    assert len(st.read_ledger(lay)) == 4


WRITER = """
import sys
from equerry.kit import state as st
st.LEDGER_ENTRIES = 100
for n in range(25):
    st.log(st.layout(sys.argv[1]), "verified", by=sys.argv[2], n=n)
"""


def test_writers_at_the_cap_lose_no_line_of_each_other(lay):
    lay.ledger_file.write_text("".join(_row(n) for n in range(100)))
    runs = [subprocess.Popen([sys.executable, "-c", WRITER, str(lay.home), str(w)]) for w in range(4)]
    assert [run.wait() for run in runs] == [0] * 4
    rows = st.read_ledger(lay)
    assert len(rows) == 100
    assert {(r["by"], r["n"]) for r in rows} == {(str(w), n) for w in range(4) for n in range(25)}


def test_a_ledger_within_the_cap_is_only_appended_to(lay, monkeypatch):
    before = _row(1, days_ago=1) + _row(2)
    lay.ledger_file.write_text(before)
    monkeypatch.setattr(st, "atomic_write", lambda *a, **k: pytest.fail("rewritten"))
    st.log(lay, "verified")
    assert lay.ledger_file.read_text().startswith(before)


def test_a_failed_rewrite_loses_no_line_and_stops_nothing(lay, monkeypatch):
    monkeypatch.setattr(st, "LEDGER_ENTRIES", 2)
    lay.ledger_file.write_text(_row(1) + _row(2))

    def fail(*_, **__):
        raise OSError("disk full")

    monkeypatch.setattr(st, "atomic_write", fail)
    st.log(lay, "verified")
    assert len(st.read_ledger(lay)) == 3


def test_the_cap_is_a_real_one():
    assert 0 < st.LEDGER_ENTRIES <= 1000 and 0 < st.LEDGER_DAYS <= 365
