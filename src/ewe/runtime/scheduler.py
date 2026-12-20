"""Dependency-aware DAG scheduler supporting sequential, threaded, and process execution."""

from __future__ import annotations

import concurrent.futures
import copy
import heapq
import time
from datetime import UTC, datetime
from typing import Any

from ewe.contracts.immutability import thaw_value
from ewe.contracts.ports import MISSING, PortSpec, validate_port_value
from ewe.diagnostics.models import Diagnostic, ErrorCode
from ewe.exceptions import EweError, ResourceLimitError
from ewe.models.workflow import LiteralInputBinding, WorkflowInputBinding, WorkflowInputDecl
from ewe.planning.planner import ExecutionPlan, PlannedNode
from ewe.provenance.models import NodeProvenance, ProvenanceRecord, digest_port_values
from ewe.runtime.cache.persistent import PersistentComputationCache
from ewe.runtime.cache.store import (
    ComputationCache,
    compute_cache_key,
    compute_implementation_identity,
    is_cache_eligible,
)
from ewe.runtime.cancellation import CancellationToken
from ewe.runtime.checkpoints.manager import CheckpointManager
from ewe.runtime.checkpoints.models import CheckpointPolicy
from ewe.runtime.events import EventCollector, EventType
from ewe.runtime.metrics import RuntimeMetrics
from ewe.runtime.policies import (
    CachePolicy,
    ExecutionMode,
    ExecutionPolicy,
    FailurePolicy,
)
from ewe.runtime.resources import OperationResourceSpec, ResourceBudget
from ewe.runtime.states import (
    NodeState,
    WorkflowState,
    transition_node_state,
    transition_workflow_state,
)
from ewe.runtime.workers.base import WorkerOutcome
from ewe.runtime.workers.process import ProcessWorkerBackend
from ewe.runtime.workers.sequential import SequentialWorkerBackend
from ewe.runtime.workers.threaded import ThreadedWorkerBackend
from ewe.version import __version__


def _wf_input_to_port_spec(decl: WorkflowInputDecl) -> PortSpec:
    return PortSpec(
        name=decl.name,
        port_type=decl.port_type,
        required=decl.required,
        allow_null=decl.allow_null,
        has_default=decl.has_default,
        default_value=thaw_value(decl.default_value),
        description=decl.description,
        unit_hint=decl.unit_hint,
        quantity_kind=decl.quantity_kind,
    )


def validate_workflow_inputs(
    plan: ExecutionPlan,
    raw_inputs: dict[str, Any],
) -> tuple[dict[str, Any], list[Diagnostic]]:
    """Validate runtime workflow inputs against declared WorkflowInputDecl contracts."""
    validated: dict[str, Any] = {}
    diagnostics: list[Diagnostic] = []
    declared = {decl.name: decl for decl in plan.workflow_inputs}

    for key in sorted(raw_inputs):
        if key not in declared:
            diagnostics.append(
                Diagnostic(
                    code=ErrorCode.INVALID_INPUT,
                    message=f"Unexpected workflow input '{key}'.",
                    workflow_id=plan.workflow_id,
                    field=key,
                )
            )

    for decl in plan.workflow_inputs:
        raw_val = raw_inputs.get(decl.name, MISSING)
        try:
            validated[decl.name] = validate_port_value(
                _wf_input_to_port_spec(decl),
                raw_val,
                limits=plan.limits,
                context_label=f"workflow input '{decl.name}'",
            )
        except EweError as exc:
            for d in exc.diagnostics:
                diagnostics.append(d.model_copy(update={"workflow_id": plan.workflow_id}))

    return validated, diagnostics


def resolve_node_inputs(
    planned: PlannedNode,
    wf_inputs: dict[str, Any],
    node_outputs: dict[str, dict[str, Any]],
    plan: ExecutionPlan,
) -> dict[str, Any]:
    """Resolve and strictly validate all input ports for a planned node."""
    raw_by_port: dict[str, Any] = {}
    for edge in planned.incoming_edges:
        raw_by_port[edge.target_port] = node_outputs[edge.source_node][edge.source_port]

    for port_name, binding in planned.input_bindings.items():
        if isinstance(binding, WorkflowInputBinding):
            raw_by_port[port_name] = wf_inputs[binding.input_name]
        elif isinstance(binding, LiteralInputBinding):
            raw_by_port[port_name] = thaw_value(binding.value)

    validated: dict[str, Any] = {}
    for port in planned.operation.spec.inputs:
        val = raw_by_port.get(port.name, MISSING)
        validated[port.name] = validate_port_value(
            port,
            val,
            limits=plan.limits,
            node_id=planned.node_id,
        )
    return validated


