"""Verifying a release before anything is staged: the manifest, the files, the capabilities, the signature.

A manifest is untrusted input. ``check_release`` validates its shape and paths, checks every file
and component hash against the source tree, and re-derives the release's capabilities from the
verified files (hook events and matchers, the command template, the placements, skills, tools, the
bootstrap) so the widening check compares what the files do, not what the manifest claims.

``release.json.sig`` is an ``ssh-keygen -Y sign`` signature (namespace ``equerry-kit``) over the
bytes of ``release.json``; the allowed signers file is stored in the data folder at install. A
release with a signature that does not verify is refused. A release with no signature, or with no
signers to check it against, is *unsigned*: the updater only announces it. A source with no
``release.json`` at all is built locally and is always unsigned.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from .hashing import sha256_bytes, text_hash, tree_hash
from .release import (RELEASE_FILE, SIGNATURE_FILE, VerificationError, _kit_root, derive_capabilities,
                      source_files, validate_release)

NAMESPACE = "equerry-kit"
SIGNER_IDENTITY = "equerry-release"
SIGNED, UNSIGNED = "signed", "unsigned"
__all__ = ["NAMESPACE", "SIGNED", "SIGNER_IDENTITY", "UNSIGNED", "VerificationError", "check_release",
           "sign_release", "verify_files", "verify_signature"]


def _component_hash(source: Path, comp: dict) -> str:
    root = _kit_root(source) if comp["kind"] == "code" else source / comp["src"]
    if comp["kind"] == "instruction":
        return text_hash(root.read_text(encoding="utf-8"))
    return tree_hash(root)


def verify_files(source: Path, release: dict) -> None:
    """Raise :class:`VerificationError` unless every file and component hash matches the source tree."""
    for comp in release["components"]:
        for entry, path in source_files(source, comp):
            if not path.is_file() or path.is_symlink() or sha256_bytes(path.read_bytes()) != entry["sha256"]:
                raise VerificationError(f"{entry['path']} does not match the release manifest")
        try:
            actual = _component_hash(source, comp)
        except OSError as exc:
            raise VerificationError(f"{comp['id']} is missing from the source") from exc
        if actual != comp["hash"]:
            raise VerificationError(f"{comp['id']} does not match the release manifest")


def check_release(source: Path, release: dict, *, built_locally: bool = False) -> dict:
    """Validate, verify and re-derive; returns the capabilities derived from the files.

    ``built_locally`` skips the file hashes (the manifest was just computed from these files)."""
    validate_release(release)
    if not built_locally:
        verify_files(source, release)
    try:
        derived = derive_capabilities(source, release["components"])
    except (OSError, KeyError, ValueError) as exc:
        raise VerificationError("the release's files cannot be read as a release") from exc
    if derived != release["capabilities"]:
        raise VerificationError("the capabilities the manifest declares do not match its files")
    return derived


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


def sign_release(manifest: Path, key: Path, *, runner=subprocess.run) -> Path:
    """Sign ``manifest`` with the ssh key ``key`` (``ssh-keygen -Y sign -n equerry-kit``); returns the ``.sig`` path."""
    run = runner(["ssh-keygen", "-Y", "sign", "-q", "-f", str(key), "-n", NAMESPACE, str(manifest)],
                 capture_output=True)
    if run.returncode != 0:
        raise VerificationError("ssh-keygen could not sign the manifest")
    return Path(str(manifest) + ".sig")
