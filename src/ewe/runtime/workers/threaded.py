"""Bounded thread-pool worker backend.

Note: Python threads cannot safely be forcibly terminated. If a thread operation
exceeds timeout_seconds, the caller records a timeout while the underlying thread
continues until completion; capacity is not released until the thread finishes.
"""

from __future__ import annotations

import concurrent.futures
import time
from typing import Any

from ewe.diagnostics.models import ErrorCode
from ewe.exceptions import EweError
from ewe.registry.contracts import RegisteredOperation
from ewe.runtime.cancellation import CancellationToken
from ewe.runtime.workers.base import WorkerOutcome


def _run_in_thread(
    operation: RegisteredOperation,
    inputs: dict[str, Any],
    config: dict[str, Any],
) -> WorkerOutcome:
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
            error_message=f"Operation '{operation.spec.operation_id}' raised {type(exc).__name__}.",
            exec_seconds=max(0.0, time.monotonic() - t0),
        )
    return WorkerOutcome(
        status="SUCCEEDED",
        outputs=out,
        exec_seconds=max(0.0, time.monotonic() - t0),
    )


class ThreadedWorkerBackend:
    """Executes thread-safe operations on a bounded ThreadPoolExecutor."""

    def __init__(self, *, max_workers: int = 4) -> None:
        self._executor = concurrent.futures.ThreadPoolExecutor(
            max_workers=max_workers,
            thread_name_prefix="ewe-worker",
        )

    def submit_async(
        self,
        operation: RegisteredOperation,
        inputs: dict[str, Any],
        config: dict[str, Any],
    ) -> concurrent.futures.Future[WorkerOutcome]:
        """Submit an operation to the bounded thread pool."""
        return self._executor.submit(_run_in_thread, operation, inputs, config)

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
        fut = self.submit_async(operation, inputs, config)
        try:
            return fut.result(timeout=timeout_seconds)
        except concurrent.futures.TimeoutError:
            return WorkerOutcome(
                status="TIMED_OUT",
                error_code=ErrorCode.OPERATION_FAILED,
                error_message=(
                    f"Thread execution exceeded timeout ({timeout_seconds}s); "
                    "Python threads cannot be forcibly terminated."
                ),
                terminated=False,
                could_not_terminate=True,
            )

    def shutdown(self) -> None:
        self._executor.shutdown(wait=True)
