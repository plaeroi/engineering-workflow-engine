"""Structured diagnostics and error taxonomy for EWE."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ErrorCode(StrEnum):
    """Stable error codes across validation, planning, serialization, and execution."""

    INVALID_WORKFLOW = "INVALID_WORKFLOW"
    DUPLICATE_NODE = "DUPLICATE_NODE"
    GRAPH_CYCLE = "GRAPH_CYCLE"
    UNKNOWN_OPERATION = "UNKNOWN_OPERATION"
    UNSUPPORTED_OPERATION_VERSION = "UNSUPPORTED_OPERATION_VERSION"
    INVALID_CONFIGURATION = "INVALID_CONFIGURATION"
    INVALID_INPUT = "INVALID_INPUT"
    INCOMPATIBLE_PORT = "INCOMPATIBLE_PORT"
    MISSING_INPUT = "MISSING_INPUT"
    INVALID_OUTPUT = "INVALID_OUTPUT"
    OPERATION_FAILED = "OPERATION_FAILED"
    DEPENDENCY_FAILED = "DEPENDENCY_FAILED"
    RESOURCE_LIMIT_EXCEEDED = "RESOURCE_LIMIT_EXCEEDED"
    EXECUTION_CANCELLED = "EXECUTION_CANCELLED"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class DiagnosticSeverity(StrEnum):
    """Severity level for a diagnostic entry."""

    ERROR = "ERROR"
    WARNING = "WARNING"
    INFO = "INFO"


class Diagnostic(BaseModel):
    """Structured diagnostic message without raw tracebacks."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    code: ErrorCode
    message: str = Field(min_length=1)
    severity: DiagnosticSeverity = DiagnosticSeverity.ERROR
    workflow_id: str | None = None
    node_id: str | None = None
    field: str | None = None
    port: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)

    def format_compact(self) -> str:
        """Render a concise single-line human-readable diagnostic."""
        location_parts: list[str] = []
        if self.workflow_id is not None:
            location_parts.append(f"workflow={self.workflow_id}")
        if self.node_id is not None:
            location_parts.append(f"node={self.node_id}")
        if self.port is not None:
            location_parts.append(f"port={self.port}")
        if self.field is not None:
            location_parts.append(f"field={self.field}")
        location = f" [{', '.join(location_parts)}]" if location_parts else ""
        return f"{self.severity.value} {self.code.value}{location}: {self.message}"
