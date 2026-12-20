"""Comprehensive workflow validation for EWE Phase 1."""

from __future__ import annotations

import json
from dataclasses import dataclass

from ewe.contracts.immutability import thaw_value
from ewe.contracts.limits import DEFAULT_RESOURCE_LIMITS, ResourceLimits
from ewe.contracts.ports import PortSpec, are_ports_compatible, validate_port_value
from ewe.diagnostics.models import Diagnostic, DiagnosticSeverity, ErrorCode
from ewe.exceptions import (
    ContractError,
    GraphError,
    RegistryError,
    ResourceLimitError,
    WorkflowValidationError,
)
from ewe.graph.dag import WorkflowGraph
from ewe.models.workflow import (
    LiteralInputBinding,
    WorkflowDefinition,
    WorkflowInputBinding,
    WorkflowInputDecl,
)
from ewe.registry.contracts import RegisteredOperation, SideEffectClass
from ewe.registry.external import BoundExternalRegistry
from ewe.registry.registry import OperationRegistry
from ewe.version import WORKFLOW_SCHEMA_VERSION


@dataclass(frozen=True, slots=True)
class ValidationResult:
    """Structured result of workflow validation."""

    valid: bool
    diagnostics: tuple[Diagnostic, ...]
    graph: WorkflowGraph | None = None
    topological_order: tuple[str, ...] = ()
    execution_groups: tuple[tuple[str, ...], ...] = ()
    resolved_operations: dict[str, RegisteredOperation] | None = None

    @property
    def errors(self) -> tuple[Diagnostic, ...]:
        return tuple(d for d in self.diagnostics if d.severity == DiagnosticSeverity.ERROR)


def _input_decl_to_port_spec(decl: WorkflowInputDecl) -> PortSpec:
    return PortSpec(
        name=decl.name,
        port_type=decl.port_type,
        required=decl.required,
        allow_null=decl.allow_null,
        has_default=decl.has_default,
        default_value=decl.default_value,
        description=decl.description,
        unit_hint=decl.unit_hint,
        quantity_kind=decl.quantity_kind,
    )


