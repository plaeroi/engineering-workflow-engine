"""Deterministic, bounded, integrity-checked in-memory computation cache with single-flight."""

from __future__ import annotations

import copy
import hashlib
import json
import platform
import threading
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from ewe.planning.canonical import canonical_json_bytes, sha256_canonical
from ewe.registry.contracts import (
    DeterminismLevel,
    RegisteredOperation,
    SideEffectClass,
)
from ewe.runtime.cancellation import CancellationToken
from ewe.version import __version__

CACHE_FORMAT_VERSION = "1.1.0"


def requires_instance_identity(operation: RegisteredOperation) -> bool:
    """Captured state cannot be verified by a function's bytecode alone.

    Such handlers are scoped to a registration lifetime, never durable identity.
    As with all declared-pure operations, state must not change during that lifetime.
    """
    handler = operation.handler
    return bool(
        getattr(handler, "__code__", None) is None
        or getattr(handler, "__closure__", None)
        or getattr(handler, "__defaults__", None)
        or getattr(handler, "__kwdefaults__", None)
    )


def is_cache_eligible(operation: RegisteredOperation) -> bool:
    """Return True if an operation's contract permits deterministic caching."""
    return (
        operation.spec.side_effect == SideEffectClass.PURE_COMPUTATION
        and operation.spec.determinism == DeterminismLevel.DECLARED_DETERMINISTIC
    )


def compute_implementation_identity(operation: RegisteredOperation) -> str:
    """Compute a best-effort in-process implementation fingerprint for cache/recovery keying."""
    handler = operation.handler
    code_obj = getattr(handler, "__code__", None)
    code_hex = hashlib.sha256(code_obj.co_code).hexdigest() if code_obj is not None else "no_code"
    consts_repr = [repr(c) for c in code_obj.co_consts] if code_obj is not None else []
    payload = {
        "spec": operation.spec.model_dump(mode="json"),
        "module": getattr(handler, "__module__", "unknown"),
        "qualname": getattr(handler, "__qualname__", "unknown"),
        "code_sha256": code_hex,
        "consts": consts_repr,
        "instance_identity": (
            operation.instance_identity if requires_instance_identity(operation) else None
        ),
    }
    return sha256_canonical(payload)


def _implementation_identity(operation: RegisteredOperation) -> str:
    return compute_implementation_identity(operation)


def compute_cache_key(
    operation: RegisteredOperation,
    validated_inputs: dict[str, Any],
    validated_config: dict[str, Any],
    *,
    seed: int | None = None,
) -> str:
    """Construct a deterministic SHA-256 cache key."""
    payload = {
        "cache_format_version": CACHE_FORMAT_VERSION,
        "runtime_version": __version__,
        "python_version": platform.python_version(),
        "operation_id": operation.spec.operation_id,
        "operation_version": operation.spec.version,
        "implementation_identity": _implementation_identity(operation),
        "config": validated_config,
        "inputs": validated_inputs,
        "seed": seed,
    }
    return sha256_canonical(payload)


@dataclass(slots=True)
class _CacheEntry:
    serialized_json: str
    integrity_sha256: str


@dataclass(frozen=True, slots=True)
class CacheStats:
    """Snapshot of cache utilization and integrity counters."""

    entries: int
    max_entries: int
    hits: int
    misses: int
    evictions: int
    corrupt_rejected: int


class _SingleFlightSlot:
    def __init__(self) -> None:
        self.event = threading.Event()
        self.result: dict[str, Any] | None = None
        self.succeeded: bool = False
        self.error_message: str | None = None


