"""Resource declarations and thread-safe admission accounting for EWE."""

from __future__ import annotations

import threading
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ewe.diagnostics.models import Diagnostic, ErrorCode
from ewe.exceptions import ResourceLimitError


class OperationResourceSpec(BaseModel):
    """Declared resource hints and concurrency compatibility for an operation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    cpu_weight: int = Field(default=1, ge=1, le=64)
    estimated_memory_mb: int = Field(default=16, ge=1, le=65_536)
    thread_safe: bool = True
    process_compatible: bool = True
    cost_category: Literal["light", "medium", "heavy"] = "light"


class ResourceBudget:
    """Thread-safe shared resource admission controller.

    Note: Memory limits are admission hints based on declared estimated_memory_mb,
    not operating-system cgroup/hard RAM enforcement.
    """

    def __init__(
        self,
        *,
        max_workers: int,
        max_memory_mb: int,
        max_queued: int = 256,
    ) -> None:
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._max_workers = max_workers
        self._max_memory_mb = max_memory_mb
        self._max_queued = max_queued
        self._active_workers = 0
        self._active_memory_mb = 0
        self._peak_active_workers = 0

    @property
    def max_workers(self) -> int:
        return self._max_workers

    @property
    def max_memory_mb(self) -> int:
        return self._max_memory_mb

    @property
    def active_workers(self) -> int:
        with self._lock:
            return self._active_workers

    @property
    def peak_active_workers(self) -> int:
        with self._lock:
            return self._peak_active_workers

    def validate_request(
        self, *, cpu_weight: int, memory_mb: int, label: str = "operation"
    ) -> None:
        """Reject requests that exceed total budget capacity to prevent deadlocks."""
        if cpu_weight > self._max_workers:
            raise ResourceLimitError(
                f"{label} requests cpu_weight={cpu_weight} exceeding max_workers={self._max_workers}.",
                diagnostic=Diagnostic(
                    code=ErrorCode.RESOURCE_LIMIT_EXCEEDED,
                    message=(
                        f"{label} requests cpu_weight={cpu_weight} exceeding "
                        f"max_workers={self._max_workers}."
                    ),
                ),
            )
        if memory_mb > self._max_memory_mb:
            raise ResourceLimitError(
                f"{label} requests estimated_memory_mb={memory_mb} exceeding "
                f"max_aggregate_memory_mb={self._max_memory_mb}.",
                diagnostic=Diagnostic(
                    code=ErrorCode.RESOURCE_LIMIT_EXCEEDED,
                    message=(
                        f"{label} requests estimated_memory_mb={memory_mb} exceeding "
                        f"max_aggregate_memory_mb={self._max_memory_mb}."
                    ),
                ),
            )

    def try_acquire(self, *, cpu_weight: int = 1, memory_mb: int = 16) -> bool:
        """Non-blocking attempt to reserve worker and memory capacity."""
        self.validate_request(cpu_weight=cpu_weight, memory_mb=memory_mb)
        with self._lock:
            if (
                self._active_workers + cpu_weight <= self._max_workers
                and self._active_memory_mb + memory_mb <= self._max_memory_mb
            ):
                self._active_workers += cpu_weight
                self._active_memory_mb += memory_mb
                if self._active_workers > self._peak_active_workers:
                    self._peak_active_workers = self._active_workers
                return True
            return False

    def release(self, *, cpu_weight: int = 1, memory_mb: int = 16) -> None:
        """Release reserved worker and memory capacity."""
        with self._lock:
            self._active_workers = max(0, self._active_workers - cpu_weight)
            self._active_memory_mb = max(0, self._active_memory_mb - memory_mb)
            self._cond.notify_all()
