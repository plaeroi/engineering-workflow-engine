"""Cooperative cancellation token for EWE."""

from __future__ import annotations

import threading


class CancellationToken:
    """Thread-safe cooperative cancellation token.

    Checked between operation boundaries in sequential/threaded modes, and
    actively polled by process-worker coordinators to terminate owned child
    processes when configured.
    """

    def __init__(self) -> None:
        self._event = threading.Event()
        self._lock = threading.Lock()
        self._reason: str = "Cancellation requested."

    @property
    def is_cancelled(self) -> bool:
        return self._event.is_set()

    @property
    def reason(self) -> str:
        with self._lock:
            return self._reason

    def cancel(self, reason: str = "Cancellation requested.") -> None:
        with self._lock:
            self._reason = reason
            self._event.set()
