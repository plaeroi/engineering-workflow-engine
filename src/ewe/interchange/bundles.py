"""Safe portable scientific experiment and run ZIP bundles."""

from __future__ import annotations

import hashlib
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ewe.artifacts.codecs import decode_strict_json, encode_canonical_json
from ewe.diagnostics.models import ErrorCode
from ewe.exceptions import EweError, ResourceLimitError, SerializationError
from ewe.storage.workspace import Workspace
from ewe.version import BUNDLE_FORMAT_VERSION, __version__


def _validate_archive_member_name(name: str) -> None:
    if not name or name.startswith("/") or name.startswith("\\") or ":" in name:
        raise SerializationError(f"Unsafe archive path '{name}' rejected.")
    parts = Path(name).parts
    if ".." in parts:
        raise SerializationError(f"Path traversal in archive member '{name}' rejected.")


def export_run_bundle(
    workspace: Workspace,
    run_id: str,
    target_zip: str | Path,
) -> Path:
    """Export a persisted run, its workflow revision, provenance, and artifacts to a ZIP bundle."""
    run_row = workspace.db.query_one("SELECT * FROM runs WHERE run_id = ?", (run_id,))
    if run_row is None:
        raise EweError(f"Unknown run '{run_id}'.", code=ErrorCode.INVALID_INPUT)

    rev_row = workspace.db.query_one(
        "SELECT definition_json FROM workflow_revisions WHERE workflow_id = ? AND revision = ?",
        (run_row["workflow_id"], int(run_row["workflow_revision"])),
    )
    if rev_row is None:
        raise EweError("Missing workflow revision for run.", code=ErrorCode.INVALID_WORKFLOW)

    art_rows = workspace.db.query_all(
        "SELECT DISTINCT content_digest, category, media_type FROM artifacts WHERE run_id = ?",
        (run_id,),
    )

    files: dict[str, bytes] = {}
    files["workflow.json"] = rev_row["definition_json"].encode("utf-8")
    files["provenance.json"] = str(run_row["provenance_json"]).encode("utf-8")
    files["results/outputs.json"] = str(run_row["outputs_json"]).encode("utf-8")

    art_index: list[dict[str, str]] = []
    for ar in art_rows:
        digest = str(ar["content_digest"])
        files[f"artifacts/{digest}"] = workspace.store.get_bytes(
            digest, max_bytes=workspace.manifest.storage_limits.max_artifact_bytes
        )
        art_index.append(
            {
                "content_digest": digest,
                "category": str(ar["category"]),
                "media_type": str(ar["media_type"]),
            }
        )

    manifest = {
        "bundle_format_version": BUNDLE_FORMAT_VERSION,
        "runtime_version": __version__,
        "bundle_kind": "run",
        "run_id": run_id,
        "workflow_id": run_row["workflow_id"],
        "workflow_revision": int(run_row["workflow_revision"]),
        "semantic_digest": run_row["semantic_digest"],
        "exported_at_utc": datetime.now(UTC).isoformat(),
        "artifacts": art_index,
    }
    files["manifest.json"] = encode_canonical_json(manifest)

    checksums = {
        name: hashlib.sha256(content).hexdigest() for name, content in sorted(files.items())
    }
    files["checksums.json"] = encode_canonical_json(checksums)

    out_path = Path(target_zip).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in sorted(files.items()):
            zf.writestr(name, content)
    return out_path


def inspect_bundle(
    bundle_path: str | Path,
    *,
    max_files: int = 10_000,
    max_uncompressed_bytes: int = 268_435_456,
    max_expansion_ratio: float = 20.0,
) -> dict[str, Any]:
    """Safely validate a portable bundle's archive entries, bounds, and SHA-256 checksums."""
    path = Path(bundle_path).resolve()
    if not path.is_file():
        raise SerializationError(f"Bundle not found: '{path}'.")

    with zipfile.ZipFile(path, "r") as zf:
        infos = zf.infolist()
        if len(infos) > max_files:
            raise ResourceLimitError(f"Bundle file count {len(infos)} exceeds limit {max_files}.")

        seen_names: set[str] = set()
        total_uncompressed = 0
        total_compressed = 0
        for info in infos:
            _validate_archive_member_name(info.filename)
            if info.filename in seen_names:
                raise SerializationError(f"Duplicate archive entry '{info.filename}' rejected.")
            seen_names.add(info.filename)
            # Reject symlinks (POSIX mode 0o120000 in upper 16 bits of external_attr)
            mode = (info.external_attr >> 16) & 0o170000
            if mode == 0o120000:
                raise SerializationError(f"Symbolic link entry '{info.filename}' rejected.")
            total_uncompressed += info.file_size
            total_compressed += info.compress_size
            if total_uncompressed > max_uncompressed_bytes:
                raise ResourceLimitError("Bundle uncompressed size exceeds limit.")

        if total_compressed > 0 and (total_uncompressed / total_compressed) > max_expansion_ratio:
            raise ResourceLimitError("Bundle compression expansion ratio exceeds limit.")

        if "manifest.json" not in seen_names or "checksums.json" not in seen_names:
            raise SerializationError("Bundle missing required manifest.json or checksums.json.")

        checksums = decode_strict_json(zf.read("checksums.json"))
        manifest = decode_strict_json(zf.read("manifest.json"))
        if not isinstance(checksums, dict) or not isinstance(manifest, dict):
            raise SerializationError("Invalid bundle manifest or checksums structure.")
        if manifest.get("bundle_format_version") != BUNDLE_FORMAT_VERSION:
            raise SerializationError(
                f"Unsupported bundle_format_version '{manifest.get('bundle_format_version')}'."
            )

        for name, expected_sha in checksums.items():
            if name not in seen_names:
                raise SerializationError(f"Checksum references missing archive file '{name}'.")
            actual_sha = hashlib.sha256(zf.read(name)).hexdigest()
            if actual_sha != expected_sha:
                raise SerializationError(f"Bundle checksum mismatch for '{name}'.")

    return {
        "valid": True,
        "manifest": manifest,
        "file_count": len(seen_names),
        "total_uncompressed_bytes": total_uncompressed,
    }


def import_bundle(workspace: Workspace, bundle_path: str | Path) -> dict[str, Any]:
    """Verify and import a portable bundle's artifacts and workflow into a Workspace without executing."""
    limits = workspace.manifest.storage_limits
    info = inspect_bundle(
        bundle_path,
        max_files=limits.max_bundle_files,
        max_uncompressed_bytes=limits.max_bundle_uncompressed_bytes,
        max_expansion_ratio=limits.max_zip_expansion_ratio,
    )
    manifest = info["manifest"]
    imported_artifacts = 0

    with zipfile.ZipFile(Path(bundle_path).resolve(), "r") as zf:
        for art_entry in manifest.get("artifacts", []):
            expected_digest = str(art_entry["content_digest"])
            raw = zf.read(f"artifacts/{expected_digest}")
            actual_digest, _sz = workspace.store.put_bytes(raw, max_bytes=limits.max_artifact_bytes)
            if actual_digest != expected_digest:
                raise SerializationError(
                    f"Imported artifact digest mismatch: {actual_digest} != {expected_digest}."
                )
            imported_artifacts += 1

        outputs = decode_strict_json(zf.read("results/outputs.json"))

    return {
        "imported": True,
        "bundle_kind": manifest.get("bundle_kind"),
        "run_id": manifest.get("run_id"),
        "workflow_id": manifest.get("workflow_id"),
        "imported_artifacts": imported_artifacts,
        "outputs": outputs,
    }
