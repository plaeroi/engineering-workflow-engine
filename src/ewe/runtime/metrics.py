"""Observed runtime metrics models."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class RuntimeMetrics(BaseModel):
    """Observed execution metrics for a single workflow run."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    workflow_duration_seconds: float = Field(ge=0.0)
    total_queue_wait_seconds: float = Field(default=0.0, ge=0.0)
    total_worker_startup_seconds: float = Field(default=0.0, ge=0.0)
    total_operation_exec_seconds: float = Field(default=0.0, ge=0.0)
    peak_observed_concurrency: int = Field(default=0, ge=0)
    completed_operations: int = Field(default=0, ge=0)
    failed_operations: int = Field(default=0, ge=0)
    skipped_operations: int = Field(default=0, ge=0)
    cancelled_operations: int = Field(default=0, ge=0)
    cache_hits: int = Field(default=0, ge=0)
    cache_misses: int = Field(default=0, ge=0)
    dropped_events: int = Field(default=0, ge=0)
