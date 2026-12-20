"""Base worker backend interfaces and outcome models."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, Protocol

from ewe.diagnostics.models import ErrorCode
from ewe.registry.contracts import RegisteredOperation
from ewe.runtime.cancellation import CancellationToken


@dataclass(frozen=True, slots=True)
class WorkerOutcome:
    """Result returned by a worker backend for a single node execution attempt."""

    status: Literal["SUCCEEDED", "FAILED", "TIMED_OUT", "CANCELLED"]
    outputs: dict[str, Any] | None = None
    error_code: ErrorCode | None = None
    error_message: str | None = None
    startup_seconds: float = 0.0
    exec_seconds: float = 0.0
    terminated: bool = False
    could_not_terminate: bool = False


class WorkerBackend(Protocol):
    """Protocol for sequential, threaded, and process-isolated execution backends."""

    def execute_node(
        self,
        operation: RegisteredOperation,
        inputs: dict[str, Any],
        config: dict[str, Any],
        *,
        timeout_seconds: float | None,
        grace_seconds: float,
        cancellation_token: CancellationToken | None,
        native_threads: int,
    ) -> WorkerOutcome: ...

    def shutdown(self) -> None: ...
