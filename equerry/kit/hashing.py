"""The hashes the kit compares: files, folder trees, text regions and canonical JSON.

One definition each, used by the release builder (what we ship), by adopt (what is on a
machine) and by the conffile rule (what we wrote), so they can be compared.

>>> text_hash("a\\r\\nb  \\n") == text_hash("a\\nb")
True
>>> json_hash({"b": 1, "a": 2}) == json_hash({"a": 2, "b": 1})
True
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from pathlib import Path

IGNORED_NAMES = frozenset({"__pycache__", ".DS_Store"})
IGNORED_SUFFIXES = (".pyc",)


def sha256_bytes(data: bytes) -> str:
    """Hex sha256 of ``data``."""
    return hashlib.sha256(data).hexdigest()


def is_ignored(path: Path) -> bool:
    """Files that never count toward a hash (bytecode, Finder litter)."""
    return path.name in IGNORED_NAMES or path.name.endswith(IGNORED_SUFFIXES)


def tree_files(root: Path) -> list[Path]:
    """Every counted file under ``root``, as paths relative to it, sorted."""
    return sorted(p.relative_to(root) for p in root.rglob("*")
                  if p.is_file() and not any(is_ignored(Path(part)) for part in p.relative_to(root).parts))


def tree_hash_of(entries: Iterable[tuple[str, str]]) -> str:
    """The hash of a folder given ``(relative posix path, file sha256)`` pairs."""
    lines = "".join(f"{rel}\0{digest}\n" for rel, digest in sorted(entries))
    return sha256_bytes(lines.encode())


def tree_hash(path: Path) -> str:
    """Hash of a file (its bytes) or of a folder (the names and bytes of its counted files)."""
    path = Path(path)
    if path.is_file():
        return sha256_bytes(path.read_bytes())
    return tree_hash_of((rel.as_posix(), sha256_bytes((path / rel).read_bytes())) for rel in tree_files(path))


def normalize_text(text: str) -> str:
    """Text as compared: ``\\n`` newlines, no trailing blanks on lines, no trailing newline."""
    return "\n".join(line.rstrip() for line in text.replace("\r\n", "\n").split("\n")).rstrip("\n")


def text_hash(text: str) -> str:
    """Hash of :func:`normalize_text` of ``text``."""
    return sha256_bytes(normalize_text(text).encode())


def json_hash(value) -> str:
    """Hash of the canonical JSON form of ``value`` (sorted keys, no spaces)."""
    return sha256_bytes(json.dumps(value, sort_keys=True, separators=(",", ":")).encode())
