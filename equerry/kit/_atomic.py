"""Atomic writes and file locks: ``dol.atomic`` when it is importable, a small stdlib twin when not.

The updater also runs from a generation's own copy of this package, under ``python3 -I`` and
possibly an interpreter that has no ``dol``; the twin keeps that run working. Both give the same
two names: :func:`atomic_write` (temp file in the same folder, then ``os.replace``) and
:func:`file_lock` (an exclusive advisory lock on a sidecar file).
"""

from __future__ import annotations

try:  # the normal case: equerry depends on dol
    from dol.atomic import atomic_write, file_lock
except ImportError:  # pragma: no cover - exercised only where dol is absent
    import contextlib
    import os
    import tempfile
    from pathlib import Path

    def atomic_write(path, data, *, fsync: bool = False, perms: int | None = None) -> None:
        """Write ``data`` (bytes) to ``path`` atomically; a symlink at ``path`` is followed."""
        target = Path(os.path.realpath(path))
        fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                if fsync:
                    handle.flush()
                    os.fsync(handle.fileno())
            if perms is not None:
                os.chmod(tmp, perms)
            os.replace(tmp, target)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise

    @contextlib.contextmanager
    def file_lock(path, *, sidecar: str = ".lock", poll_interval: float = 0.001):
        """Hold an exclusive advisory lock on ``path`` + ``sidecar``; yields whether it is held."""
        try:
            import fcntl
        except ImportError:
            yield False
            return
        with open(f"{path}{sidecar}", "a+") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                yield True
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)


__all__ = ["atomic_write", "file_lock"]
