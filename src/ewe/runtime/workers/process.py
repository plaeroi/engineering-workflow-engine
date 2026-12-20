"""Spawn-based process-isolated worker backend with real deadline termination."""

from __future__ import annotations

import multiprocessing
import os
import time
from multiprocessing.connection import Connection
from typing import Any

from ewe.diagnostics.models import ErrorCode
from ewe.exceptions import EweError
from ewe.registry.contracts import RegisteredOperation
from ewe.runtime.cancellation import CancellationToken
from ewe.runtime.workers.base import WorkerOutcome

_BUILTIN_REGISTRY_CACHE: Any = None


def _configure_native_threads(native_threads: int) -> None:
    """Configure BLAS/OpenMP thread environment variables before loading NumPy/SciPy."""
    val = str(max(1, native_threads))
    for var in (
        "OMP_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "NUMEXPR_NUM_THREADS",
        "VECLIB_MAXIMUM_THREADS",
    ):
        os.environ[var] = val


def _get_worker_registry() -> Any:
    global _BUILTIN_REGISTRY_CACHE
    if _BUILTIN_REGISTRY_CACHE is None:
        from ewe.operations.builtin import create_default_registry

        _BUILTIN_REGISTRY_CACHE = create_default_registry()
    return _BUILTIN_REGISTRY_CACHE


def _process_worker_entry(
    conn: Connection,
    operation_id: str,
    operation_version: str,
    inputs: dict[str, Any],
    config: dict[str, Any],
    native_threads: int,
) -> None:
    """Trusted entry point for spawned worker processes.

    Resolves operations exclusively from the trusted built-in OperationRegistry;
    never imports arbitrary module paths or deserializes workflow code.
    """
    _configure_native_threads(native_threads)
    t0 = time.monotonic()
    try:
        registry = _get_worker_registry()
        reg_op = registry.get(operation_id, operation_version)
        out = reg_op.handler(inputs, config)
        conn.send(("SUCCEEDED", out, None, None, max(0.0, time.monotonic() - t0)))
    except EweError as exc:
        conn.send(
            (
                "FAILED",
                None,
                exc.code.value,
                exc.diagnostics[0].message,
                max(0.0, time.monotonic() - t0),
            )
        )
    except Exception as exc:
        conn.send(
            (
                "FAILED",
                None,
                ErrorCode.OPERATION_FAILED.value,
                f"Operation '{operation_id}' raised {type(exc).__name__}.",
                max(0.0, time.monotonic() - t0),
            )
        )
    finally:
        conn.close()


class ProcessWorkerBackend:
    """Executes allowlisted built-in operations in spawned child processes.

    Supports Windows and Linux via `multiprocessing.get_context('spawn')`.
    Note: Process separation provides execution containment and real OS-level
    process termination on deadline, not an OS security sandbox against malicious
    same-user code. Multiprocessing pipes internally serialize trusted control
    messages between parent and owned child processes.
    """

    def __init__(self) -> None:
        self._ctx = multiprocessing.get_context("spawn")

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
                error_message="Cancelled before worker spawn.",
            )

        # Verify operation exists in trusted built-in registry before spawning
        builtin_reg = _get_worker_registry()
        if not builtin_reg.has_operation(operation.spec.operation_id, operation.spec.version):
            return WorkerOutcome(
                status="FAILED",
                error_code=ErrorCode.UNKNOWN_OPERATION,
                error_message=(
                    f"Operation '{operation.spec.operation_id}@{operation.spec.version}' "
                    "is not in the trusted built-in process-worker allowlist."
                ),
            )

        parent_conn, child_conn = self._ctx.Pipe(duplex=False)
        t_spawn = time.monotonic()
        proc = self._ctx.Process(
            target=_process_worker_entry,
            args=(
                child_conn,
                operation.spec.operation_id,
                operation.spec.version,
                inputs,
                config,
                native_threads,
            ),
            daemon=True,
        )
        proc.start()
        child_conn.close()
        startup_s = max(0.0, time.monotonic() - t_spawn)

        deadline = (time.monotonic() + timeout_seconds) if timeout_seconds is not None else None
        cancelled_mid = False
        timed_out = False

        try:
            while proc.is_alive():
                if cancellation_token is not None and cancellation_token.is_cancelled:
                    cancelled_mid = True
                    break
                if deadline is not None and time.monotonic() >= deadline:
                    timed_out = True
                    break
                if parent_conn.poll(timeout=0.02):
                    break

            if cancelled_mid or timed_out:
                proc.terminate()
                proc.join(timeout=grace_seconds)
                if proc.is_alive():
                    proc.kill()
                    proc.join(timeout=2.0)
                terminated = not proc.is_alive()
                if cancelled_mid:
                    return WorkerOutcome(
                        status="CANCELLED",
                        error_code=ErrorCode.EXECUTION_CANCELLED,
                        error_message="Worker process terminated due to cancellation.",
                        startup_seconds=startup_s,
                        terminated=terminated,
                        could_not_terminate=not terminated,
                    )
                return WorkerOutcome(
                    status="TIMED_OUT",
                    error_code=ErrorCode.OPERATION_FAILED,
                    error_message=f"Worker process exceeded deadline ({timeout_seconds}s) and was terminated.",
                    startup_seconds=startup_s,
                    terminated=terminated,
                    could_not_terminate=not terminated,
                )

            # Process finished or wrote to pipe
            if parent_conn.poll(timeout=0.5):
                status, out, err_code_str, err_msg, exec_s = parent_conn.recv()
                proc.join(timeout=2.0)
                if status == "SUCCEEDED":
                    return WorkerOutcome(
                        status="SUCCEEDED",
                        outputs=out,
                        startup_seconds=startup_s,
                        exec_seconds=float(exec_s),
                    )
                return WorkerOutcome(
                    status="FAILED",
                    error_code=ErrorCode(err_code_str)
                    if err_code_str
                    else ErrorCode.OPERATION_FAILED,
                    error_message=err_msg or "Worker operation failed.",
                    startup_seconds=startup_s,
                    exec_seconds=float(exec_s),
                )

            proc.join(timeout=2.0)
            return WorkerOutcome(
                status="FAILED",
                error_code=ErrorCode.OPERATION_FAILED,
                error_message=(
                    f"Worker process exited unexpectedly (exitcode={proc.exitcode}) "
                    "without returning a result."
                ),
                startup_seconds=startup_s,
            )
        finally:
            parent_conn.close()
            if proc.is_alive():
                proc.kill()
                proc.join(timeout=1.0)

    def shutdown(self) -> None:
        return None
