"""Structured exception hierarchy for EWE."""

from __future__ import annotations

from ewe.diagnostics.models import Diagnostic, ErrorCode


class EweError(Exception):
    """Base exception for all EWE domain errors."""

    def __init__(
        self,
        message: str,
        *,
        code: ErrorCode = ErrorCode.INTERNAL_ERROR,
        diagnostic: Diagnostic | None = None,
        diagnostics: tuple[Diagnostic, ...] | list[Diagnostic] = (),
    ) -> None:
        super().__init__(message)
        if diagnostic is not None:
            self.diagnostics: tuple[Diagnostic, ...] = (diagnostic, *diagnostics)
        elif diagnostics:
            self.diagnostics = tuple(diagnostics)
        else:
            self.diagnostics = (Diagnostic(code=code, message=message),)
        self.code = self.diagnostics[0].code


class WorkflowValidationError(EweError):
    """Raised when a workflow fails structural, graph, or contract validation."""

    def __init__(
        self,
        message: str,
        *,
        diagnostics: tuple[Diagnostic, ...] | list[Diagnostic] = (),
        code: ErrorCode = ErrorCode.INVALID_WORKFLOW,
    ) -> None:
        super().__init__(message, code=code, diagnostics=diagnostics)


class GraphError(EweError):
    """Raised when DAG construction or traversal encounters a structural error."""

    def __init__(
        self,
        message: str,
        *,
        code: ErrorCode = ErrorCode.GRAPH_CYCLE,
        diagnostic: Diagnostic | None = None,
    ) -> None:
        super().__init__(message, code=code, diagnostic=diagnostic)


class ContractError(EweError):
    """Raised when port or operation contracts are violated."""

    def __init__(
        self,
        message: str,
        *,
        code: ErrorCode = ErrorCode.INCOMPATIBLE_PORT,
        diagnostic: Diagnostic | None = None,
    ) -> None:
        super().__init__(message, code=code, diagnostic=diagnostic)


class RegistryError(EweError):
    """Raised when operation registration or lookup fails."""

    def __init__(
        self,
        message: str,
        *,
        code: ErrorCode = ErrorCode.UNKNOWN_OPERATION,
        diagnostic: Diagnostic | None = None,
    ) -> None:
        super().__init__(message, code=code, diagnostic=diagnostic)


class PlanningError(EweError):
    """Raised when execution plan compilation fails."""

    def __init__(
        self,
        message: str,
        *,
        code: ErrorCode = ErrorCode.INVALID_WORKFLOW,
        diagnostics: tuple[Diagnostic, ...] | list[Diagnostic] = (),
    ) -> None:
        super().__init__(message, code=code, diagnostics=diagnostics)


class ExecutionError(EweError):
    """Raised when workflow execution fails at runtime."""

    def __init__(
        self,
        message: str,
        *,
        code: ErrorCode = ErrorCode.OPERATION_FAILED,
        diagnostic: Diagnostic | None = None,
    ) -> None:
        super().__init__(message, code=code, diagnostic=diagnostic)


class SerializationError(EweError):
    """Raised when workflow JSON parsing or serialization fails."""

    def __init__(
        self,
        message: str,
        *,
        code: ErrorCode = ErrorCode.INVALID_WORKFLOW,
        diagnostic: Diagnostic | None = None,
    ) -> None:
        super().__init__(message, code=code, diagnostic=diagnostic)


class ResourceLimitError(EweError):
    """Raised when a workflow or payload exceeds configured resource bounds."""

    def __init__(
        self,
        message: str,
        *,
        diagnostic: Diagnostic | None = None,
    ) -> None:
        super().__init__(
            message,
            code=ErrorCode.RESOURCE_LIMIT_EXCEEDED,
            diagnostic=diagnostic,
        )


class CancellationError(EweError):
    """Raised when execution is cooperatively cancelled."""

    def __init__(
        self,
        message: str = "Workflow execution was cancelled.",
        *,
        diagnostic: Diagnostic | None = None,
    ) -> None:
        super().__init__(
            message,
            code=ErrorCode.EXECUTION_CANCELLED,
            diagnostic=diagnostic,
        )
