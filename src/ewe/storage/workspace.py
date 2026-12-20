"""Local EWE workspace lifecycle, single-writer ownership, and consistency checks."""

from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ewe.artifacts.codecs import decode_strict_json, encode_canonical_json
from ewe.artifacts.models import ArtifactCategory, ArtifactMetadata
from ewe.diagnostics.models import ErrorCode
from ewe.exceptions import EweError
from ewe.storage.artifact_store import ContentAddressedStore
from ewe.storage.contracts import StorageLimits, WorkspaceAccessMode, WorkspaceManifest
from ewe.storage.database import MetadataDatabase
from ewe.version import DB_SCHEMA_VERSION, WORKSPACE_FORMAT_VERSION, __version__


class Workspace:
    """Explicit local EWE workspace coordinating SQLite metadata and CAS artifacts.

    Concurrency model: Enforces single-writer ownership via an exclusive `.writer.lock`
    file (`O_CREAT | O_EXCL`) when opened in `SINGLE_WRITER` mode, while permitting
    `READ_ONLY` inspection.
    """

    def __init__(
        self,
        root: Path,
        manifest: WorkspaceManifest,
        db: MetadataDatabase,
        store: ContentAddressedStore,
        *,
        mode: WorkspaceAccessMode,
        lock_path: Path | None = None,
    ) -> None:
        self._root = root.resolve()
        self._manifest = manifest
        self._db = db
        self._store = store
        self._mode = mode
        self._lock_path = lock_path
        self._io_lock = threading.RLock()
        self._closed = False

    @classmethod
    def init(
        cls,
        path: str | Path,
        *,
        workspace_id: str | None = None,
        limits: StorageLimits | None = None,
        exist_ok: bool = False,
    ) -> Workspace:
        """Initialize a new local EWE workspace directory."""
        root = Path(path).resolve()
        manifest_path = root / "workspace.json"
        if manifest_path.exists() and not exist_ok:
            raise EweError(
                f"Workspace already exists at '{root}'.",
                code=ErrorCode.INVALID_WORKFLOW,
            )
        root.mkdir(parents=True, exist_ok=True)
        for sub in ("artifacts", "staging", "exports", "diagnostics"):
            (root / sub).mkdir(parents=True, exist_ok=True)

        if manifest_path.exists():
            return cls.open(root, mode=WorkspaceAccessMode.SINGLE_WRITER)

        manifest = WorkspaceManifest(
            workspace_id=workspace_id or f"ws-{uuid.uuid4().hex[:12]}",
            format_version=WORKSPACE_FORMAT_VERSION,
            db_schema_version=DB_SCHEMA_VERSION,
            created_at_utc=datetime.now(UTC),
            runtime_version=__version__,
            storage_limits=limits or StorageLimits(),
        )
        manifest_path.write_text(
            json.dumps(manifest.model_dump(mode="json"), indent=2) + "\n",
            encoding="utf-8",
        )
        return cls.open(root, mode=WorkspaceAccessMode.SINGLE_WRITER)

    @classmethod
    def open(
        cls,
        path: str | Path,
        *,
        mode: WorkspaceAccessMode = WorkspaceAccessMode.SINGLE_WRITER,
    ) -> Workspace:
        """Open an existing EWE workspace in SINGLE_WRITER or READ_ONLY mode."""
        root = Path(path).resolve()
        manifest_path = root / "workspace.json"
        if not manifest_path.is_file():
            raise EweError(
                f"No EWE workspace found at '{root}' (missing workspace.json).",
                code=ErrorCode.INVALID_WORKFLOW,
            )
        manifest = WorkspaceManifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))
        if manifest.format_version != WORKSPACE_FORMAT_VERSION:
            raise EweError(
                f"Unsupported workspace format_version '{manifest.format_version}'.",
                code=ErrorCode.INVALID_WORKFLOW,
            )

        lock_path: Path | None = None
        if mode == WorkspaceAccessMode.SINGLE_WRITER:
            lock_path = root / ".writer.lock"
            try:
                fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_RDWR)
                try:
                    os.write(
                        fd,
                        json.dumps(
                            {"pid": os.getpid(), "acquired_at_utc": datetime.now(UTC).isoformat()}
                        ).encode("utf-8"),
                    )
                finally:
                    os.close(fd)
            except FileExistsError as exc:
                raise EweError(
                    f"Workspace '{root}' is already locked by another writer (.writer.lock).",
                    code=ErrorCode.INVALID_WORKFLOW,
                ) from exc

        try:
            db = MetadataDatabase(
                root / "metadata.sqlite3",
                read_only=(mode == WorkspaceAccessMode.READ_ONLY),
            )
            store = ContentAddressedStore(root)
        except BaseException:
            if lock_path is not None and lock_path.exists():
                lock_path.unlink(missing_ok=True)
            raise

        return cls(
            root=root,
            manifest=manifest,
            db=db,
            store=store,
            mode=mode,
            lock_path=lock_path,
        )

    @staticmethod
    def lock_info(path: str | Path) -> dict[str, Any]:
        """Inspect workspace single-writer lock state without modifying or removing it."""
        root = Path(path).resolve()
        lock_path = root / ".writer.lock"
        if not lock_path.exists():
            return {"locked": False, "lock_path": str(lock_path)}
        try:
            payload = json.loads(lock_path.read_text(encoding="utf-8"))
        except Exception:
            payload = {}
        return {"locked": True, "lock_path": str(lock_path), "metadata": payload}

    @property
    def root(self) -> Path:
        return self._root

    @property
    def manifest(self) -> WorkspaceManifest:
        return self._manifest

    @property
    def mode(self) -> WorkspaceAccessMode:
        return self._mode

    @property
    def db(self) -> MetadataDatabase:
        return self._db

    @property
    def store(self) -> ContentAddressedStore:
        return self._store

    def __enter__(self) -> Workspace:
        return self

    def __exit__(self, _exc_type: Any, _exc: Any, _tb: Any) -> None:
        self.close()

    def close(self) -> None:
        with self._io_lock:
            if self._closed:
                return
            self._closed = True
            try:
                self._db.close()
            finally:
                if self._lock_path is not None:
                    self._lock_path.unlink(missing_ok=True)

    def store_json_artifact(
        self,
        data: Any,
        *,
        category: ArtifactCategory,
        media_type: str = "application/json",
        quantity_kind: str | None = None,
        unit: str | None = None,
        reference_frame: str | None = None,
        shape: tuple[int, ...] | None = None,
        dtype: str | None = None,
        producer_operation_id: str | None = None,
        producer_operation_version: str | None = None,
        run_id: str | None = None,
        node_id: str | None = None,
        scientific_metadata: dict[str, Any] | None = None,
        owner_kind: str = "workspace",
        owner_id: str | None = None,
    ) -> ArtifactMetadata:
        """Persist a JSON artifact via CAS staging -> publish -> SQLite metadata commit."""
        raw = encode_canonical_json(data)
        return self.store_bytes_artifact(
            raw,
            category=category,
            media_type=media_type,
            quantity_kind=quantity_kind,
            unit=unit,
            reference_frame=reference_frame,
            shape=shape,
            dtype=dtype,
            producer_operation_id=producer_operation_id,
            producer_operation_version=producer_operation_version,
            run_id=run_id,
            node_id=node_id,
            scientific_metadata=scientific_metadata,
            owner_kind=owner_kind,
            owner_id=owner_id,
        )

    def store_bytes_artifact(
        self,
        raw: bytes,
        *,
        category: ArtifactCategory,
        media_type: str,
        quantity_kind: str | None = None,
        unit: str | None = None,
        reference_frame: str | None = None,
        shape: tuple[int, ...] | None = None,
        dtype: str | None = None,
        producer_operation_id: str | None = None,
        producer_operation_version: str | None = None,
        run_id: str | None = None,
        node_id: str | None = None,
        scientific_metadata: dict[str, Any] | None = None,
        owner_kind: str = "workspace",
        owner_id: str | None = None,
    ) -> ArtifactMetadata:
        """Write bytes to CAS atomically, then commit ArtifactMetadata + reference in SQLite."""
        with self._io_lock:
            digest, byte_size = self._store.put_bytes(
                raw, max_bytes=self._manifest.storage_limits.max_artifact_bytes
            )
            artifact_id = f"art-{uuid.uuid4().hex}"
            now = datetime.now(UTC)
            meta = ArtifactMetadata(
                artifact_id=artifact_id,
                content_digest=digest,
                category=category,
                media_type=media_type,
                byte_size=byte_size,
                quantity_kind=quantity_kind,
                unit=unit,
                reference_frame=reference_frame,
                shape=shape,
                dtype=dtype,
                producer_operation_id=producer_operation_id,
                producer_operation_version=producer_operation_version,
                run_id=run_id,
                node_id=node_id,
                scientific_metadata=scientific_metadata or {},
                created_at_utc=now,
            )
            with self._db.transaction() as conn:
                conn.execute(
                    """
                    INSERT INTO artifacts (
                        artifact_id, content_digest, hash_algorithm, format_version,
                        category, media_type, byte_size, quantity_kind, unit,
                        reference_frame, shape_json, dtype, producer_operation_id,
                        producer_operation_version, run_id, node_id,
                        scientific_metadata_json, created_at_utc
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        meta.artifact_id,
                        meta.content_digest,
                        meta.hash_algorithm,
                        meta.format_version,
                        meta.category.value,
                        meta.media_type,
                        meta.byte_size,
                        meta.quantity_kind,
                        meta.unit,
                        meta.reference_frame,
                        json.dumps(list(meta.shape)) if meta.shape is not None else None,
                        meta.dtype,
                        meta.producer_operation_id,
                        meta.producer_operation_version,
                        meta.run_id,
                        meta.node_id,
                        json.dumps(meta.scientific_metadata),
                        meta.created_at_utc.isoformat(),
                    ),
                )
                conn.execute(
                    """
                    INSERT INTO artifact_references (
                        artifact_id, content_digest, owner_kind, owner_id, created_at_utc
                    ) VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        meta.artifact_id,
                        meta.content_digest,
                        owner_kind,
                        owner_id or self._manifest.workspace_id,
                        now.isoformat(),
                    ),
                )
            return meta

    def get_artifact_metadata(self, artifact_id: str) -> ArtifactMetadata:
        """Retrieve ArtifactMetadata by artifact_id."""
        row = self._db.query_one("SELECT * FROM artifacts WHERE artifact_id = ?", (artifact_id,))
        if row is None:
            raise EweError(f"Unknown artifact '{artifact_id}'.", code=ErrorCode.INVALID_INPUT)
        shape_raw = row["shape_json"]
        shape = tuple(json.loads(shape_raw)) if shape_raw is not None else None
        return ArtifactMetadata(
            artifact_id=row["artifact_id"],
            content_digest=row["content_digest"],
            hash_algorithm=row["hash_algorithm"],
            format_version=row["format_version"],
            category=ArtifactCategory(row["category"]),
            media_type=row["media_type"],
            byte_size=int(row["byte_size"]),
            quantity_kind=row["quantity_kind"],
            unit=row["unit"],
            reference_frame=row["reference_frame"],
            shape=shape,
            dtype=row["dtype"],
            producer_operation_id=row["producer_operation_id"],
            producer_operation_version=row["producer_operation_version"],
            run_id=row["run_id"],
            node_id=row["node_id"],
            scientific_metadata=json.loads(row["scientific_metadata_json"]),
            created_at_utc=datetime.fromisoformat(row["created_at_utc"]),
        )

    def load_json_artifact(self, artifact_id: str) -> Any:
        """Load and integrity-verify a JSON artifact by artifact_id."""
        meta = self.get_artifact_metadata(artifact_id)
        raw = self._store.get_bytes(
            meta.content_digest,
            max_bytes=self._manifest.storage_limits.max_artifact_bytes,
        )
        return decode_strict_json(raw, max_bytes=self._manifest.storage_limits.max_artifact_bytes)

    def verify_integrity(self) -> dict[str, Any]:
        """Perform comprehensive read-only workspace integrity inspection."""
        db_ok, db_errors = self._db.integrity_check()
        issues: list[str] = list(db_errors)

        # Check all referenced artifacts
        rows = self._db.query_all("SELECT DISTINCT content_digest FROM artifacts")
        referenced_digests = {str(r["content_digest"]) for r in rows}
        missing_artifacts: list[str] = []
        corrupt_artifacts: list[str] = []

        for digest in sorted(referenced_digests):
            ok, _size, err = self._store.verify_digest(digest)
            if not ok:
                if err and "missing" in err.lower():
                    missing_artifacts.append(digest)
                else:
                    corrupt_artifacts.append(digest)
                issues.append(f"Artifact {digest}: {err}")

        on_disk = set(self._store.list_digests())
        unreferenced = sorted(on_disk - referenced_digests)
        staging_leftovers = [p.name for p in self._store.list_staging_files()]
        interrupted_runs = [
            str(r["run_id"])
            for r in self._db.query_all("SELECT run_id FROM runs WHERE state = 'RUNNING'")
        ]

        return {
            "healthy": len(issues) == 0 and db_ok,
            "database_ok": db_ok,
            "referenced_artifact_count": len(referenced_digests),
            "missing_artifacts": missing_artifacts,
            "corrupt_artifacts": corrupt_artifacts,
            "unreferenced_artifacts": unreferenced,
            "staging_files": staging_leftovers,
            "interrupted_runs": interrupted_runs,
            "issues": issues,
        }
