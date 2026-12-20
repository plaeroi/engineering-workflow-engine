"""Deterministic execution plan compiler for EWE."""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from ewe.contracts.immutability import freeze_mapping, thaw_value
from ewe.contracts.limits import DEFAULT_RESOURCE_LIMITS, ResourceLimits
from ewe.diagnostics.models import Diagnostic
from ewe.models.workflow import (
    InputBinding,
    WorkflowDefinition,
    WorkflowEdge,
    WorkflowInputDecl,
    WorkflowOutputDecl,
)
from ewe.planning.canonical import compute_semantic_digest
from ewe.registry.contracts import RegisteredOperation
from ewe.registry.registry import OperationRegistry
from ewe.validation.validator import validate_workflow_or_raise


@dataclass(frozen=True, slots=True)
class PlannedNode:
    """Immutable compiled node bound to an exact RegisteredOperation snapshot."""

    node_id: str
    operation: RegisteredOperation
    validated_config: Mapping[str, Any]
    incoming_edges: tuple[WorkflowEdge, ...]
    input_bindings: Mapping[str, InputBinding]
    dependencies: tuple[str, ...]
    dependents: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ExecutionPlan:
    """Immutable compiled execution plan for a validated workflow."""

    plan_id: str
    workflow_id: str
    workflow_name: str
    workflow_revision: int
    schema_version: str
    semantic_digest: str
    execution_order: tuple[str, ...]
    execution_groups: tuple[tuple[str, ...], ...]
    nodes: Mapping[str, PlannedNode]
    workflow_inputs: tuple[WorkflowInputDecl, ...]
    workflow_outputs: tuple[WorkflowOutputDecl, ...]
    limits: ResourceLimits
    validation_diagnostics: tuple[Diagnostic, ...]


def compile_execution_plan(
    workflow: WorkflowDefinition,
    registry: OperationRegistry,
    *,
    limits: ResourceLimits = DEFAULT_RESOURCE_LIMITS,
) -> ExecutionPlan:
    """Validate a workflow and compile it into an immutable ExecutionPlan."""
    validation = validate_workflow_or_raise(workflow, registry, limits=limits)
    assert validation.graph is not None
    assert validation.resolved_operations is not None

    graph = validation.graph
    resolved_ops = validation.resolved_operations

    planned_nodes: dict[str, PlannedNode] = {}
    for node_id in validation.topological_order:
        wf_node = graph.get_node(node_id)
        reg_op = resolved_ops[node_id]
        validated_cfg = reg_op.validate_config(thaw_value(wf_node.config))
        planned_nodes[node_id] = PlannedNode(
            node_id=node_id,
            operation=reg_op,
            validated_config=freeze_mapping(validated_cfg),
            incoming_edges=graph.incoming_edges(node_id),
            input_bindings=MappingProxyType(dict(wf_node.input_bindings)),
            dependencies=graph.predecessors(node_id),
            dependents=graph.successors(node_id),
        )

    return ExecutionPlan(
        plan_id=f"plan-{uuid.uuid4().hex}",
        workflow_id=workflow.workflow_id,
        workflow_name=workflow.name,
        workflow_revision=workflow.revision,
        schema_version=workflow.schema_version,
        semantic_digest=compute_semantic_digest(workflow),
        execution_order=validation.topological_order,
        execution_groups=validation.execution_groups,
        nodes=MappingProxyType(planned_nodes),
        workflow_inputs=workflow.inputs,
        workflow_outputs=workflow.outputs,
        limits=limits,
        validation_diagnostics=validation.diagnostics,
    )
