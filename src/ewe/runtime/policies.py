"""Execution policy contracts for EWE Phase 03 runtime."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from ewe.contracts.limits import ResourceLimits
from ewe.diagnostics.models import ErrorCode

_NON_RETRYABLE_CODES: frozenset[ErrorCode] = frozenset(
    {
        ErrorCode.INVALID_WORKFLOW,
        ErrorCode.DUPLICATE_NODE,
        ErrorCode.GRAPH_CYCLE,
        ErrorCode.UNKNOWN_OPERATION,
        ErrorCode.UNSUPPORTED_OPERATION_VERSION,
        ErrorCode.INVALID_CONFIGURATION,
        ErrorCode.INVALID_INPUT,
        ErrorCode.INCOMPATIBLE_PORT,
        ErrorCode.MISSING_INPUT,
        ErrorCode.RESOURCE_LIMIT_EXCEEDED,
        ErrorCode.DEPENDENCY_FAILED,
        ErrorCode.EXECUTION_CANCELLED,
    }
)


class ExecutionMode(StrEnum):
    """Supported execution backends."""

    SEQUENTIAL = "sequential"
    THREAD = "thread"
    PROCESS = "process"


class FailurePolicy(StrEnum):
    """Failure handling policy for workflow execution."""

    FAIL_FAST = "fail_fast"
    CONTINUE_INDEPENDENT = "continue_independent"
    COLLECT_EXPERIMENT_FAILURES = "collect_experiment_failures"


class CancellationPolicy(StrEnum):
    """Cancellation handling policy."""

    COOPERATIVE = "cooperative"
    TERMINATE_ON_DEADLINE = "terminate_on_deadline"


class CachePolicy(StrEnum):
    """Deterministic computation cache policy."""

    DISABLED = "disabled"
    READ_WRITE = "read_write"
    READ_ONLY = "read_only"


class RetryPolicy(BaseModel):
    """Bounded retry policy for eligible pure operations."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    max_attempts: int = Field(default=1, ge=1, le=10)
    backoff_seconds: float = Field(default=0.0, ge=0.0, le=30.0)
    retryable_error_codes: tuple[ErrorCode, ...] = (ErrorCode.INTERNAL_ERROR,)

    def is_retryable(self, code: ErrorCode) -> bool:
        """Return True only if the error code is explicitly retryable and not deterministic domain/contract."""
        if code in _NON_RETRYABLE_CODES:
            return False
        return code in self.retryable_error_codes


class TimeoutPolicy(BaseModel):
    """Wall-clock deadline configuration using monotonic clocks."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    node_timeout_seconds: float | None = Field(default=None, gt=0.0, le=86_400.0)
    workflow_timeout_seconds: float | None = Field(default=None, gt=0.0, le=86_400.0)
    termination_grace_seconds: float = Field(default=0.5, ge=0.05, le=30.0)


class ExecutionPolicy(BaseModel):
    """Authoritative execution policy governing mode, concurrency, timeouts, caching, and bounds."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    mode: ExecutionMode = ExecutionMode.SEQUENTIAL
    max_concurrent_nodes: int = Field(default=4, ge=1, le=64)
    max_worker_processes: int = Field(default=2, ge=1, le=32)
    max_queued_operations: int = Field(default=256, ge=1, le=4096)
    max_aggregate_memory_mb: int = Field(default=4096, ge=64, le=131_072)
    failure_policy: FailurePolicy = FailurePolicy.FAIL_FAST
    cancellation_policy: CancellationPolicy = CancellationPolicy.COOPERATIVE
    timeout_policy: TimeoutPolicy = Field(default_factory=TimeoutPolicy)
    cache_policy: CachePolicy = CachePolicy.DISABLED
    retry_policy: RetryPolicy = Field(default_factory=RetryPolicy)
    limits: ResourceLimits = Field(default_factory=ResourceLimits)
    native_threads_per_worker: int = Field(default=1, ge=1, le=32)
