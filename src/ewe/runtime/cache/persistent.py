"""Durable SQLite + CAS computation cache extending ComputationCache."""

from __future__ import annotations

import contextlib
import copy
import platform
from datetime import UTC, datetime
from typing import Any

from ewe.artifacts.models import ArtifactCategory
from ewe.planning.canonical import sha256_canonical
from ewe.registry.contracts import RegisteredOperation
from ewe.runtime.cache.store import (
    CACHE_FORMAT_VERSION,
    CacheStats,
    ComputationCache,
    is_cache_eligible,
    requires_instance_identity,
)
from ewe.storage.workspace import Workspace


def has_verifiable_persistent_identity(operation: RegisteredOperation) -> bool:
    """Return True if the handler has a stable module/qualname identity for durable caching.

    Lambdas and local closures (`<locals>`) are excluded from durable persistence
    to prevent cross-session identity ambiguity.
    """
    handler = operation.handler
    name = getattr(handler, "__name__", "<lambda>")
    qualname = getattr(handler, "__qualname__", "<lambda>")
    module = getattr(handler, "__module__", "")
    if (
        name == "<lambda>"
        or "<locals>" in qualname
        or not module
        or requires_instance_identity(operation)
    ):
        return False
    return getattr(handler, "__code__", None) is not None


class PersistentComputationCache(ComputationCache):
    """Two-tier deterministic cache backed by in-memory LRU + SQLite/CAS in a Workspace."""

    def __init__(self, workspace: Workspace, *, max_memory_entries: int = 1024) -> None:
        super().__init__(max_entries=max_memory_entries)
        self._ws = workspace
        self._db_hits = 0
        self._db_misses = 0

    def get(self, cache_key: str) -> dict[str, Any] | None:
        mem_hit = super().get(cache_key)
        if mem_hit is not None:
            return mem_hit

        row = self._ws.db.query_one(
            "SELECT * FROM cache_entries WHERE cache_key = ?",
            (cache_key,),
        )
        if row is None:
            self._db_misses += 1
            return None

        if (
            row["cache_format_version"] != CACHE_FORMAT_VERSION
            or row["python_version"] != platform.python_version()
        ):
            self._db_misses += 1
            return None

        art_id = str(row["output_artifact_id"])
        expected_digest = str(row["output_content_digest"])
        try:
            ok, _sz, _err = self._ws.store.verify_digest(expected_digest)
            if not ok:
                self._remove_corrupt_cache_row(cache_key)
                self._db_misses += 1
                return None
            decoded = self._ws.load_json_artifact(art_id)
            if not isinstance(decoded, dict):
                self._remove_corrupt_cache_row(cache_key)
                self._db_misses += 1
                return None
        except Exception:
            self._remove_corrupt_cache_row(cache_key)
            self._db_misses += 1
            return None

        self._ws.db.execute(
            "UPDATE cache_entries SET last_accessed_at_utc = ?, hit_count = hit_count + 1 "
            "WHERE cache_key = ?",
            (datetime.now(UTC).isoformat(), cache_key),
        )
        self._db_hits += 1
        super().put(cache_key, decoded)
        return copy.deepcopy(decoded)

    def _remove_corrupt_cache_row(self, cache_key: str) -> None:
        with contextlib.suppress(Exception):
            self._ws.db.execute("DELETE FROM cache_entries WHERE cache_key = ?", (cache_key,))

    def put_for_operation(
        self,
        cache_key: str,
        outputs: dict[str, Any],
        operation: RegisteredOperation,
    ) -> None:
        """Persist eligible operation outputs to CAS + SQLite cache_entries."""
        super().put(cache_key, outputs)
        if not is_cache_eligible(operation) or not has_verifiable_persistent_identity(operation):
            return

        impl_digest = sha256_canonical(
            {
                "spec": operation.spec.model_dump(mode="json"),
                "module": getattr(operation.handler, "__module__", ""),
                "qualname": getattr(operation.handler, "__qualname__", ""),
            }
        )
        art = self._ws.store_json_artifact(
            outputs,
            category=ArtifactCategory.EXECUTION_MANIFEST,
            producer_operation_id=operation.spec.operation_id,
            producer_operation_version=operation.spec.version,
            owner_kind="cache",
            owner_id=cache_key,
        )
        now = datetime.now(UTC).isoformat()
        with self._ws.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO cache_entries (
                    cache_key, operation_id, operation_version, implementation_digest,
                    cache_format_version, python_version, output_artifact_id,
                    output_content_digest, created_at_utc, last_accessed_at_utc, hit_count
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                ON CONFLICT(cache_key) DO UPDATE SET
                    output_artifact_id = excluded.output_artifact_id,
                    output_content_digest = excluded.output_content_digest,
                    last_accessed_at_utc = excluded.last_accessed_at_utc
                """,
                (
                    cache_key,
                    operation.spec.operation_id,
                    operation.spec.version,
                    impl_digest,
                    CACHE_FORMAT_VERSION,
                    platform.python_version(),
                    art.artifact_id,
                    art.content_digest,
                    now,
                    now,
                ),
            )

    def clear(self) -> int:
        """Clear in-memory and persistent cache_entries (preserving referenced run artifacts)."""
        mem_removed = super().clear()
        row = self._ws.db.query_one("SELECT COUNT(*) AS cnt FROM cache_entries")
        db_count = int(row["cnt"]) if row is not None else 0
        self._ws.db.execute("DELETE FROM cache_entries")
        return max(mem_removed, db_count)

    def stats(self) -> CacheStats:
        base = super().stats()
        row = self._ws.db.query_one("SELECT COUNT(*) AS cnt FROM cache_entries")
        db_entries = int(row["cnt"]) if row is not None else 0
        return CacheStats(
            entries=max(base.entries, db_entries),
            max_entries=base.max_entries,
            hits=base.hits + self._db_hits,
            misses=base.misses,
            evictions=base.evictions,
            corrupt_rejected=base.corrupt_rejected,
        )
