"""scripts/privacy_scan.py reads what a change adds, file by file, without being fooled."""

import importlib.util
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def scan():
    spec = importlib.util.spec_from_file_location("privacy_scan", ROOT / "scripts" / "privacy_scan.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "base")
    _git(tmp_path, "checkout", "-q", "-b", "change")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _commit(repo):
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "change")


def test_an_added_line_cannot_pass_for_a_file_header(scan, repo):
    (repo / "a.txt").write_text("one\n++ b/zzz\nthree\n")
    _commit(repo)
    assert scan.added_lines("main") == {"a.txt": ["one", "++ b/zzz", "three"]}


def test_a_quoted_path_is_not_skipped(scan, repo):
    (repo / "é.txt").write_text("x\n")
    _commit(repo)
    assert scan.added_lines("main") == {"é.txt": ["x"]}


def test_a_binary_file_does_not_pass(scan, repo):
    (repo / "b.bin").write_bytes(b"\x00\x01\x02")
    _commit(repo)
    texts = scan.added_lines("main")
    assert texts == {"b.bin": [scan.BINARY]}
    assert scan.scan(texts) == ["b.bin: binary, not scanned"]
