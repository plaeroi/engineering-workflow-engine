"""Sequential in-process worker backend."""

from __future__ import annotations

import time
from typing import Any

from ewe.diagnostics.models import ErrorCode
from ewe.exceptions import EweError
from ewe.registry.contracts import RegisteredOperation
from ewe.runtime.cancellation import CancellationToken
from ewe.runtime.workers.base import WorkerOutcome


class SequentialWorkerBackend:
    """Executes pure operations synchronously in the calling thread."""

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
    ) -> WorkerOutcome:
        if cancellation_token is not None and cancellation_token.is_cancelled:
            return WorkerOutcome(
                status="CANCELLED",
                error_code=ErrorCode.EXECUTION_CANCELLED,
                error_message="Cancelled before execution.",
            )
        t0 = time.monotonic()
        try:
            out = operation.handler(inputs, config)
        except EweError as exc:
            return WorkerOutcome(
                status="FAILED",
                error_code=exc.code,
                error_message=exc.diagnostics[0].message,
                exec_seconds=max(0.0, time.monotonic() - t0),
            )
        except Exception as exc:
            return WorkerOutcome(
                status="FAILED",
                error_code=ErrorCode.OPERATION_FAILED,
                error_message=(
                    f"Operation '{operation.spec.operation_id}' raised {type(exc).__name__}."
                ),
                exec_seconds=max(0.0, time.monotonic() - t0),
            )
        return WorkerOutcome(
            status="SUCCEEDED",
            outputs=out,
            exec_seconds=max(0.0, time.monotonic() - t0),
        )

    def shutdown(self) -> None:
        return None