def validate_node_outputs(
    planned: PlannedNode,
    raw_outputs: Any,
    plan: ExecutionPlan,
) -> dict[str, Any]:
    """Validate all declared outputs from an operation handler."""
    if not isinstance(raw_outputs, dict):
        raise EweError(
            f"Operation '{planned.operation.spec.operation_id}' must return a dict.",
            code=ErrorCode.INVALID_OUTPUT,
            diagnostic=Diagnostic(
                code=ErrorCode.INVALID_OUTPUT,
                message=f"Operation '{planned.operation.spec.operation_id}' returned non-dict.",
                workflow_id=plan.workflow_id,
                node_id=planned.node_id,
            ),
        )

    expected_names = {p.name for p in planned.operation.spec.outputs}
    for key in raw_outputs:
        if key not in expected_names:
            raise EweError(
                f"Operation '{planned.operation.spec.operation_id}' returned undeclared "
                f"output port '{key}'.",
                code=ErrorCode.INVALID_OUTPUT,
                diagnostic=Diagnostic(
                    code=ErrorCode.INVALID_OUTPUT,
                    message=f"Undeclared output port '{key}'.",
                    workflow_id=plan.workflow_id,
                    node_id=planned.node_id,
                    port=key,
                ),
            )

    validated: dict[str, Any] = {}
    for port in planned.operation.spec.outputs:
        val = raw_outputs.get(port.name, MISSING)
        validated[port.name] = validate_port_value(
            port,
            val,
            limits=plan.limits,
            node_id=planned.node_id,
            is_output=True,
        )
    return validated


def _extract_resource_spec(planned: PlannedNode) -> OperationResourceSpec:
    hints = thaw_value(planned.operation.spec.resource_hints)
    if not hints:
        return OperationResourceSpec()
    allowed = {
        k: hints[k]
        for k in (
            "cpu_weight",
            "estimated_memory_mb",
            "thread_safe",
            "process_compatible",
            "cost_category",
        )
        if k in hints
    }
    if not allowed:
        return OperationResourceSpec()
    return OperationResourceSpec.model_validate(allowed)


def _count_elements(obj: Any) -> int:
    """Iteratively count scalar/array elements for aggregate workflow resource accounting."""
    count = 0
    stack: list[Any] = [obj]
    while stack:
        cur = stack.pop()
        if isinstance(cur, list | tuple):
            count += len(cur)
            stack.extend(cur)
        elif isinstance(cur, dict):
            stack.extend(cur.values())
        else:
            count += 1
    return count


def build_provenance(
    *,
    plan: ExecutionPlan,
    run_id: str,
    status: WorkflowState,
    started_at_utc: datetime,
    completed_at_utc: datetime,
    duration_seconds: float,
    wf_inputs: dict[str, Any],
    wf_outputs: dict[str, Any],
    node_provenance: dict[str, NodeProvenance],
    diagnostics: list[Diagnostic],
) -> ProvenanceRecord:
    """Build a complete ProvenanceRecord for a workflow run."""
    return ProvenanceRecord(
        run_id=run_id,
        plan_id=plan.plan_id,
        workflow_id=plan.workflow_id,
        workflow_revision=plan.workflow_revision,
        semantic_digest=plan.semantic_digest,
        status=status.value,
        started_at_utc=started_at_utc,
        completed_at_utc=completed_at_utc,
        duration_seconds=duration_seconds,
        runtime_version=__version__,
        python_version=__import__("platform").python_version(),
        platform_system=__import__("platform").system(),
        platform_machine=__import__("platform").machine(),
        workflow_input_digests=digest_port_values(wf_inputs),
        workflow_output_digests=digest_port_values(wf_outputs),
        nodes=node_provenance,
        diagnostics=tuple(diagnostics),
    )


