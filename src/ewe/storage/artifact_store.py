"""Content-addressed SHA-256 artifact storage with staging and integrity checks."""

from __future__ import annotations

import hashlib
import os
import re
import uuid
from pathlib import Path
from typing import BinaryIO

from ewe.diagnostics.models import ErrorCode
from ewe.exceptions import EweError, ResourceLimitError, SerializationError

_DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")
_CHUNK_SIZE = 65_536


def validate_sha256_digest(digest: str) -> str:
    """Strictly validate a 64-character lowercase SHA-256 hex digest."""
    if not _DIGEST_RE.match(digest):
        raise SerializationError(
            f"Invalid SHA-256 digest format: '{digest}'.",
            code=ErrorCode.INVALID_INPUT,
        )
    return digest


def _reject_symlink(path: Path) -> None:
    if path.is_symlink():
        raise EweError(
            f"Refusing to traverse or operate on symbolic link/reparse point: '{path}'.",
            code=ErrorCode.INVALID_INPUT,
        )


class ContentAddressedStore:
    """SHA-256 content-addressed artifact store using atomic staging publication.

    Layout: `<root>/artifacts/sha256/<d[0:2]>/<d[2:4]>/<d>`
    Staging: `<root>/staging/<uuid>.tmp`

    Durability note: Uses temporary staging files, `flush()`, `os.fsync()`, and
    `os.replace()`. Directory fsync is not portable on Windows. Does not claim
    resilience to physical disk failure or sudden power loss.
    """

    def __init__(self, workspace_root: Path) -> None:
        self._root = workspace_root.resolve()
        self._artifacts_dir = self._root / "artifacts" / "sha256"
        self._staging_dir = self._root / "staging"
        self._artifacts_dir.mkdir(parents=True, exist_ok=True)
        self._staging_dir.mkdir(parents=True, exist_ok=True)

    def path_for_digest(self, digest: str) -> Path:
        """Compute validated deterministic path for a SHA-256 digest."""
        valid = validate_sha256_digest(digest)
        target = (self._artifacts_dir / valid[:2] / valid[2:4] / valid).resolve()
        if not target.is_relative_to(self._artifacts_dir):
            raise SerializationError("Digest path escaped artifact root.")
        return target

    def put_bytes(self, data: bytes, *, max_bytes: int = 33_554_432) -> tuple[str, int]:
        """Store raw bytes atomically via staging and return (sha256_digest, byte_size)."""
        if len(data) > max_bytes:
            raise ResourceLimitError(
                f"Artifact size ({len(data)} bytes) exceeds max_artifact_bytes={max_bytes}."
            )
        return self.put_stream(memoryview(data), max_bytes=max_bytes)

    def put_stream(
        self,
        source: BinaryIO | memoryview | bytes,
        *,
        max_bytes: int = 33_554_432,
    ) -> tuple[str, int]:
        """Stream artifact bytes into staging, verify integrity, and publish atomically."""
        tmp_path = self._staging_dir / f"{uuid.uuid4().hex}.tmp"
        _reject_symlink(self._staging_dir)
        hasher = hashlib.sha256()
        total = 0

        try:
            with tmp_path.open("wb") as fh:
                if isinstance(source, bytes | memoryview):
                    mv = memoryview(source)
                    for offset in range(0, len(mv), _CHUNK_SIZE):
                        chunk = mv[offset : offset + _CHUNK_SIZE]
                        total += len(chunk)
                        if total > max_bytes:
                            raise ResourceLimitError(
                                f"Artifact stream exceeded max_artifact_bytes={max_bytes}."
                            )
                        hasher.update(chunk)
                        fh.write(chunk)
                else:
                    while True:
                        chunk_b = source.read(_CHUNK_SIZE)
                        if not chunk_b:
                            break
                        total += len(chunk_b)
                        if total > max_bytes:
                            raise ResourceLimitError(
                                f"Artifact stream exceeded max_artifact_bytes={max_bytes}."
                            )
                        hasher.update(chunk_b)
                        fh.write(chunk_b)
                fh.flush()
                os.fsync(fh.fileno())

            digest = hasher.hexdigest()
            target = self.path_for_digest(digest)
            target.parent.mkdir(parents=True, exist_ok=True)
            _reject_symlink(target.parent)

            if target.exists():
                _reject_symlink(target)
                ok, existing_size, err = self.verify_digest(digest)
                if not ok or existing_size != total:
                    raise EweError(
                        f"Existing artifact '{digest}' is corrupt ({err}); refusing overwrite.",
                        code=ErrorCode.INTERNAL_ERROR,
                    )
                tmp_path.unlink(missing_ok=True)
                return digest, total

            os.replace(tmp_path, target)
            return digest, total
        except BaseException:
            tmp_path.unlink(missing_ok=True)
            raise

    def exists(self, digest: str) -> bool:
        """Return True if the artifact file exists on disk."""
        target = self.path_for_digest(digest)
        return target.is_file() and not target.is_symlink()

    def verify_digest(self, digest: str) -> tuple[bool, int | None, str | None]:
        """Stream-verify an artifact's SHA-256 digest without full-file memory allocation."""
        target = self.path_for_digest(digest)
        if target.is_symlink():
            return False, None, "Artifact path is a symbolic link."
        if not target.is_file():
            return False, None, "Artifact file missing."
        hasher = hashlib.sha256()
        total = 0
        try:
            with target.open("rb") as fh:
                while True:
                    chunk = fh.read(_CHUNK_SIZE)
                    if not chunk:
                        break
                    total += len(chunk)
                    hasher.update(chunk)
        except OSError as exc:
            return False, None, f"I/O error reading artifact: {exc}"
        if hasher.hexdigest() != digest:
            return False, total, "SHA-256 digest mismatch (corrupt artifact)."
        return True, total, None

    def get_bytes(self, digest: str, *, max_bytes: int = 33_554_432) -> bytes:
        """Read and integrity-verify artifact bytes."""
        target = self.path_for_digest(digest)
        _reject_symlink(target)
        if not target.is_file():
            raise EweError(
                f"Missing artifact '{digest}'.",
                code=ErrorCode.INVALID_INPUT,
            )
        size = target.stat().st_size
        if size > max_bytes:
            raise ResourceLimitError(f"Artifact '{digest}' ({size} bytes) exceeds limit.")
        data = target.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise EweError(
                f"Corrupt artifact '{digest}': SHA-256 mismatch.",
                code=ErrorCode.INTERNAL_ERROR,
            )
        return data

    def list_digests(self) -> tuple[str, ...]:
        """Return all valid SHA-256 digests currently stored on disk."""
        digests: list[str] = []
        if not self._artifacts_dir.exists():
            return ()
        for p in self._artifacts_dir.rglob("*"):
            if p.is_file() and not p.is_symlink() and _DIGEST_RE.match(p.name):
                digests.append(p.name)
        return tuple(sorted(digests))

    def list_staging_files(self) -> tuple[Path, ...]:
        """Return any leftover staging files."""
        if not self._staging_dir.exists():
            return ()
        return tuple(sorted(p for p in self._staging_dir.iterdir() if p.is_file()))

    def delete_unreferenced_digest(self, digest: str) -> bool:
        """Delete a specific artifact file by validated digest (for authorized GC only)."""
        target = self.path_for_digest(digest)
        _reject_symlink(target)
        if target.is_file():
            target.unlink()
            return True
        return False
