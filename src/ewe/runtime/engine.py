"""Authoritative workflow execution runtime entry point for EWE."""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from ewe.diagnostics.models import Diagnostic
from ewe.planning.planner import ExecutionPlan
from ewe.provenance.models import NodeProvenance, ProvenanceRecord
from ewe.runtime.cache.persistent import PersistentComputationCache
from ewe.runtime.cache.store import ComputationCache
from ewe.runtime.cancellation import CancellationToken
from ewe.runtime.checkpoints.manager import CheckpointManager
from ewe.runtime.checkpoints.models import CheckpointPolicy
from ewe.runtime.events import EventCallback, EventCollector, EventType, ExecutionEvent
from ewe.runtime.metrics import RuntimeMetrics
from ewe.runtime.policies import ExecutionPolicy, FailurePolicy
from ewe.runtime.resources import ResourceBudget
from ewe.runtime.scheduler import (
    build_provenance,
    run_scheduled_plan,
    validate_workflow_inputs,
)
from ewe.runtime.states import (
    NodeState,
    WorkflowState,
    transition_node_state,
    transition_workflow_state,
)


class NodeExecutionResult(BaseModel):
    """Execution outcome for a single node."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    node_id: str
    state: NodeState
    outputs: dict[str, Any] = Field(default_factory=dict)
    diagnostics: tuple[Diagnostic, ...] = ()
    duration_seconds: float | None = Field(default=None, ge=0.0)


class ExecutionResult(BaseModel):
    """Complete structured result of a single workflow execution run."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str
    plan_id: str
    workflow_id: str
    workflow_revision: int
    semantic_digest: str
    state: WorkflowState
    outputs: dict[str, Any] = Field(default_factory=dict)
    node_results: dict[str, NodeExecutionResult] = Field(default_factory=dict)
    events: tuple[ExecutionEvent, ...] = ()
    provenance: ProvenanceRecord
    diagnostics: tuple[Diagnostic, ...] = ()
    duration_seconds: float = Field(ge=0.0)
    metrics: RuntimeMetrics | None = None


def execute_plan(
    plan: ExecutionPlan,
    *,
    inputs: dict[str, Any] | None = None,
    cancellation_token: CancellationToken | None = None,
    failure_policy: FailurePolicy | None = None,
    on_event: EventCallback | None = None,
    policy: ExecutionPolicy | None = None,
    cache: ComputationCache | None = None,
    shared_budget: ResourceBudget | None = None,
    workspace: Any = None,
    checkpoint_policy: CheckpointPolicy = CheckpointPolicy.EVERY_NODE,
    preloaded_node_outputs: dict[str, dict[str, Any]] | None = None,
    recovered_from_run_id: str | None = None,
    on_node_committed: Any = None,
) -> ExecutionResult:
    """Execute a compiled ExecutionPlan under the given ExecutionPolicy."""
    effective_policy = policy or ExecutionPolicy()
    if failure_policy is not None and policy is None:
        effective_policy = effective_policy.model_copy(update={"failure_policy": failure_policy})

    effective_cache = cache
    persistence: Any = None
    checkpoint_mgr: CheckpointManager | None = None
    if workspace is not None:
        from ewe.storage.run_persistence import RunPersistenceCoordinator

        persistence = RunPersistenceCoordinator(workspace)
        checkpoint_mgr = CheckpointManager(workspace)
        if effective_cache is None and effective_policy.cache_policy.value != "disabled":
            effective_cache = PersistentComputationCache(workspace)

    run_id = f"run-{uuid.uuid4().hex}"
    run_started_utc = datetime.now(UTC)
    run_t0 = time.monotonic()

    collector = EventCollector(
        run_id,
        max_events=effective_policy.limits.max_retained_events,
        callback=on_event,
    )
    wf_state = WorkflowState.CREATED
    raw_inputs = dict(inputs or {})

    wf_state = transition_workflow_state(
        wf_state, WorkflowState.VALIDATING, workflow_id=plan.workflow_id
    )
    collector.emit(EventType.WORKFLOW_VALIDATION_STARTED)
    validated_wf_inputs, input_diagnostics = validate_workflow_inputs(plan, raw_inputs)
    collector.emit(
        EventType.WORKFLOW_VALIDATION_COMPLETED,
        payload={"valid": len(input_diagnostics) == 0, "error_count": len(input_diagnostics)},
    )

    if input_diagnostics:
        wf_state = transition_workflow_state(
            wf_state, WorkflowState.FAILED, workflow_id=plan.workflow_id
        )
        run_completed_utc = datetime.now(UTC)
        duration = max(0.0, time.monotonic() - run_t0)
        node_results: dict[str, NodeExecutionResult] = {}
        node_provenance: dict[str, NodeProvenance] = {}
        for nid in plan.execution_order:
            planned = plan.nodes[nid]
            st = transition_node_state(NodeState.PENDING, NodeState.SKIPPED, node_id=nid)
            node_results[nid] = NodeExecutionResult(node_id=nid, state=st)
            node_provenance[nid] = NodeProvenance(
                node_id=nid,
                operation_id=planned.operation.spec.operation_id,
                operation_version=planned.operation.spec.version,
                status=st.value,
                dependencies=planned.dependencies,
                scientific_assumptions=planned.operation.spec.scientific_assumptions,
            )
        collector.emit(
            EventType.WORKFLOW_EXECUTION_COMPLETED,
            payload={"state": wf_state.value, "duration_seconds": duration},
        )
        provenance = build_provenance(
            plan=plan,
            run_id=run_id,
            status=wf_state,
            started_at_utc=run_started_utc,
            completed_at_utc=run_completed_utc,
            duration_seconds=duration,
            wf_inputs={},
            wf_outputs={},
            node_provenance=node_provenance,
            diagnostics=input_diagnostics,
        )
        return ExecutionResult(
            run_id=run_id,
            plan_id=plan.plan_id,
            workflow_id=plan.workflow_id,
            workflow_revision=plan.workflow_revision,
            semantic_digest=plan.semantic_digest,
            state=wf_state,
            outputs={},
            node_results=node_results,
            events=collector.events(),
            provenance=provenance,
            diagnostics=tuple(input_diagnostics),
            duration_seconds=duration,
            metrics=RuntimeMetrics(
                workflow_duration_seconds=duration,
                skipped_operations=len(plan.execution_order),
                dropped_events=collector.dropped_count,
            ),
        )

    if persistence is not None:
        persistence.begin_run(
            run_id=run_id,
            plan=plan,
            inputs=validated_wf_inputs,
            policy=effective_policy,
            started_at_utc=run_started_utc,
            recovered_from_run_id=recovered_from_run_id,
        )

    result: ExecutionResult = run_scheduled_plan(
        plan,
        run_id=run_id,
        run_started_utc=run_started_utc,
        run_t0=run_t0,
        validated_wf_inputs=validated_wf_inputs,
        policy=effective_policy,
        collector=collector,
        cancellation_token=cancellation_token,
        cache=effective_cache,
        shared_budget=shared_budget,
        node_result_cls=NodeExecutionResult,
        execution_result_cls=ExecutionResult,
        persistence=persistence,
        checkpoint_mgr=checkpoint_mgr,
        checkpoint_policy=checkpoint_policy,
        preloaded_node_outputs=preloaded_node_outputs,
        on_node_committed=on_node_committed,
    )
    return result
