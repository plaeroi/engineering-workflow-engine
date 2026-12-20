"""Execution state machine definitions for workflows and nodes."""

from __future__ import annotations

from enum import StrEnum

from ewe.diagnostics.models import Diagnostic, ErrorCode
from ewe.exceptions import ExecutionError


class WorkflowState(StrEnum):
    """Lifecycle states of a workflow execution run."""

    CREATED = "CREATED"
    VALIDATING = "VALIDATING"
    READY = "READY"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class NodeState(StrEnum):
    """Lifecycle states of a node within a workflow run."""

    PENDING = "PENDING"
    READY = "READY"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"
    CANCELLED = "CANCELLED"


TERMINAL_WORKFLOW_STATES: frozenset[WorkflowState] = frozenset(
    {
        WorkflowState.SUCCEEDED,
        WorkflowState.FAILED,
        WorkflowState.CANCELLED,
    }
)

TERMINAL_NODE_STATES: frozenset[NodeState] = frozenset(
    {
        NodeState.SUCCEEDED,
        NodeState.FAILED,
        NodeState.SKIPPED,
        NodeState.CANCELLED,
    }
)

LEGAL_WORKFLOW_TRANSITIONS: dict[WorkflowState, frozenset[WorkflowState]] = {
    WorkflowState.CREATED: frozenset(
        {
            WorkflowState.VALIDATING,
            WorkflowState.READY,
            WorkflowState.FAILED,
            WorkflowState.CANCELLED,
        }
    ),
    WorkflowState.VALIDATING: frozenset(
        {WorkflowState.READY, WorkflowState.FAILED, WorkflowState.CANCELLED}
    ),
    WorkflowState.READY: frozenset(
        {WorkflowState.RUNNING, WorkflowState.FAILED, WorkflowState.CANCELLED}
    ),
    WorkflowState.RUNNING: frozenset(
        {WorkflowState.SUCCEEDED, WorkflowState.FAILED, WorkflowState.CANCELLED}
    ),
    WorkflowState.SUCCEEDED: frozenset(),
    WorkflowState.FAILED: frozenset(),
    WorkflowState.CANCELLED: frozenset(),
}

LEGAL_NODE_TRANSITIONS: dict[NodeState, frozenset[NodeState]] = {
    NodeState.PENDING: frozenset(
        {NodeState.READY, NodeState.SKIPPED, NodeState.CANCELLED, NodeState.FAILED}
    ),
    NodeState.READY: frozenset(
        {NodeState.RUNNING, NodeState.SKIPPED, NodeState.CANCELLED, NodeState.FAILED}
    ),
    NodeState.RUNNING: frozenset({NodeState.SUCCEEDED, NodeState.FAILED, NodeState.CANCELLED}),
    NodeState.SUCCEEDED: frozenset(),
    NodeState.FAILED: frozenset(),
    NodeState.SKIPPED: frozenset(),
    NodeState.CANCELLED: frozenset(),
}


def transition_workflow_state(
    current: WorkflowState,
    target: WorkflowState,
    *,
    workflow_id: str | None = None,
) -> WorkflowState:
    """Validate and perform a workflow state transition."""
    if target not in LEGAL_WORKFLOW_TRANSITIONS[current]:
        raise ExecutionError(
            f"Illegal workflow state transition: {current.value} -> {target.value}.",
            code=ErrorCode.INTERNAL_ERROR,
            diagnostic=Diagnostic(
                code=ErrorCode.INTERNAL_ERROR,
                message=f"Illegal workflow state transition: {current.value} -> {target.value}.",
                workflow_id=workflow_id,
            ),
        )
    return target


def transition_node_state(
    current: NodeState,
    target: NodeState,
    *,
    node_id: str | None = None,
) -> NodeState:
    """Validate and perform a node state transition."""
    if target not in LEGAL_NODE_TRANSITIONS[current]:
        raise ExecutionError(
            f"Illegal node state transition on '{node_id}': {current.value} -> {target.value}.",
            code=ErrorCode.INTERNAL_ERROR,
            diagnostic=Diagnostic(
                code=ErrorCode.INTERNAL_ERROR,
                message=(
                    f"Illegal node state transition on '{node_id}': "
                    f"{current.value} -> {target.value}."
                ),
                node_id=node_id,
            ),
        )
    return target
