"""The desk store: one folder, four stores, each a ``MutableMapping`` (a dol-style mall).

::

    <rootdir>/
      items/<id>.json             current record per item; compare-and-set writes
      responses/<key>.json        create-once, keyed by idempotency key
      events/<machine>.jsonl      append-only CloudEvents (equerry.events)
      watermarks/<consumer>.json  the last event each consumer processed
      applied/<key>.json          create-once: a response the writer of record applied
                                  ({at, after: the answer it replaced}) or refused ({at, refused: true})
      expectations/<key>.json     create-once (``equerry.verbs``): what the principal expects of a decision;
      expectations-settled/, expectations-refused/   the writer of record's marks on them (docs/item.md)
      dedupe/<dedupe_key>.json    which open item a dedupe_key names (a rebuildable index)

``rootdir`` defaults to ``~/.local/share/equerry/desk/``, never a folder inside a
repository. Keys are percent-encoded into file names, uppercase letters and dots
included (``acme/Widget#7`` becomes ``acme%2F%57idget%237.json``), so any key is a
file name, two keys differing only in case never share a file on a case-insensitive
file system, and no key makes a hidden file. A key whose file name would pass
:data:`MAX_NAME_BYTES` is refused.

Every file write is :func:`dol.atomic.atomic_write` under :func:`dol.atomic.file_lock`.
The lock protects writers on one machine; across machines the desk has one writer of
record for ``items`` (see ``docs/adr/0001-*``), and other machines only add files.

>>> import tempfile
>>> desk = mk_desk(tempfile.mkdtemp())
>>> v1 = desk.items.put('acme/widget#7', {'id': 'acme/widget#7', 'revision': 1})
>>> item, version = desk.items.get_versioned('acme/widget#7')
>>> version == v1
True
>>> desk.items.put('acme/widget#7', dict(item, revision=2), if_match='stale')
Traceback (most recent call last):
  ...
equerry.store.WriteConflict: 'acme/widget#7' is not at version 'stale'
>>> desk.responses['k1'] = {'verb': 'accept'}
>>> desk.responses['k1'] = {'verb': 'accept'}  # an identical retry is a no-op
>>> list(desk.items), list(desk.responses)
(['acme/widget#7'], ['k1'])
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Iterator, MutableMapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote

from dol.atomic import atomic_delete, atomic_write, file_lock

DFLT_ROOTDIR = "~/.local/share/equerry/desk"
SUFFIX = ".json"
MAX_NAME_BYTES = 240  # below the usual 255-byte limit, leaving room for lock and temp names
ANY_VERSION = "*"


class WriteConflict(Exception):
    """A conditional write found the record at another version (zodal's ``WriteConflict``)."""

    def __init__(self, key: str, expected: str | None, actual: str | None):
        """Keep the ``key``, the version the writer ``expected`` (``None``: that it did not exist) and the ``actual`` one."""
        self.key, self.expected, self.actual = key, expected, actual
        super().__init__(
            f"{key!r} already exists" if expected is None else f"{key!r} is not at version {expected!r}"
        )


class KeyConflict(Exception):
    """A create-once key was written again with a different body."""


def canonical(doc: Any) -> bytes:
    """The bytes a document is stored as: sorted keys, UTF-8, one trailing newline."""
    return (json.dumps(doc, sort_keys=True, ensure_ascii=False, indent=1) + "\n").encode("utf-8")


def version_of(data: bytes) -> str:
    """The opaque version of stored bytes (a content hash, like an ETag)."""
    return hashlib.sha256(data).hexdigest()[:32]


def file_name(key: str) -> str:
    """The file name a key is stored under: percent-encoded, uppercase letters and dots too.

    >>> file_name('acme/Widget#7')
    'acme%2F%57idget%237.json'
    >>> key_of(file_name('acme/Widget#7'))
    'acme/Widget#7'
    """
    if not isinstance(key, str) or not key:
        raise KeyError(key)
    encoded = "".join(f"%{ord(c):02X}" if (c.isascii() and c.isupper()) or c == "." else quote(c, safe="")
                      for c in key)
    name = encoded + SUFFIX
    if len(name.encode("utf-8")) > MAX_NAME_BYTES:
        raise KeyError(f"key too long for a file name ({len(name)} characters encoded): {key[:60]!r}...")
    return name


def key_of(name: str) -> str:
    """The key a file name stores (the inverse of :func:`file_name`)."""
    return unquote(name[: -len(SUFFIX)])


class JsonFiles(MutableMapping):
    """JSON documents in one folder, one file per key; atomic writes under a lock."""

    def __init__(self, rootdir: str | os.PathLike[str]):
        """Keep one JSON file per key under ``rootdir`` (created if missing)."""
        self.rootdir = Path(rootdir)
        self.rootdir.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        return self.rootdir / file_name(key)

    def _read(self, path: Path) -> bytes | None:
        try:
            return path.read_bytes()
        except FileNotFoundError:
            return None

    def __getitem__(self, key: str) -> Any:
        """The document stored under ``key``; ``KeyError`` if there is none."""
        data = self._read(self._path(key))
        if data is None:
            raise KeyError(key)
        return json.loads(data)

    def __setitem__(self, key: str, doc: Any) -> None:
        """Write ``doc`` under ``key`` in canonical form, atomically and under the file's lock."""
        path = self._path(key)
        with file_lock(path):
            atomic_write(path, canonical(doc))

    def __delitem__(self, key: str) -> None:
        """Delete the document at ``key`` under the file's lock; ``KeyError`` if there is none."""
        path = self._path(key)
        with file_lock(path):
            try:
                atomic_delete(path)
            except FileNotFoundError:
                raise KeyError(key) from None

    def __iter__(self) -> Iterator[str]:
        """The keys, sorted, leaving out hidden files."""
        for name in sorted(os.listdir(self.rootdir)):
            if name.endswith(SUFFIX) and not name.startswith("."):
                yield key_of(name)

    def __len__(self) -> int:
        """The number of documents."""
        return sum(1 for _ in self)

    def __contains__(self, key: object) -> bool:
        """Whether a document exists for ``key`` (an invalid key is simply absent)."""
        try:
            return self._path(key).exists()
        except KeyError:
            return False

    def __repr__(self) -> str:
        """``ClassName('rootdir')``."""
        return f"{type(self).__name__}({str(self.rootdir)!r})"


class VersionedFiles(JsonFiles):
    """JSON files with compare-and-set: ``put(key, doc, if_match=version)``.

    A version is the content hash of the stored bytes, separate from any revision the
    document itself carries. A plain ``store[key] = doc`` writes unconditionally.
    """

    def get_versioned(self, key: str) -> tuple[Any, str]:
        """The document and its current version."""
        data = self._read(self._path(key))
        if data is None:
            raise KeyError(key)
        return json.loads(data), version_of(data)

    def put(self, key: str, doc: Any, *, if_match: str | None = None, if_none_match: bool = False) -> str:
        """Write ``doc`` and return its new version.

        ``if_match``: only if the stored version is this one (``'*'``: only if it exists).
        ``if_none_match``: only if nothing is stored. A failed condition raises
        :class:`WriteConflict` and writes nothing.
        """
        path = self._path(key)
        data = canonical(doc)
        with file_lock(path):
            current = self._read(path)
            actual = None if current is None else version_of(current)
            if if_none_match and current is not None:
                raise WriteConflict(key, None, actual)
            if if_match is not None and (current is None or (if_match != ANY_VERSION and actual != if_match)):
                raise WriteConflict(key, if_match, actual)
            atomic_write(path, data)
        return version_of(data)


class CreateOnceFiles(JsonFiles):
    """JSON files written once: an identical second write is a no-op, a different one raises
    :class:`KeyConflict`. Nothing is ever deleted."""

    def __setitem__(self, key: str, doc: Any) -> None:
        """Write ``doc`` once under ``key``: an identical second write is a no-op, a different one raises :class:`KeyConflict` (see :meth:`add`)."""
        self.add(key, doc)

    def add(self, key: str, doc: Any) -> bool:
        """Write ``doc`` under ``key`` if new; return whether it was created."""
        path = self._path(key)
        data = canonical(doc)
        with file_lock(path):
            current = self._read(path)
            if current is not None:
                if current == data:
                    return False
                raise KeyConflict(f"{key!r} exists with a different body")
            atomic_write(path, data)
        return True

    def __delitem__(self, key: str) -> None:
        """Never allowed: a create-once store does not delete; raises ``TypeError``."""
        raise TypeError("a create-once store never deletes")


@dataclass(frozen=True)
class Desk:
    """The desk's stores (a mall): ``items``, ``responses``, ``watermarks``, ``applied``, ``dedupe``."""

    rootdir: Path
    items: VersionedFiles
    responses: CreateOnceFiles
    watermarks: JsonFiles
    applied: CreateOnceFiles
    dedupe: JsonFiles


def mk_desk(rootdir: str | os.PathLike[str] | None = None) -> Desk:
    """Open (creating if needed) the desk at ``rootdir`` (default ``~/.local/share/equerry/desk``)."""
    root = Path(os.path.expanduser(rootdir or DFLT_ROOTDIR))
    return Desk(
        rootdir=root,
        items=VersionedFiles(root / "items"),
        responses=CreateOnceFiles(root / "responses"),
        watermarks=JsonFiles(root / "watermarks"),
        applied=CreateOnceFiles(root / "applied"),
        dedupe=JsonFiles(root / "dedupe"),
    )
