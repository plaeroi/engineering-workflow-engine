"""Structured execution event models and thread-safe bounded event collector."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class EventType(StrEnum):
    """Typed lifecycle events emitted during validation, scheduling, and execution."""

    WORKFLOW_VALIDATION_STARTED = "workflow.validation.started"
    WORKFLOW_VALIDATION_COMPLETED = "workflow.validation.completed"
    WORKFLOW_EXECUTION_STARTED = "workflow.execution.started"
    OPERATION_QUEUED = "operation.queued"
    RESOURCE_ADMISSION_DELAYED = "resource.admission.delayed"
    WORKER_ASSIGNED = "worker.assigned"
    WORKER_STARTED = "worker.started"
    WORKER_TERMINATED = "worker.terminated"
    NODE_READY = "node.ready"
    NODE_STARTED = "node.started"
    CACHE_HIT = "cache.hit"
    CACHE_MISS = "cache.miss"
    RETRY_SCHEDULED = "retry.scheduled"
    DEADLINE_EXCEEDED = "deadline.exceeded"
    NODE_COMPLETED = "node.completed"
    NODE_FAILED = "node.failed"
    NODE_SKIPPED = "node.skipped"
    NODE_CANCELLED = "node.cancelled"
    CANCELLATION_REQUESTED = "workflow.cancellation.requested"
    WORKFLOW_EXECUTION_COMPLETED = "workflow.execution.completed"
    EXPERIMENT_CASE_STARTED = "experiment.case.started"
    EXPERIMENT_CASE_COMPLETED = "experiment.case.completed"
    EXPERIMENT_COMPLETED = "experiment.completed"


class ExecutionEvent(BaseModel):
    """Immutable, serializable execution event suitable for UI/stream consumers."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    event_id: str
    run_id: str
    node_id: str | None = None
    event_type: EventType
    sequence: int = Field(ge=1)
    timestamp_utc: datetime
    payload: dict[str, Any] = Field(default_factory=dict)


EventCallback = Callable[[ExecutionEvent], None]


class EventCollector:
    """Thread-safe collector emitting monotonically sequenced execution events up to a bound."""

    def __init__(
        self,
        run_id: str,
        *,
        max_events: int = 10_000,
        callback: EventCallback | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self._run_id = run_id
        self._max_events = max_events
        self._callback = callback
        self._sequence = 0
        self._events: list[ExecutionEvent] = []
        self._dropped_count = 0

    @property
    def dropped_count(self) -> int:
        """Number of events dropped because max_events was reached."""
        with self._lock:
            return self._dropped_count

    def emit(
        self,
        event_type: EventType,
        *,
        node_id: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> ExecutionEvent:
        """Create, record (within bound), and optionally dispatch an ExecutionEvent."""
        with self._lock:
            self._sequence += 1
            event = ExecutionEvent(
                event_id=f"evt-{uuid.uuid4().hex}",
                run_id=self._run_id,
                node_id=node_id,
                event_type=event_type,
                sequence=self._sequence,
                timestamp_utc=datetime.now(UTC),
                payload=payload or {},
            )
            if len(self._events) < self._max_events:
                self._events.append(event)
            else:
                self._dropped_count += 1
            cb = self._callback
        if cb is not None:
            cb(event)
        return event

    def events(self) -> tuple[ExecutionEvent, ...]:
        """Return all retained events in sequence order."""
        with self._lock:
            return tuple(self._events)
