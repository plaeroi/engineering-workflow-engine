"""Public Python SDK for Engineering Workflow Engine (EWE)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import BaseModel

from ewe.contracts.limits import DEFAULT_RESOURCE_LIMITS, ResourceLimits
from ewe.contracts.ports import PortType
from ewe.exceptions import EweError, WorkflowValidationError
from ewe.experiments.persistence import resume_persisted_experiment, run_persisted_experiment
from ewe.interchange.bundles import export_run_bundle, import_bundle, inspect_bundle
from ewe.models.revisions import compare_results, diff_workflows
from ewe.models.workflow import (
    InputBinding,
    LiteralInputBinding,
    NodePosition,
    WorkflowDefinition,
    WorkflowEdge,
    WorkflowInputBinding,
    WorkflowInputDecl,
    WorkflowNode,
    WorkflowOutputDecl,
    WorkflowVisualMetadata,
)
from ewe.operations.builtin import create_default_registry
from ewe.planning.planner import ExecutionPlan, compile_execution_plan
from ewe.provenance.queries import ProvenanceGraphQuery
from ewe.registry.contracts import OperationHandler, OperationSpec
from ewe.registry.registry import OperationRegistry
from ewe.runtime.cache.persistent import PersistentComputationCache
from ewe.runtime.cache.store import CacheStats, ComputationCache
from ewe.runtime.cancellation import CancellationToken
from ewe.runtime.checkpoints.models import CheckpointPolicy
from ewe.runtime.engine import ExecutionResult, execute_plan
from ewe.runtime.events import EventCallback
from ewe.runtime.experiments import (
    ExperimentDefinition,
    ExperimentResult,
    SensitivityStudySpec,
    count_experiment_cases,
    run_experiment,
    run_local_sensitivity,
)
from ewe.runtime.policies import ExecutionPolicy, FailurePolicy
from ewe.runtime.recovery import inspect_interrupted_runs, recover_run
from ewe.serialization.json_io import (
    dump_workflow_json,
    load_workflow_file,
    load_workflow_json,
)
from ewe.storage.retention import garbage_collect, storage_summary
from ewe.storage.run_persistence import RunPersistenceCoordinator
from ewe.storage.workspace import Workspace
from ewe.validation.validator import ValidationResult, validate_workflow


class WorkflowBuilder:
    """Ergonomic builder for constructing immutable WorkflowDefinition objects."""

    def __init__(
        self,
        workflow_id: str,
        name: str,
        *,
        description: str = "",
        revision: int = 1,
        tags: tuple[str, ...] | list[str] = (),
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self._workflow_id = workflow_id
        self._name = name
        self._description = description
        self._revision = revision
        self._tags = tuple(tags)
        self._metadata = dict(metadata or {})
        self._nodes: list[WorkflowNode] = []
        self._node_bindings: dict[str, dict[str, InputBinding]] = {}
        self._edges: list[WorkflowEdge] = []
        self._inputs: list[WorkflowInputDecl] = []
        self._outputs: list[WorkflowOutputDecl] = []
        self._positions: dict[str, NodePosition] = {}

    def add_node(
        self,
        node_id: str,
        operation_id: str,
        *,
        version: str = "1.0.0",
        display_name: str | None = None,
        config: dict[str, Any] | None = None,
        input_bindings: dict[str, InputBinding] | None = None,
        metadata: dict[str, Any] | None = None,
        position: tuple[float, float] | None = None,
    ) -> WorkflowBuilder:
        """Add an operation node to the workflow."""
        self._nodes.append(
            WorkflowNode(
                node_id=node_id,
                operation_id=operation_id,
                operation_version=version,
                display_name=display_name or node_id,
                config=dict(config or {}),
                input_bindings=dict(input_bindings or {}),
                metadata=dict(metadata or {}),
            )
        )
        self._node_bindings.setdefault(node_id, {}).update(input_bindings or {})
        if position is not None:
            self._positions[node_id] = NodePosition(x=position[0], y=position[1])
        return self

    def connect(
        self,
        source_node: str,
        source_port: str,
        target_node: str,
        target_port: str,
    ) -> WorkflowBuilder:
        """Connect a source node output port to a target node input port."""
        self._edges.append(
            WorkflowEdge(
                source_node=source_node,
                source_port=source_port,
                target_node=target_node,
                target_port=target_port,
            )
        )
        return self

    def bind_literal(self, node_id: str, port_name: str, value: Any) -> WorkflowBuilder:
        """Bind a literal constant value to a node input port."""
        self._node_bindings.setdefault(node_id, {})[port_name] = LiteralInputBinding(value=value)
        return self

    def bind_workflow_input(self, node_id: str, port_name: str, input_name: str) -> WorkflowBuilder:
        """Bind a declared workflow input to a node input port."""
        self._node_bindings.setdefault(node_id, {})[port_name] = WorkflowInputBinding(
            input_name=input_name
        )
        return self

    def declare_input(
        self,
        name: str,
        port_type: PortType,
        *,
        required: bool = True,
        allow_null: bool = False,
        has_default: bool = False,
        default_value: Any = None,
        description: str = "",
        unit_hint: str | None = None,
        quantity_kind: str | None = None,
    ) -> WorkflowBuilder:
        """Declare a workflow-level input parameter."""
        self._inputs.append(
            WorkflowInputDecl(
                name=name,
                port_type=port_type,
                required=required,
                allow_null=allow_null,
                has_default=has_default,
                default_value=default_value,
                description=description,
                unit_hint=unit_hint,
                quantity_kind=quantity_kind,
            )
        )
        return self

    def declare_output(
        self,
        name: str,
        source_node: str,
        source_port: str,
        *,
        description: str = "",
    ) -> WorkflowBuilder:
        """Declare a workflow-level output mapped from a node output port."""
        self._outputs.append(
            WorkflowOutputDecl(
                name=name,
                source_node=source_node,
                source_port=source_port,
                description=description,
            )
        )
        return self

    def build(self) -> WorkflowDefinition:
        """Produce an immutable, schema-validated WorkflowDefinition."""
        final_nodes: list[WorkflowNode] = []
        known_node_ids = {n.node_id for n in self._nodes}
        for bound_nid in self._node_bindings:
            if bound_nid not in known_node_ids:
                raise WorkflowValidationError(f"Input binding targets unknown node '{bound_nid}'.")

        for node in self._nodes:
            merged_bindings = dict(node.input_bindings)
            merged_bindings.update(self._node_bindings.get(node.node_id, {}))
            if merged_bindings != node.input_bindings:
                final_nodes.append(node.model_copy(update={"input_bindings": merged_bindings}))
            else:
                final_nodes.append(node)

        visual = WorkflowVisualMetadata(node_positions=self._positions) if self._positions else None
        return WorkflowDefinition(
            workflow_id=self._workflow_id,
            name=self._name,
            description=self._description,
            revision=self._revision,
            nodes=tuple(final_nodes),
            edges=tuple(self._edges),
            inputs=tuple(self._inputs),
            outputs=tuple(self._outputs),
            metadata=self._metadata,
            tags=self._tags,
            visual=visual,
        )


class WorkflowEngine:
    """High-level facade coordinating validation, planning, execution, and serialization."""

    def __init__(
        self,
        registry: OperationRegistry | None = None,
        *,
        limits: ResourceLimits = DEFAULT_RESOURCE_LIMITS,
        cache: ComputationCache | None = None,
        workspace: Workspace | None = None,
    ) -> None:
        self._limits = limits
        self._registry = registry or create_default_registry(limits=limits)
        self._workspace = workspace
        if cache is not None:
            self._cache: ComputationCache = cache
        elif workspace is not None:
            self._cache = PersistentComputationCache(workspace)
        else:
            self._cache = ComputationCache()

    @property
    def workspace(self) -> Workspace | None:
        return self._workspace

    @property
    def registry(self) -> OperationRegistry:
        return self._registry

    @property
    def limits(self) -> ResourceLimits:
        return self._limits

    def cache_stats(self) -> CacheStats:
        """Return current deterministic cache statistics."""
        return self._cache.stats()

    def clear_cache(self) -> int:
        """Clear all entries in this engine's deterministic cache."""
        return self._cache.clear()

    def register_operation(
        self,
        spec: OperationSpec,
        handler: OperationHandler,
        *,
        config_model: type[BaseModel] | None = None,
    ) -> None:
        """Register a trusted operation handler."""
        self._registry.register(spec, handler, config_model=config_model)

    def validate(self, workflow: WorkflowDefinition) -> ValidationResult:
        """Validate a workflow definition without executing it."""
        return validate_workflow(workflow, self._registry, limits=self._limits)

    def plan(self, workflow: WorkflowDefinition) -> ExecutionPlan:
        """Validate and compile a workflow into an immutable ExecutionPlan."""
        return compile_execution_plan(workflow, self._registry, limits=self._limits)

    def execute_plan(
        self,
        plan: ExecutionPlan,
        *,
        inputs: dict[str, Any] | None = None,
        cancellation_token: CancellationToken | None = None,
        failure_policy: FailurePolicy | None = None,
        on_event: EventCallback | None = None,
        policy: ExecutionPolicy | None = None,
        checkpoint_policy: CheckpointPolicy = CheckpointPolicy.EVERY_NODE,
    ) -> ExecutionResult:
        """Execute a previously compiled ExecutionPlan."""
        return execute_plan(
            plan,
            inputs=inputs,
            cancellation_token=cancellation_token,
            failure_policy=failure_policy,
            on_event=on_event,
            policy=policy,
            cache=self._cache,
            workspace=self._workspace,
            checkpoint_policy=checkpoint_policy,
        )

    def run(
        self,
        workflow: WorkflowDefinition,
        *,
        inputs: dict[str, Any] | None = None,
        cancellation_token: CancellationToken | None = None,
        failure_policy: FailurePolicy | None = None,
        on_event: EventCallback | None = None,
        policy: ExecutionPolicy | None = None,
        checkpoint_policy: CheckpointPolicy = CheckpointPolicy.EVERY_NODE,
    ) -> ExecutionResult:
        """Validate, plan, and execute a WorkflowDefinition in one call."""
        plan = self.plan(workflow)
        if self._workspace is not None:
            RunPersistenceCoordinator(self._workspace).register_workflow_revision(
                workflow, plan.semantic_digest
            )
        return self.execute_plan(
            plan,
            inputs=inputs,
            cancellation_token=cancellation_token,
            failure_policy=failure_policy,
            on_event=on_event,
            policy=policy,
            checkpoint_policy=checkpoint_policy,
        )

    def _require_workspace(self) -> Workspace:
        if self._workspace is None:
            raise EweError("This operation requires an active Workspace.")
        return self._workspace

    def list_runs(
        self, *, limit: int = 50, workflow_id: str | None = None, state: str | None = None
    ) -> list[dict[str, Any]]:
        """List persisted runs in the active workspace."""
        return RunPersistenceCoordinator(self._require_workspace()).list_runs(
            limit=limit, workflow_id=workflow_id, state=state
        )

    def inspect_interrupted_runs(self) -> list[dict[str, Any]]:
        """Inspect interrupted RUNNING runs in the active workspace."""
        return inspect_interrupted_runs(self._require_workspace())

    def recover_run(self, run_id: str, *, policy: ExecutionPolicy | None = None) -> ExecutionResult:
        """Recover an interrupted run into a new linked run."""
        return recover_run(self._require_workspace(), run_id, self._registry, policy=policy)

    def run_persisted_experiment(
        self,
        experiment: ExperimentDefinition,
        *,
        policy: ExecutionPolicy | None = None,
    ) -> ExperimentResult:
        """Execute and persist an experiment in the active workspace."""
        return run_persisted_experiment(
            self._require_workspace(), experiment, self._registry, policy=policy
        )

    def resume_experiment(
        self, experiment_id: str, *, policy: ExecutionPolicy | None = None
    ) -> ExperimentResult:
        """Resume an interrupted persisted experiment in the active workspace."""
        return resume_persisted_experiment(
            self._require_workspace(), experiment_id, self._registry, policy=policy
        )

    def provenance_lineage(self, run_id: str) -> dict[str, Any]:
        """Query provenance lineage and reproducibility fingerprints for a run."""
        return ProvenanceGraphQuery(self._require_workspace()).run_lineage(run_id)

    def diff_workflows(
        self, baseline: WorkflowDefinition, modified: WorkflowDefinition
    ) -> dict[str, Any]:
        """Compute structural diff between two workflow definitions/revisions."""
        return diff_workflows(baseline, modified)

    def compare_results(
        self,
        baseline_outputs: dict[str, Any],
        modified_outputs: dict[str, Any],
        *,
        baseline_units: dict[str, str] | None = None,
        modified_units: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Compare compatible scientific outputs."""
        return compare_results(
            baseline_outputs,
            modified_outputs,
            baseline_units=baseline_units,
            modified_units=modified_units,
        )

    def export_bundle(self, run_id: str, target_zip: str | Path) -> Path:
        """Export a persisted run and its artifacts to a portable ZIP bundle."""
        return export_run_bundle(self._require_workspace(), run_id, target_zip)

    def inspect_bundle(self, bundle_path: str | Path) -> dict[str, Any]:
        """Validate a portable ZIP bundle without importing or executing."""
        return inspect_bundle(bundle_path)

    def import_bundle(self, bundle_path: str | Path) -> dict[str, Any]:
        """Verify and import a portable ZIP bundle into the active workspace."""
        return import_bundle(self._require_workspace(), bundle_path)

    def storage_summary(self) -> dict[str, Any]:
        """Summarize workspace storage usage and artifact counts."""
        return storage_summary(self._require_workspace())

    def garbage_collect(self, *, dry_run: bool = True, confirm: bool = False) -> dict[str, Any]:
        """Run conservative garbage collection on unreferenced CAS artifacts."""
        return garbage_collect(self._require_workspace(), dry_run=dry_run, confirm=confirm)

    def validate_experiment(
        self,
        experiment: ExperimentDefinition,
        *,
        policy: ExecutionPolicy | None = None,
    ) -> int:
        """Validate workflow + experiment parameter bounds and return total case count."""
        effective_policy = policy or ExecutionPolicy(limits=self._limits)
        count = count_experiment_cases(experiment, policy=effective_policy)
        self.plan(experiment.workflow)
        return count

    def run_experiment(
        self,
        experiment: ExperimentDefinition,
        *,
        policy: ExecutionPolicy | None = None,
        cancellation_token: CancellationToken | None = None,
        on_event: EventCallback | None = None,
        max_concurrent_cases: int | None = None,
    ) -> ExperimentResult:
        """Execute a bounded parameter-sweep experiment using a shared resource budget."""
        effective_policy = policy or ExecutionPolicy(limits=self._limits)
        return run_experiment(
            experiment,
            self._registry,
            policy=effective_policy,
            cancellation_token=cancellation_token,
            cache=self._cache,
            on_event=on_event,
            max_concurrent_cases=max_concurrent_cases,
        )

    def run_local_sensitivity(
        self,
        spec: SensitivityStudySpec,
        *,
        policy: ExecutionPolicy | None = None,
    ) -> dict[str, Any]:
        """Run a local finite-difference sensitivity study."""
        return run_local_sensitivity(spec, self._registry, policy=policy)

    def export_json(self, workflow: WorkflowDefinition, *, indent: int | None = 2) -> str:
        """Export a WorkflowDefinition to deterministic JSON."""
        return dump_workflow_json(workflow, indent=indent)

    def load_json(self, raw_json: str | bytes) -> WorkflowDefinition:
        """Load and validate a WorkflowDefinition from JSON text/bytes."""
        return load_workflow_json(raw_json, limits=self._limits)

    def load_file(self, path: str | Path) -> WorkflowDefinition:
        """Load and validate a WorkflowDefinition from a JSON file."""
        return load_workflow_file(path, limits=self._limits)
