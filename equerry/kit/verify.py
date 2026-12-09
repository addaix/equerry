"""Verifying a release before anything is staged: file hashes, then the signature.

``release.json.sig`` is an ``ssh-keygen -Y sign`` signature (namespace ``equerry-kit``) over the
bytes of ``release.json``; the allowed signers file is stored in the data folder at install.
A release with a signature that does not verify is refused. A release with no signature, or
with no signers to check it against, is *unsigned*: the updater only announces it.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from .hashing import sha256_bytes
from .release import RELEASE_FILE, SIGNATURE_FILE, source_files

NAMESPACE = "equerry-kit"
SIGNER_IDENTITY = "equerry-release"
SIGNED, UNSIGNED = "signed", "unsigned"


class VerificationError(Exception):
    """A release that must not be applied: a file does not match its manifest, or the signature fails."""


def verify_files(source: Path, release: dict) -> None:
    """Raise :class:`VerificationError` unless every file of every component matches the manifest."""
    for comp in release["components"]:
        for entry, path in source_files(source, comp):
            if not path.is_file() or sha256_bytes(path.read_bytes()) != entry["sha256"]:
                raise VerificationError(f"{entry['path']} does not match the release manifest")


def verify_signature(source: Path, signers: Path | None, *, identity: str = SIGNER_IDENTITY,
                     runner=subprocess.run) -> str:
    """``"signed"`` when ``release.json.sig`` verifies against ``signers``; ``"unsigned"`` when there is
    nothing to check; :class:`VerificationError` when a signature exists and fails (or cannot be checked)."""
    manifest, sig = Path(source) / RELEASE_FILE, Path(source) / SIGNATURE_FILE
    if not (manifest.is_file() and sig.is_file() and signers and Path(signers).is_file()):
        return UNSIGNED
    try:
        run = runner(["ssh-keygen", "-Y", "verify", "-f", str(signers), "-I", identity, "-n", NAMESPACE,
                      "-s", str(sig)], input=manifest.read_bytes(), capture_output=True)
    except OSError as exc:
        raise VerificationError("the release is signed but ssh-keygen is not available") from exc
    if run.returncode != 0:
        raise VerificationError("the release signature does not verify")
    return SIGNED