def run_scheduled_plan(
    plan: ExecutionPlan,
    *,
    run_id: str,
    run_started_utc: datetime,
    run_t0: float,
    validated_wf_inputs: dict[str, Any],
    policy: ExecutionPolicy,
    collector: EventCollector,
    cancellation_token: CancellationToken | None,
    cache: ComputationCache | None,
    shared_budget: ResourceBudget | None,
    node_result_cls: type[Any],
    execution_result_cls: type[Any],
    persistence: Any = None,
    checkpoint_mgr: CheckpointManager | None = None,
    checkpoint_policy: CheckpointPolicy = CheckpointPolicy.EVERY_NODE,
    preloaded_node_outputs: dict[str, dict[str, Any]] | None = None,
    on_node_committed: Any = None,
) -> Any:
    """Execute a compiled ExecutionPlan using the configured mode, scheduler, and budget."""
    wf_state = WorkflowState.READY
    wf_state = transition_workflow_state(
        wf_state, WorkflowState.RUNNING, workflow_id=plan.workflow_id
    )
    collector.emit(
        EventType.WORKFLOW_EXECUTION_STARTED,
        payload={
            "workflow_id": plan.workflow_id,
            "node_count": len(plan.execution_order),
            "mode": policy.mode.value,
        },
    )

    node_states: dict[str, NodeState] = {nid: NodeState.PENDING for nid in plan.execution_order}
    node_outputs: dict[str, dict[str, Any]] = {}
    node_results: dict[str, Any] = {}
    node_provenance: dict[str, NodeProvenance] = {}
    output_artifact_map: dict[str, str] = {}
    all_diagnostics: list[Diagnostic] = []

    if preloaded_node_outputs:
        for pre_nid in plan.execution_order:
            if pre_nid in preloaded_node_outputs:
                pre_out = copy.deepcopy(preloaded_node_outputs[pre_nid])
                node_outputs[pre_nid] = pre_out
                node_states[pre_nid] = NodeState.SUCCEEDED
                node_results[pre_nid] = node_result_cls(
                    node_id=pre_nid,
                    state=NodeState.SUCCEEDED,
                    outputs=copy.deepcopy(pre_out),
                    duration_seconds=0.0,
                )
                node_provenance[pre_nid] = NodeProvenance(
                    node_id=pre_nid,
                    operation_id=plan.nodes[pre_nid].operation.spec.operation_id,
                    operation_version=plan.nodes[pre_nid].operation.spec.version,
                    status=NodeState.SUCCEEDED.value,
                    dependencies=plan.nodes[pre_nid].dependencies,
                    output_digests=digest_port_values(pre_out),
                    scientific_assumptions=plan.nodes[
                        pre_nid
                    ].operation.spec.scientific_assumptions,
                )

    max_workers = (
        1
        if policy.mode == ExecutionMode.SEQUENTIAL
        else (
            policy.max_worker_processes
            if policy.mode == ExecutionMode.PROCESS
            else policy.max_concurrent_nodes
        )
    )
    budget = shared_budget or ResourceBudget(
        max_workers=max_workers,
        max_memory_mb=policy.max_aggregate_memory_mb,
        max_queued=policy.max_queued_operations,
    )

    seq_backend = SequentialWorkerBackend()
    thread_backend: ThreadedWorkerBackend | None = (
        ThreadedWorkerBackend(max_workers=max_workers)
        if policy.mode == ExecutionMode.THREAD
        else None
    )
    proc_backend: ProcessWorkerBackend | None = (
        ProcessWorkerBackend() if policy.mode == ExecutionMode.PROCESS else None
    )
    proc_coordinator: concurrent.futures.ThreadPoolExecutor | None = (
        concurrent.futures.ThreadPoolExecutor(
            max_workers=max_workers,
            thread_name_prefix="ewe-proc-coord",
        )
        if policy.mode == ExecutionMode.PROCESS
        else None
    )

    unresolved_deps: dict[str, set[str]] = {
        nid: {d for d in plan.nodes[nid].dependencies if node_states[d] != NodeState.SUCCEEDED}
        for nid in plan.execution_order
        if node_states[nid] == NodeState.PENDING
    }
    ready_heap: list[str] = [nid for nid, deps in unresolved_deps.items() if not deps]
    heapq.heapify(ready_heap)
    for nid in ready_heap:
        collector.emit(EventType.OPERATION_QUEUED, node_id=nid)

    inflight: dict[
        concurrent.futures.Future[WorkerOutcome],
        tuple[str, PlannedNode, OperationResourceSpec, dict[str, Any], datetime, float, int],
    ] = {}

    any_node_failed = False
    cancelled = False
    cancel_emitted = False
    workflow_deadline = (
        run_t0 + policy.timeout_policy.workflow_timeout_seconds
        if policy.timeout_policy.workflow_timeout_seconds is not None
        else None
    )

    total_queue_wait_s = 0.0
    total_startup_s = 0.0
    total_exec_s = 0.0
    cache_hits = 0
    cache_misses = 0
    total_elements = 0

    def _is_past_workflow_deadline() -> bool:
        return workflow_deadline is not None and time.monotonic() >= workflow_deadline

    def _mark_skipped(nid: str, planned: PlannedNode, reason: str, code: ErrorCode) -> None:
        node_states[nid] = transition_node_state(node_states[nid], NodeState.SKIPPED, node_id=nid)
        diag = Diagnostic(code=code, message=reason, workflow_id=plan.workflow_id, node_id=nid)
        collector.emit(EventType.NODE_SKIPPED, node_id=nid, payload={"reason": reason})
        node_results[nid] = node_result_cls(
            node_id=nid,
            state=NodeState.SKIPPED,
            diagnostics=(diag,),
        )
        node_provenance[nid] = NodeProvenance(
            node_id=nid,
            operation_id=planned.operation.spec.operation_id,
            operation_version=planned.operation.spec.version,
            status=NodeState.SKIPPED.value,
            dependencies=planned.dependencies,
            scientific_assumptions=planned.operation.spec.scientific_assumptions,
        )

    def _mark_cancelled(nid: str, planned: PlannedNode, reason: str) -> None:
        node_states[nid] = transition_node_state(node_states[nid], NodeState.CANCELLED, node_id=nid)
        diag = Diagnostic(
            code=ErrorCode.EXECUTION_CANCELLED,
            message=reason,
            workflow_id=plan.workflow_id,
            node_id=nid,
        )
        collector.emit(EventType.NODE_CANCELLED, node_id=nid)
        node_results[nid] = node_result_cls(
            node_id=nid,
            state=NodeState.CANCELLED,
            diagnostics=(diag,),
        )
        node_provenance[nid] = NodeProvenance(
            node_id=nid,
            operation_id=planned.operation.spec.operation_id,
            operation_version=planned.operation.spec.version,
            status=NodeState.CANCELLED.value,
            dependencies=planned.dependencies,
            scientific_assumptions=planned.operation.spec.scientific_assumptions,
        )

    def _release_dependents(nid: str) -> None:
        for dep_id in plan.nodes[nid].dependents:
            if nid in unresolved_deps[dep_id]:
                unresolved_deps[dep_id].remove(nid)
                if not unresolved_deps[dep_id] and node_states[dep_id] == NodeState.PENDING:
                    heapq.heappush(ready_heap, dep_id)
                    collector.emit(EventType.OPERATION_QUEUED, node_id=dep_id)

    def _finalize_node_success(
        nid: str,
        planned: PlannedNode,
        resolved_inputs: dict[str, Any],
        validated_out: dict[str, Any],
        started_utc: datetime,
        duration_s: float,
        cache_key: str | None,
    ) -> None:
        nonlocal total_elements, any_node_failed
        total_elements += _count_elements(validated_out)
        if total_elements > plan.limits.max_total_workflow_elements:
            raise ResourceLimitError(
                f"Cumulative workflow elements ({total_elements}) exceeded "
                f"max_total_workflow_elements={plan.limits.max_total_workflow_elements}."
            )
        if (
            cache is not None
            and policy.cache_policy == CachePolicy.READ_WRITE
            and cache_key is not None
        ):
            if isinstance(cache, PersistentComputationCache):
                cache.put_for_operation(cache_key, validated_out, planned.operation)
            else:
                cache.put(cache_key, validated_out)
        stored_out = copy.deepcopy(validated_out)
        node_outputs[nid] = stored_out
        node_states[nid] = transition_node_state(node_states[nid], NodeState.SUCCEEDED, node_id=nid)
        collector.emit(
            EventType.NODE_COMPLETED,
            node_id=nid,
            payload={"duration_seconds": duration_s},
        )
        node_results[nid] = node_result_cls(
            node_id=nid,
            state=NodeState.SUCCEEDED,
            outputs=copy.deepcopy(stored_out),
            duration_seconds=duration_s,
        )
        completed_utc = datetime.now(UTC)
        node_provenance[nid] = NodeProvenance(
            node_id=nid,
            operation_id=planned.operation.spec.operation_id,
            operation_version=planned.operation.spec.version,
            status=NodeState.SUCCEEDED.value,
            dependencies=planned.dependencies,
            input_digests=digest_port_values(resolved_inputs),
            output_digests=digest_port_values(validated_out),
            started_at_utc=started_utc,
            completed_at_utc=completed_utc,
            duration_seconds=duration_s,
            scientific_assumptions=planned.operation.spec.scientific_assumptions,
        )
        if persistence is not None:
            art_id = persistence.record_node_committed(
                run_id=run_id,
                node_id=nid,
                operation_id=planned.operation.spec.operation_id,
                operation_version=planned.operation.spec.version,
                spec_dict=planned.operation.spec.model_dump(mode="json"),
                implementation_digest=compute_implementation_identity(planned.operation),
                state=NodeState.SUCCEEDED,
                worker_backend=policy.mode.value,
                resolved_inputs=resolved_inputs,
                outputs=validated_out,
                diagnostics=(),
                started_at_utc=started_utc,
                completed_at_utc=completed_utc,
                duration_seconds=duration_s,
                cache_status="hit"
                if cache_key is None and policy.cache_policy != CachePolicy.DISABLED
                else "miss",
            )
            if art_id is not None:
                output_artifact_map[nid] = art_id
            if checkpoint_mgr is not None and checkpoint_policy == CheckpointPolicy.EVERY_NODE:
                completed_tuple = tuple(
                    n for n in plan.execution_order if node_states[n] == NodeState.SUCCEEDED
                )
                checkpoint_mgr.create_checkpoint(
                    run_id=run_id,
                    workflow_id=plan.workflow_id,
                    workflow_revision=plan.workflow_revision,
                    semantic_digest=plan.semantic_digest,
                    completed_nodes=completed_tuple,
                    node_states={k: v.value for k, v in node_states.items()},
                    output_artifact_map=dict(output_artifact_map),
                )
            if on_node_committed is not None:
                on_node_committed(nid)
        _release_dependents(nid)

    def _finalize_node_failure(
        nid: str,
        planned: PlannedNode,
        resolved_inputs: dict[str, Any],
        code: ErrorCode,
        message: str,
        started_utc: datetime,
        duration_s: float,
    ) -> None:
        nonlocal any_node_failed
        any_node_failed = True
        node_states[nid] = transition_node_state(node_states[nid], NodeState.FAILED, node_id=nid)
        diag = Diagnostic(
            code=code,
            message=message,
            workflow_id=plan.workflow_id,
            node_id=nid,
        )
        all_diagnostics.append(diag)
        collector.emit(
            EventType.NODE_FAILED,
            node_id=nid,
            payload={
                "error_code": code.value,
                "message": message,
                "duration_seconds": duration_s,
            },
        )
        node_results[nid] = node_result_cls(
            node_id=nid,
            state=NodeState.FAILED,
            diagnostics=(diag,),
            duration_seconds=duration_s,
        )
        node_provenance[nid] = NodeProvenance(
            node_id=nid,
            operation_id=planned.operation.spec.operation_id,
            operation_version=planned.operation.spec.version,
            status=NodeState.FAILED.value,
            dependencies=planned.dependencies,
            input_digests=digest_port_values(resolved_inputs) if resolved_inputs else {},
            started_at_utc=started_utc,
            completed_at_utc=datetime.now(UTC),
            duration_seconds=duration_s,
            scientific_assumptions=planned.operation.spec.scientific_assumptions,
        )
        _release_dependents(nid)

    try:
        while ready_heap or inflight:
            # Drain completed futures first if any are done
            if inflight:
                done_futs = [f for f in inflight if f.done()]
                if not done_futs and (not ready_heap or _is_past_workflow_deadline()):
                    done_set, _ = concurrent.futures.wait(
                        inflight.keys(),
                        timeout=0.05,
                        return_when=concurrent.futures.FIRST_COMPLETED,
                    )
                    done_futs = list(done_set)

                for fut in done_futs:
                    nid, planned, res_spec, resolved_inputs, started_utc, t_dispatch, attempt = (
                        inflight.pop(fut)
                    )
                    budget.release(
                        cpu_weight=res_spec.cpu_weight,
                        memory_mb=res_spec.estimated_memory_mb,
                    )
                    try:
                        outcome = fut.result()
                    except Exception as exc:
                        outcome = WorkerOutcome(
                            status="FAILED",
                            error_code=ErrorCode.INTERNAL_ERROR,
                            error_message=f"Worker future failed with {type(exc).__name__}.",
                        )

                    total_startup_s += outcome.startup_seconds
                    total_exec_s += outcome.exec_seconds
                    node_duration = max(0.0, time.monotonic() - t_dispatch)

                    if outcome.status == "TIMED_OUT":
                        collector.emit(
                            EventType.DEADLINE_EXCEEDED,
                            node_id=nid,
                            payload={"terminated": outcome.terminated},
                        )
                        if outcome.terminated:
                            collector.emit(EventType.WORKER_TERMINATED, node_id=nid)
                        _finalize_node_failure(
                            nid,
                            planned,
                            resolved_inputs,
                            outcome.error_code or ErrorCode.OPERATION_FAILED,
                            outcome.error_message or "Node exceeded deadline.",
                            started_utc,
                            node_duration,
                        )
                        continue

                    if outcome.status == "CANCELLED":
                        cancelled = True
                        _mark_cancelled(
                            nid,
                            planned,
                            outcome.error_message or f"Node '{nid}' cancelled.",
                        )
                        _release_dependents(nid)
                        continue

                    if outcome.status == "FAILED":
                        err_code = outcome.error_code or ErrorCode.OPERATION_FAILED
                        if (
                            attempt < policy.retry_policy.max_attempts
                            and policy.retry_policy.is_retryable(err_code)
                            and not (cancellation_token and cancellation_token.is_cancelled)
                            and not _is_past_workflow_deadline()
                        ):
                            collector.emit(
                                EventType.RETRY_SCHEDULED,
                                node_id=nid,
                                payload={"attempt": attempt + 1, "error_code": err_code.value},
                            )
                            if policy.retry_policy.backoff_seconds > 0.0:
                                time.sleep(policy.retry_policy.backoff_seconds)
                            # Re-dispatch retry immediately if capacity available, else push back
                            heapq.heappush(ready_heap, nid)
                            # Reset state to PENDING for clean re-dispatch
                            node_states[nid] = NodeState.PENDING
                            continue

                        _finalize_node_failure(
                            nid,
                            planned,
                            resolved_inputs,
                            err_code,
                            outcome.error_message or "Operation failed.",
                            started_utc,
                            node_duration,
                        )
                        continue

                    # Validate outputs before marking SUCCEEDED
                    try:
                        validated_out = validate_node_outputs(planned, outcome.outputs, plan)
                        c_key = (
                            compute_cache_key(
                                planned.operation,
                                resolved_inputs,
                                thaw_value(planned.validated_config),
                            )
                            if cache is not None and is_cache_eligible(planned.operation)
                            else None
                        )
                        _finalize_node_success(
                            nid,
                            planned,
                            resolved_inputs,
                            validated_out,
                            started_utc,
                            node_duration,
                            c_key,
                        )
                    except EweError as exc:
                        _finalize_node_failure(
                            nid,
                            planned,
                            resolved_inputs,
                            exc.code,
                            exc.diagnostics[0].message,
                            started_utc,
                            node_duration,
                        )

            # Dispatch eligible ready nodes
            deferred_ready: list[str] = []
            while ready_heap:
                nid = heapq.heappop(ready_heap)
                planned = plan.nodes[nid]

                if cancellation_token is not None and cancellation_token.is_cancelled:
                    if not cancel_emitted:
                        collector.emit(
                            EventType.CANCELLATION_REQUESTED,
                            payload={"reason": cancellation_token.reason},
                        )
                        cancel_emitted = True
                    cancelled = True
                    _mark_cancelled(nid, planned, f"Node '{nid}' cancelled before execution.")
                    _release_dependents(nid)
                    continue

                if _is_past_workflow_deadline():
                    collector.emit(EventType.DEADLINE_EXCEEDED, node_id=nid)
                    _finalize_node_failure(
                        nid,
                        planned,
                        {},
                        ErrorCode.OPERATION_FAILED,
                        "Workflow wall-clock deadline exceeded.",
                        datetime.now(UTC),
                        0.0,
                    )
                    continue

                failed_deps = [
                    dep for dep in planned.dependencies if node_states[dep] != NodeState.SUCCEEDED
                ]
                if failed_deps or (
                    policy.failure_policy == FailurePolicy.FAIL_FAST and any_node_failed
                ):
                    reason = (
                        f"Skipped because dependency failed: {', '.join(failed_deps)}."
                        if failed_deps
                        else "Skipped due to fail-fast policy after upstream workflow failure."
                    )
                    _mark_skipped(nid, planned, reason, ErrorCode.DEPENDENCY_FAILED)
                    _release_dependents(nid)
                    continue

                res_spec = _extract_resource_spec(planned)
                if policy.mode == ExecutionMode.PROCESS and not res_spec.process_compatible:
                    _finalize_node_failure(
                        nid,
                        planned,
                        {},
                        ErrorCode.INVALID_WORKFLOW,
                        f"Operation '{planned.operation.spec.operation_id}' is not process_compatible.",
                        datetime.now(UTC),
                        0.0,
                    )
                    continue

                if policy.mode == ExecutionMode.THREAD and not res_spec.thread_safe and inflight:
                    deferred_ready.append(nid)
                    continue

                # Resolve & validate inputs before cache lookup or worker dispatch
                try:
                    resolved_inputs = resolve_node_inputs(
                        planned, validated_wf_inputs, node_outputs, plan
                    )
                except EweError as exc:
                    _finalize_node_failure(
                        nid,
                        planned,
                        {},
                        exc.code,
                        exc.diagnostics[0].message,
                        datetime.now(UTC),
                        0.0,
                    )
                    continue

                # Cache lookup (if enabled and eligible)
                c_key = None
                if (
                    cache is not None
                    and policy.cache_policy != CachePolicy.DISABLED
                    and is_cache_eligible(planned.operation)
                ):
                    c_key = compute_cache_key(
                        planned.operation,
                        resolved_inputs,
                        thaw_value(planned.validated_config),
                    )
                    cached_out = cache.get(c_key)
                    if cached_out is not None:
                        try:
                            validated_cached = validate_node_outputs(planned, cached_out, plan)
                            cache_hits += 1
                            node_states[nid] = transition_node_state(
                                node_states[nid], NodeState.READY, node_id=nid
                            )
                            collector.emit(EventType.NODE_READY, node_id=nid)
                            node_states[nid] = transition_node_state(
                                node_states[nid], NodeState.RUNNING, node_id=nid
                            )
                            collector.emit(EventType.CACHE_HIT, node_id=nid, payload={"key": c_key})
                            _finalize_node_success(
                                nid,
                                planned,
                                resolved_inputs,
                                validated_cached,
                                datetime.now(UTC),
                                0.0,
                                None,
                            )
                            continue
                        except EweError:
                            cache.invalidate(c_key)
                    cache_misses += 1
                    collector.emit(EventType.CACHE_MISS, node_id=nid, payload={"key": c_key})

                # Resource admission check
                try:
                    budget.validate_request(
                        cpu_weight=res_spec.cpu_weight,
                        memory_mb=res_spec.estimated_memory_mb,
                        label=f"Node '{nid}'",
                    )
                except ResourceLimitError as exc:
                    _finalize_node_failure(
                        nid,
                        planned,
                        resolved_inputs,
                        ErrorCode.RESOURCE_LIMIT_EXCEEDED,
                        exc.diagnostics[0].message,
                        datetime.now(UTC),
                        0.0,
                    )
                    continue

                if not budget.try_acquire(
                    cpu_weight=res_spec.cpu_weight,
                    memory_mb=res_spec.estimated_memory_mb,
                ):
                    collector.emit(EventType.RESOURCE_ADMISSION_DELAYED, node_id=nid)
                    deferred_ready.append(nid)
                    break

                # Transition to READY -> RUNNING
                node_states[nid] = transition_node_state(
                    node_states[nid], NodeState.READY, node_id=nid
                )
                collector.emit(EventType.NODE_READY, node_id=nid)
                node_states[nid] = transition_node_state(
                    node_states[nid], NodeState.RUNNING, node_id=nid
                )
                collector.emit(
                    EventType.WORKER_ASSIGNED,
                    node_id=nid,
                    payload={"mode": policy.mode.value},
                )
                collector.emit(
                    EventType.NODE_STARTED,
                    node_id=nid,
                    payload={
                        "operation_id": planned.operation.spec.operation_id,
                        "operation_version": planned.operation.spec.version,
                    },
                )

                handler_inputs = copy.deepcopy(resolved_inputs)
                handler_config = thaw_value(planned.validated_config)
                started_utc = datetime.now(UTC)
                t_dispatch = time.monotonic()

                if policy.mode == ExecutionMode.SEQUENTIAL:
                    try:
                        outcome = WorkerOutcome(status="FAILED")
                        for attempt in range(1, policy.retry_policy.max_attempts + 1):
                            outcome = seq_backend.execute_node(
                                planned.operation,
                                handler_inputs,
                                handler_config,
                                timeout_seconds=policy.timeout_policy.node_timeout_seconds,
                                grace_seconds=policy.timeout_policy.termination_grace_seconds,
                                cancellation_token=cancellation_token,
                                native_threads=policy.native_threads_per_worker,
                            )
                            if (
                                outcome.status == "FAILED"
                                and attempt < policy.retry_policy.max_attempts
                                and outcome.error_code is not None
                                and policy.retry_policy.is_retryable(outcome.error_code)
                            ):
                                collector.emit(
                                    EventType.RETRY_SCHEDULED,
                                    node_id=nid,
                                    payload={"attempt": attempt + 1},
                                )
                                if policy.retry_policy.backoff_seconds > 0.0:
                                    time.sleep(policy.retry_policy.backoff_seconds)
                                continue
                            break
                    finally:
                        budget.release(
                            cpu_weight=res_spec.cpu_weight,
                            memory_mb=res_spec.estimated_memory_mb,
                        )

                    total_exec_s += outcome.exec_seconds
                    node_duration = max(0.0, time.monotonic() - t_dispatch)
                    if (
                        cancellation_token is not None
                        and cancellation_token.is_cancelled
                        and not cancel_emitted
                    ):
                        collector.emit(
                            EventType.CANCELLATION_REQUESTED,
                            payload={"reason": cancellation_token.reason},
                        )
                        cancel_emitted = True
                    if outcome.status == "CANCELLED":
                        cancelled = True
                        _mark_cancelled(nid, planned, outcome.error_message or "Cancelled.")
                        _release_dependents(nid)
                    elif outcome.status == "FAILED":
                        _finalize_node_failure(
                            nid,
                            planned,
                            resolved_inputs,
                            outcome.error_code or ErrorCode.OPERATION_FAILED,
                            outcome.error_message or "Operation failed.",
                            started_utc,
                            node_duration,
                        )
                    else:
                        try:
                            validated_out = validate_node_outputs(planned, outcome.outputs, plan)
                            _finalize_node_success(
                                nid,
                                planned,
                                resolved_inputs,
                                validated_out,
                                started_utc,
                                node_duration,
                                c_key,
                            )
                        except EweError as exc:
                            _finalize_node_failure(
                                nid,
                                planned,
                                resolved_inputs,
                                exc.code,
                                exc.diagnostics[0].message,
                                started_utc,
                                node_duration,
                            )
                elif policy.mode == ExecutionMode.THREAD:
                    assert thread_backend is not None
                    collector.emit(EventType.WORKER_STARTED, node_id=nid)
                    fut = thread_backend.submit_async(
                        planned.operation, handler_inputs, handler_config
                    )
                    inflight[fut] = (
                        nid,
                        planned,
                        res_spec,
                        resolved_inputs,
                        started_utc,
                        t_dispatch,
                        1,
                    )
                else:
                    assert proc_coordinator is not None and proc_backend is not None
                    collector.emit(EventType.WORKER_STARTED, node_id=nid)
                    fut = proc_coordinator.submit(
                        proc_backend.execute_node,
                        planned.operation,
                        handler_inputs,
                        handler_config,
                        timeout_seconds=policy.timeout_policy.node_timeout_seconds,
                        grace_seconds=policy.timeout_policy.termination_grace_seconds,
                        cancellation_token=cancellation_token,
                        native_threads=policy.native_threads_per_worker,
                    )
                    inflight[fut] = (
                        nid,
                        planned,
                        res_spec,
                        resolved_inputs,
                        started_utc,
                        t_dispatch,
                        1,
                    )

            for nid in deferred_ready:
                heapq.heappush(ready_heap, nid)

            if ready_heap and not inflight and policy.mode != ExecutionMode.SEQUENTIAL:
                # Yield briefly if budget is temporarily held by another concurrent experiment case
                time.sleep(0.01)

        # Deadlock check: any PENDING node remaining after ready_heap and inflight are empty
        pending_left = [nid for nid, st in node_states.items() if st == NodeState.PENDING]
        if pending_left:
            any_node_failed = True
            for nid in pending_left:
                _finalize_node_failure(
                    nid,
                    plan.nodes[nid],
                    {},
                    ErrorCode.INTERNAL_ERROR,
                    f"Scheduler deadlock: node '{nid}' remained PENDING with no runnable work.",
                    datetime.now(UTC),
                    0.0,
                )
    finally:
        if thread_backend is not None:
            thread_backend.shutdown()
        if proc_coordinator is not None:
            proc_coordinator.shutdown(wait=True)
        if proc_backend is not None:
            proc_backend.shutdown()

    # Determine final workflow state & collect outputs
    final_outputs: dict[str, Any] = {}
    if cancelled:
        wf_state = transition_workflow_state(
            wf_state, WorkflowState.CANCELLED, workflow_id=plan.workflow_id
        )
        all_diagnostics.append(
            Diagnostic(
                code=ErrorCode.EXECUTION_CANCELLED,
                message="Workflow execution was cancelled.",
                workflow_id=plan.workflow_id,
            )
        )
    elif any_node_failed:
        wf_state = transition_workflow_state(
            wf_state, WorkflowState.FAILED, workflow_id=plan.workflow_id
        )
    else:
        missing_wf_outputs: list[str] = []
        for out_decl in plan.workflow_outputs:
            src_out = node_outputs.get(out_decl.source_node)
            if src_out is None or out_decl.source_port not in src_out:
                missing_wf_outputs.append(out_decl.name)
            else:
                final_outputs[out_decl.name] = copy.deepcopy(src_out[out_decl.source_port])

        if missing_wf_outputs:
            wf_state = transition_workflow_state(
                wf_state, WorkflowState.FAILED, workflow_id=plan.workflow_id
            )
            all_diagnostics.append(
                Diagnostic(
                    code=ErrorCode.INVALID_OUTPUT,
                    message=(
                        "Declared workflow outputs missing after execution: "
                        f"{', '.join(missing_wf_outputs)}."
                    ),
                    workflow_id=plan.workflow_id,
                )
            )
        else:
            wf_state = transition_workflow_state(
                wf_state, WorkflowState.SUCCEEDED, workflow_id=plan.workflow_id
            )

    run_completed_utc = datetime.now(UTC)
    total_duration = max(0.0, time.monotonic() - run_t0)
    collector.emit(
        EventType.WORKFLOW_EXECUTION_COMPLETED,
        payload={"state": wf_state.value, "duration_seconds": total_duration},
    )

    metrics = RuntimeMetrics(
        workflow_duration_seconds=total_duration,
        total_queue_wait_seconds=total_queue_wait_s,
        total_worker_startup_seconds=total_startup_s,
        total_operation_exec_seconds=total_exec_s,
        peak_observed_concurrency=budget.peak_active_workers,
        completed_operations=sum(1 for st in node_states.values() if st == NodeState.SUCCEEDED),
        failed_operations=sum(1 for st in node_states.values() if st == NodeState.FAILED),
        skipped_operations=sum(1 for st in node_states.values() if st == NodeState.SKIPPED),
        cancelled_operations=sum(1 for st in node_states.values() if st == NodeState.CANCELLED),
        cache_hits=cache_hits,
        cache_misses=cache_misses,
        dropped_events=collector.dropped_count,
    )

    provenance = build_provenance(
        plan=plan,
        run_id=run_id,
        status=wf_state,
        started_at_utc=run_started_utc,
        completed_at_utc=run_completed_utc,
        duration_seconds=total_duration,
        wf_inputs=validated_wf_inputs,
        wf_outputs=final_outputs,
        node_provenance=node_provenance,
        diagnostics=all_diagnostics,
    )

    if persistence is not None:
        for evt in collector.events():
            persistence.record_event(evt)
        persistence.finalize_run(
            run_id=run_id,
            state=wf_state,
            outputs=final_outputs,
            completed_at_utc=run_completed_utc,
            duration_seconds=total_duration,
            diagnostics=tuple(all_diagnostics),
            provenance_json=provenance.model_dump_json(),
        )

    return execution_result_cls(
        run_id=run_id,
        plan_id=plan.plan_id,
        workflow_id=plan.workflow_id,
        workflow_revision=plan.workflow_revision,
        semantic_digest=plan.semantic_digest,
        state=wf_state,
        outputs=final_outputs,
        node_results=node_results,
        events=collector.events(),
        provenance=provenance,
        diagnostics=tuple(all_diagnostics),
        duration_seconds=total_duration,
        metrics=metrics,
    )