def validate_workflow(
    workflow: WorkflowDefinition,
    registry: OperationRegistry,
    *,
    limits: ResourceLimits = DEFAULT_RESOURCE_LIMITS,
) -> ValidationResult:
    """Validate a WorkflowDefinition against structural, graph, policy, and port contracts."""
    diagnostics: list[Diagnostic] = []
    wf_id = workflow.workflow_id

    if workflow.schema_version != WORKFLOW_SCHEMA_VERSION:
        diagnostics.append(
            Diagnostic(
                code=ErrorCode.INVALID_WORKFLOW,
                message=(
                    f"Unsupported workflow schema_version '{workflow.schema_version}'. "
                    f"Expected '{WORKFLOW_SCHEMA_VERSION}'."
                ),
                workflow_id=wf_id,
                field="schema_version",
            )
        )

    if len(workflow.nodes) > limits.max_nodes:
        diagnostics.append(
            Diagnostic(
                code=ErrorCode.RESOURCE_LIMIT_EXCEEDED,
                message=f"Node count {len(workflow.nodes)} exceeds max_nodes={limits.max_nodes}.",
                workflow_id=wf_id,
                field="nodes",
            )
        )

    if len(workflow.edges) > limits.max_edges:
        diagnostics.append(
            Diagnostic(
                code=ErrorCode.RESOURCE_LIMIT_EXCEEDED,
                message=f"Edge count {len(workflow.edges)} exceeds max_edges={limits.max_edges}.",
                workflow_id=wf_id,
                field="edges",
            )
        )

    # Validate workflow input declarations
    wf_inputs: dict[str, WorkflowInputDecl] = {}
    for inp in workflow.inputs:
        if inp.name in wf_inputs:
            diagnostics.append(
                Diagnostic(
                    code=ErrorCode.INVALID_WORKFLOW,
                    message=f"Duplicate workflow input declaration '{inp.name}'.",
                    workflow_id=wf_id,
                    field="inputs",
                )
            )
        else:
            wf_inputs[inp.name] = inp
            try:
                _input_decl_to_port_spec(inp).validate_default_contract(limits=limits)
            except (ContractError, ResourceLimitError) as exc:
                diagnostics.append(
                    Diagnostic(
                        code=exc.code,
                        message=str(exc),
                        workflow_id=wf_id,
                        field=f"inputs.{inp.name}",
                    )
                )

    # Validate workflow output declaration uniqueness
    seen_outputs: set[str] = set()
    for out in workflow.outputs:
        if out.name in seen_outputs:
            diagnostics.append(
                Diagnostic(
                    code=ErrorCode.INVALID_WORKFLOW,
                    message=f"Duplicate workflow output declaration '{out.name}'.",
                    workflow_id=wf_id,
                    field="outputs",
                )
            )
        seen_outputs.add(out.name)

    # Build DAG & check topological order
    graph: WorkflowGraph | None = None
    topo_order: tuple[str, ...] = ()
    exec_groups: tuple[tuple[str, ...], ...] = ()
    try:
        graph = WorkflowGraph(workflow)
        topo_order = graph.topological_order()
        exec_groups = graph.execution_groups()
        if len(exec_groups) > limits.max_graph_depth:
            diagnostics.append(
                Diagnostic(
                    code=ErrorCode.RESOURCE_LIMIT_EXCEEDED,
                    message=(
                        f"Graph depth {len(exec_groups)} exceeds "
                        f"max_graph_depth={limits.max_graph_depth}."
                    ),
                    workflow_id=wf_id,
                )
            )
    except GraphError as exc:
        diagnostics.extend(exc.diagnostics)
        return ValidationResult(valid=False, diagnostics=tuple(diagnostics))

    # Resolve operations and validate node configs
    resolved_ops: dict[str, RegisteredOperation] = {}
    for node in workflow.nodes:
        config_bytes = len(
            json.dumps(thaw_value(node.config), allow_nan=False, separators=(",", ":")).encode(
                "utf-8"
            )
        )
        if config_bytes > limits.max_config_bytes:
            diagnostics.append(
                Diagnostic(
                    code=ErrorCode.RESOURCE_LIMIT_EXCEEDED,
                    message=(
                        f"Node '{node.node_id}' config size ({config_bytes} bytes) exceeds "
                        f"max_config_bytes={limits.max_config_bytes}."
                    ),
                    workflow_id=wf_id,
                    node_id=node.node_id,
                    field="config",
                )
            )

        try:
            reg_op = registry.get(node.operation_id, node.operation_version)
        except RegistryError as exc:
            for d in exc.diagnostics:
                diagnostics.append(
                    d.model_copy(update={"workflow_id": wf_id, "node_id": node.node_id})
                )
            continue

        if reg_op.spec.side_effect != SideEffectClass.PURE_COMPUTATION and not (
            isinstance(registry, BoundExternalRegistry) and registry.permits(workflow, reg_op)
        ):
            diagnostics.append(
                Diagnostic(
                    code=ErrorCode.INVALID_WORKFLOW,
                    message=(
                        f"Operation '{node.operation_id}@{node.operation_version}' has "
                        f"side_effect='{reg_op.spec.side_effect.value}', which is rejected by "
                        "Phase 1 pure-computation policy."
                    ),
                    workflow_id=wf_id,
                    node_id=node.node_id,
                )
            )
            continue

        resolved_ops[node.node_id] = reg_op
        try:
            reg_op.validate_config(thaw_value(node.config))
        except ContractError as exc:
            for d in exc.diagnostics:
                diagnostics.append(
                    d.model_copy(update={"workflow_id": wf_id, "node_id": node.node_id})
                )

    # Validate edges against port contracts and detect multiple connections to one input port
    incoming_by_port: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for edge in workflow.edges:
        src_op = resolved_ops.get(edge.source_node)
        dst_op = resolved_ops.get(edge.target_node)
        if src_op is None or dst_op is None:
            continue

        src_port = src_op.spec.get_output_port(edge.source_port)
        if src_port is None:
            diagnostics.append(
                Diagnostic(
                    code=ErrorCode.INCOMPATIBLE_PORT,
                    message=(
                        f"Unknown output port '{edge.source_port}' on node '{edge.source_node}' "
                        f"(operation '{src_op.spec.operation_id}')."
                    ),
                    workflow_id=wf_id,
                    node_id=edge.source_node,
                    port=edge.source_port,
                )
            )
            continue

        dst_port = dst_op.spec.get_input_port(edge.target_port)
        if dst_port is None:
            diagnostics.append(
                Diagnostic(
                    code=ErrorCode.INCOMPATIBLE_PORT,
                    message=(
                        f"Unknown input port '{edge.target_port}' on node '{edge.target_node}' "
                        f"(operation '{dst_op.spec.operation_id}')."
                    ),
                    workflow_id=wf_id,
                    node_id=edge.target_node,
                    port=edge.target_port,
                )
            )
            continue

        key = (edge.target_node, edge.target_port)
        incoming_by_port.setdefault(key, []).append((edge.source_node, edge.source_port))
        if len(incoming_by_port[key]) > 1:
            diagnostics.append(
                Diagnostic(
                    code=ErrorCode.INCOMPATIBLE_PORT,
                    message=(
                        f"Multiple connections target single-value input port "
                        f"'{edge.target_node}.{edge.target_port}'."
                    ),
                    workflow_id=wf_id,
                    node_id=edge.target_node,
                    port=edge.target_port,
                )
            )

        compatible, reason = are_ports_compatible(src_port, dst_port)
        if not compatible:
            diagnostics.append(
                Diagnostic(
                    code=ErrorCode.INCOMPATIBLE_PORT,
                    message=reason or "Incompatible port contracts.",
                    workflow_id=wf_id,
                    node_id=edge.target_node,
                    port=edge.target_port,
                )
            )

    # Validate node input_bindings and required inputs
    for node in workflow.nodes:
        bound_op = resolved_ops.get(node.node_id)
        if bound_op is None:
            continue

        for port_name, binding in node.input_bindings.items():
            dst_port = bound_op.spec.get_input_port(port_name)
            if dst_port is None:
                diagnostics.append(
                    Diagnostic(
                        code=ErrorCode.INCOMPATIBLE_PORT,
                        message=(
                            f"Input binding references unknown input port '{port_name}' "
                            f"on node '{node.node_id}'."
                        ),
                        workflow_id=wf_id,
                        node_id=node.node_id,
                        port=port_name,
                    )
                )
                continue

            if (node.node_id, port_name) in incoming_by_port:
                diagnostics.append(
                    Diagnostic(
                        code=ErrorCode.INCOMPATIBLE_PORT,
                        message=(
                            f"Conflicting input bindings on '{node.node_id}.{port_name}': "
                            "port has both an incoming edge and a static input_binding."
                        ),
                        workflow_id=wf_id,
                        node_id=node.node_id,
                        port=port_name,
                    )
                )
                continue

            if isinstance(binding, WorkflowInputBinding):
                wf_in = wf_inputs.get(binding.input_name)
                if wf_in is None:
                    diagnostics.append(
                        Diagnostic(
                            code=ErrorCode.MISSING_INPUT,
                            message=(
                                f"Node '{node.node_id}.{port_name}' binds to undeclared "
                                f"workflow input '{binding.input_name}'."
                            ),
                            workflow_id=wf_id,
                            node_id=node.node_id,
                            port=port_name,
                        )
                    )
                else:
                    src_spec = _input_decl_to_port_spec(wf_in)
                    compatible, reason = are_ports_compatible(src_spec, dst_port)
                    if not compatible:
                        diagnostics.append(
                            Diagnostic(
                                code=ErrorCode.INCOMPATIBLE_PORT,
                                message=reason or "Incompatible workflow input binding.",
                                workflow_id=wf_id,
                                node_id=node.node_id,
                                port=port_name,
                            )
                        )
            elif isinstance(binding, LiteralInputBinding):
                try:
                    validate_port_value(
                        dst_port,
                        thaw_value(binding.value),
                        limits=limits,
                        node_id=node.node_id,
                    )
                except (ContractError, ResourceLimitError) as exc:
                    for d in exc.diagnostics:
                        diagnostics.append(d.model_copy(update={"workflow_id": wf_id}))

        # Check all required inputs have a source (edge, binding, or default)
        for port in bound_op.spec.inputs:
            has_edge = (node.node_id, port.name) in incoming_by_port
            has_binding = port.name in node.input_bindings
            if port.required and not has_edge and not has_binding and not port.has_default:
                diagnostics.append(
                    Diagnostic(
                        code=ErrorCode.MISSING_INPUT,
                        message=(f"Missing required input '{port.name}' on node '{node.node_id}'."),
                        workflow_id=wf_id,
                        node_id=node.node_id,
                        port=port.name,
                    )
                )

    # Validate workflow output mappings
    for out_decl in workflow.outputs:
        out_src_op = resolved_ops.get(out_decl.source_node)
        if out_src_op is None:
            if out_decl.source_node not in {n.node_id for n in workflow.nodes}:
                diagnostics.append(
                    Diagnostic(
                        code=ErrorCode.INVALID_WORKFLOW,
                        message=(
                            f"Workflow output '{out_decl.name}' references unknown node "
                            f"'{out_decl.source_node}'."
                        ),
                        workflow_id=wf_id,
                        node_id=out_decl.source_node,
                        port=out_decl.source_port,
                    )
                )
            continue
        if out_src_op.spec.get_output_port(out_decl.source_port) is None:
            diagnostics.append(
                Diagnostic(
                    code=ErrorCode.INCOMPATIBLE_PORT,
                    message=(
                        f"Workflow output '{out_decl.name}' references unknown output port "
                        f"'{out_decl.source_port}' on node '{out_decl.source_node}'."
                    ),
                    workflow_id=wf_id,
                    node_id=out_decl.source_node,
                    port=out_decl.source_port,
                )
            )

    is_valid = not any(d.severity == DiagnosticSeverity.ERROR for d in diagnostics)
    return ValidationResult(
        valid=is_valid,
        diagnostics=tuple(diagnostics),
        graph=graph if is_valid else None,
        topological_order=topo_order if is_valid else (),
        execution_groups=exec_groups if is_valid else (),
        resolved_operations=resolved_ops if is_valid else None,
    )


def validate_workflow_or_raise(
    workflow: WorkflowDefinition,
    registry: OperationRegistry,
    *,
    limits: ResourceLimits = DEFAULT_RESOURCE_LIMITS,
) -> ValidationResult:
    """Validate a workflow and raise WorkflowValidationError on any error."""
    result = validate_workflow(workflow, registry, limits=limits)
    if not result.valid:
        summary = "; ".join(d.format_compact() for d in result.errors[:3])
        raise WorkflowValidationError(
            f"Workflow '{workflow.workflow_id}' failed validation: {summary}",
            diagnostics=result.errors,
        )
    return result