class ComputationCache:
    """Thread-safe, bounded, JSON-serialized in-memory result cache with single-flight."""

    def __init__(self, *, max_entries: int = 1024) -> None:
        if max_entries < 1:
            raise ValueError("max_entries must be >= 1.")
        self._lock = threading.Lock()
        self._max_entries = max_entries
        self._entries: OrderedDict[str, _CacheEntry] = OrderedDict()
        self._inflight: dict[str, _SingleFlightSlot] = {}
        self._hits = 0
        self._misses = 0
        self._evictions = 0
        self._corrupt_rejected = 0

    def stats(self) -> CacheStats:
        """Return a thread-safe snapshot of cache statistics."""
        with self._lock:
            return CacheStats(
                entries=len(self._entries),
                max_entries=self._max_entries,
                hits=self._hits,
                misses=self._misses,
                evictions=self._evictions,
                corrupt_rejected=self._corrupt_rejected,
            )

    def clear(self) -> int:
        """Clear all cached entries and return the number of entries removed."""
        with self._lock:
            count = len(self._entries)
            self._entries.clear()
            return count

    def invalidate(self, cache_key: str) -> bool:
        """Remove a specific cache key if present."""
        with self._lock:
            return self._entries.pop(cache_key, None) is not None

    def get(self, cache_key: str) -> dict[str, Any] | None:
        """Retrieve and integrity-verify a cached output dict, returning an isolated copy."""
        with self._lock:
            entry = self._entries.get(cache_key)
            if entry is None:
                self._misses += 1
                return None
            actual_sha = hashlib.sha256(entry.serialized_json.encode("utf-8")).hexdigest()
            if actual_sha != entry.integrity_sha256:
                # Corrupt entry: evict safely
                self._entries.pop(cache_key, None)
                self._corrupt_rejected += 1
                self._misses += 1
                return None
            try:
                decoded = json.loads(entry.serialized_json)
            except json.JSONDecodeError:
                self._entries.pop(cache_key, None)
                self._corrupt_rejected += 1
                self._misses += 1
                return None
            if not isinstance(decoded, dict):
                self._entries.pop(cache_key, None)
                self._corrupt_rejected += 1
                self._misses += 1
                return None
            self._entries.move_to_end(cache_key)
            self._hits += 1
            return copy.deepcopy(decoded)

    def put(self, cache_key: str, outputs: dict[str, Any]) -> None:
        """Serialize outputs as canonical JSON and store with SHA-256 integrity digest."""
        raw_bytes = canonical_json_bytes(outputs)
        serialized = raw_bytes.decode("utf-8")
        digest = hashlib.sha256(raw_bytes).hexdigest()
        with self._lock:
            if cache_key in self._entries:
                self._entries.move_to_end(cache_key)
            self._entries[cache_key] = _CacheEntry(
                serialized_json=serialized,
                integrity_sha256=digest,
            )
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)
                self._evictions += 1

    def inject_corrupt_entry_for_test(self, cache_key: str, bad_json: str) -> None:
        """Test helper to simulate a corrupted cache entry."""
        with self._lock:
            self._entries[cache_key] = _CacheEntry(
                serialized_json=bad_json,
                integrity_sha256="0" * 64,
            )

    def get_or_compute_single_flight(
        self,
        cache_key: str,
        compute_fn: Callable[[], dict[str, Any]],
        *,
        cancellation_token: CancellationToken | None = None,
    ) -> tuple[dict[str, Any], bool]:
        """Return (outputs, cache_hit) using single-flight deduplication for concurrent callers."""
        cached = self.get(cache_key)
        if cached is not None:
            return cached, True

        is_leader = False
        with self._lock:
            slot = self._inflight.get(cache_key)
            if slot is None:
                slot = _SingleFlightSlot()
                self._inflight[cache_key] = slot
                is_leader = True

        if not is_leader:
            while not slot.event.wait(timeout=0.02):
                if cancellation_token is not None and cancellation_token.is_cancelled:
                    raise InterruptedError("Waiter cancelled while awaiting single-flight cache.")
            if slot.succeeded and slot.result is not None:
                return copy.deepcopy(slot.result), True
            raise RuntimeError(slot.error_message or "Single-flight computation failed.")

        try:
            result = compute_fn()
            self.put(cache_key, result)
            slot.result = copy.deepcopy(result)
            slot.succeeded = True
            return copy.deepcopy(result), False
        except Exception as exc:
            slot.succeeded = False
            slot.error_message = str(exc)
            raise
        finally:
            slot.event.set()
            with self._lock:
                if self._inflight.get(cache_key) is slot:
                    self._inflight.pop(cache_key, None)
