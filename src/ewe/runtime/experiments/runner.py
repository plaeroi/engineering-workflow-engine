"""Parameter-sweep expansion and bounded concurrent experiment execution."""

from __future__ import annotations

import concurrent.futures
import itertools
import math
import time
from typing import Any

from ewe.diagnostics.models import Diagnostic, ErrorCode
from ewe.exceptions import ResourceLimitError, WorkflowValidationError
from ewe.planning.planner import compile_execution_plan
from ewe.registry.registry import OperationRegistry
from ewe.runtime.cache.store import ComputationCache
from ewe.runtime.cancellation import CancellationToken
from ewe.runtime.engine import execute_plan
from ewe.runtime.events import EventCallback, EventCollector, EventType
from ewe.runtime.experiments.models import (
    DesignConstraintSpec,
    ExperimentCaseResult,
    ExperimentDefinition,
    ExperimentResult,
    LinearRangeParameter,
    LogRangeParameter,
    ParameterSpec,
    SweepCombinationMode,
    ValuesParameter,
)
from ewe.runtime.policies import ExecutionMode, ExecutionPolicy, FailurePolicy
from ewe.runtime.resources import ResourceBudget
from ewe.runtime.states import WorkflowState


def _param_count(spec: ParameterSpec) -> int:
    if isinstance(spec, ValuesParameter):
        return len(spec.values)
    return spec.count


def _expand_single_param(spec: ParameterSpec) -> list[Any]:
    if isinstance(spec, ValuesParameter):
        return list(spec.values)
    if isinstance(spec, LinearRangeParameter):
        if spec.count == 1:
            return [float(spec.start)]
        step = (spec.stop - spec.start) / (spec.count - 1)
        return [spec.start + i * step for i in range(spec.count - 1)] + [float(spec.stop)]
    if isinstance(spec, LogRangeParameter):
        if spec.count == 1:
            return [float(spec.start)]
        log_a = math.log10(spec.start)
        log_b = math.log10(spec.stop)
        step = (log_b - log_a) / (spec.count - 1)
        return [math.pow(10.0, log_a + i * step) for i in range(spec.count - 1)] + [
            float(spec.stop)
        ]
    raise WorkflowValidationError(f"Unsupported parameter spec: {type(spec).__name__}")


def count_experiment_cases(
    experiment: ExperimentDefinition,
    *,
    policy: ExecutionPolicy | None = None,
) -> int:
    """Compute total experiment cases before expansion and enforce configured bounds."""
    effective_policy = policy or ExecutionPolicy()
    names = [p.name for p in experiment.parameters]
    if len(names) != len(set(names)):
        raise WorkflowValidationError("Duplicate parameter names in experiment definition.")

    counts = [_param_count(p) for p in experiment.parameters]
    if experiment.combination_mode == SweepCombinationMode.PAIRED:
        if len(set(counts)) != 1:
            raise WorkflowValidationError(
                f"Paired sweep requires all parameters to have equal length, got {counts}."
            )
        total = counts[0]
    else:
        total = 1
        limit = min(experiment.max_cases, effective_policy.limits.max_experiment_cases)
        for c in counts:
            total *= c
            if total > limit:
                raise ResourceLimitError(
                    f"Experiment Cartesian product exceeds configured case limit ({limit}).",
                    diagnostic=Diagnostic(
                        code=ErrorCode.RESOURCE_LIMIT_EXCEEDED,
                        message=f"Experiment case count exceeds limit ({limit}).",
                        workflow_id=experiment.workflow.workflow_id,
                    ),
                )

    limit = min(experiment.max_cases, effective_policy.limits.max_experiment_cases)
    if total > limit:
        raise ResourceLimitError(
            f"Experiment case count ({total}) exceeds limit ({limit}).",
            diagnostic=Diagnostic(
                code=ErrorCode.RESOURCE_LIMIT_EXCEEDED,
                message=f"Experiment case count ({total}) exceeds limit ({limit}).",
                workflow_id=experiment.workflow.workflow_id,
            ),
        )
    return total


def expand_experiment_cases(
    experiment: ExperimentDefinition,
    *,
    policy: ExecutionPolicy | None = None,
) -> tuple[tuple[str, dict[str, Any]], ...]:
    """Expand bounded experiment parameter combinations deterministically."""
    count_experiment_cases(experiment, policy=policy)
    names = [p.name for p in experiment.parameters]
    expanded_lists = [_expand_single_param(p) for p in experiment.parameters]

    if experiment.combination_mode == SweepCombinationMode.PAIRED:
        combos = list(zip(*expanded_lists, strict=True))
    else:
        combos = list(itertools.product(*expanded_lists))

    cases: list[tuple[str, dict[str, Any]]] = []
    for idx, values in enumerate(combos):
        params = dict(zip(names, values, strict=True))
        cases.append((f"case-{idx:05d}", params))
    return tuple(cases)


def _evaluate_constraints(
    outputs: dict[str, Any],
    constraints: tuple[DesignConstraintSpec, ...],
) -> bool:
    for c in constraints:
        if c.output_name not in outputs:
            return False
        raw = outputs[c.output_name]
        if isinstance(raw, bool) or not isinstance(raw, int | float):
            return False
        val = float(raw)
        if c.operator == "lt" and not (val < c.threshold):
            return False
        if c.operator == "le" and not (val <= c.threshold):
            return False
        if c.operator == "gt" and not (val > c.threshold):
            return False
        if c.operator == "ge" and not (val >= c.threshold):
            return False
        if c.operator == "eq" and val != c.threshold:
            return False
    return True


def run_experiment(
    experiment: ExperimentDefinition,
    registry: OperationRegistry,
    *,
    policy: ExecutionPolicy | None = None,
    cancellation_token: CancellationToken | None = None,
    cache: ComputationCache | None = None,
    on_event: EventCallback | None = None,
    max_concurrent_cases: int | None = None,
) -> ExperimentResult:
    """Execute a bounded parameter-sweep experiment using a shared resource budget."""
    t0 = time.monotonic()
    effective_policy = policy or ExecutionPolicy()
    cases = expand_experiment_cases(experiment, policy=effective_policy)
    plan = compile_execution_plan(
        experiment.workflow,
        registry,
        limits=effective_policy.limits,
    )

    collector = EventCollector(
        experiment.experiment_id,
        max_events=effective_policy.limits.max_retained_events,
        callback=on_event,
    )

    # Single shared ResourceBudget prevents nested parallelism multiplication
    max_workers = (
        1
        if effective_policy.mode == ExecutionMode.SEQUENTIAL
        else (
            effective_policy.max_worker_processes
            if effective_policy.mode == ExecutionMode.PROCESS
            else effective_policy.max_concurrent_nodes
        )
    )
    shared_budget = ResourceBudget(
        max_workers=max_workers,
        max_memory_mb=effective_policy.max_aggregate_memory_mb,
        max_queued=effective_policy.max_queued_operations,
    )

    case_concurrency = (
        1
        if effective_policy.mode == ExecutionMode.SEQUENTIAL
        else min(max_concurrent_cases or max_workers, max_workers, len(cases))
    )

    def _run_one(idx: int, case_id: str, params: dict[str, Any]) -> ExperimentCaseResult:
        collector.emit(
            EventType.EXPERIMENT_CASE_STARTED,
            payload={"case_id": case_id, "case_index": idx},
        )
        merged_inputs = dict(experiment.base_inputs)
        merged_inputs.update(params)
        res = execute_plan(
            plan,
            inputs=merged_inputs,
            cancellation_token=cancellation_token,
            policy=effective_policy,
            cache=cache,
            shared_budget=shared_budget,
        )
        feasible: bool | None = None
        if res.state == WorkflowState.SUCCEEDED:
            feasible = (
                _evaluate_constraints(res.outputs, experiment.constraints)
                if experiment.constraints
                else True
            )
        collector.emit(
            EventType.EXPERIMENT_CASE_COMPLETED,
            payload={"case_id": case_id, "state": res.state.value},
        )
        return ExperimentCaseResult(
            case_index=idx,
            case_id=case_id,
            parameters=params,
            state=res.state,
            outputs=res.outputs,
            feasible=feasible,
            diagnostics=res.diagnostics,
            run_id=res.run_id,
            duration_seconds=res.duration_seconds,
        )

    results_by_idx: dict[int, ExperimentCaseResult] = {}
    if case_concurrency <= 1:
        for idx, (case_id, params) in enumerate(cases):
            results_by_idx[idx] = _run_one(idx, case_id, params)
            if (
                results_by_idx[idx].state == WorkflowState.FAILED
                and effective_policy.failure_policy == FailurePolicy.FAIL_FAST
            ):
                break
    else:
        with concurrent.futures.ThreadPoolExecutor(
            max_workers=case_concurrency,
            thread_name_prefix="ewe-exp",
        ) as pool:
            futs = {
                pool.submit(_run_one, idx, case_id, params): idx
                for idx, (case_id, params) in enumerate(cases)
            }
            for fut in concurrent.futures.as_completed(futs):
                idx = futs[fut]
                results_by_idx[idx] = fut.result()

    ordered_results = tuple(results_by_idx[i] for i in sorted(results_by_idx))
    succeeded = sum(1 for r in ordered_results if r.state == WorkflowState.SUCCEEDED)
    failed = sum(1 for r in ordered_results if r.state == WorkflowState.FAILED)
    cancelled = sum(1 for r in ordered_results if r.state == WorkflowState.CANCELLED)

    # Summarize numeric output columns across succeeded cases
    output_stats: dict[str, dict[str, float]] = {}
    for out_decl in experiment.workflow.outputs:
        vals = [
            float(r.outputs[out_decl.name])
            for r in ordered_results
            if r.state == WorkflowState.SUCCEEDED
            and out_decl.name in r.outputs
            and not isinstance(r.outputs[out_decl.name], bool)
            and isinstance(r.outputs[out_decl.name], int | float)
        ]
        if vals:
            mean_v = math.fsum(vals) / len(vals)
            var_v = math.fsum((v - mean_v) ** 2 for v in vals) / len(vals)
            output_stats[out_decl.name] = {
                "count": float(len(vals)),
                "min": min(vals),
                "max": max(vals),
                "mean": mean_v,
                "population_std": math.sqrt(var_v),
            }

    best_case: ExperimentCaseResult | None = None
    if experiment.objective is not None:
        obj = experiment.objective
        candidates = [
            r
            for r in ordered_results
            if r.state == WorkflowState.SUCCEEDED
            and r.feasible is True
            and obj.output_name in r.outputs
            and not isinstance(r.outputs[obj.output_name], bool)
            and isinstance(r.outputs[obj.output_name], int | float)
        ]
        if candidates:
            key_fn = lambda r: float(r.outputs[obj.output_name])  # noqa: E731
            best_case = (
                max(candidates, key=key_fn)
                if obj.direction == "maximize"
                else min(candidates, key=key_fn)
            )

    duration_s = max(0.0, time.monotonic() - t0)
    collector.emit(
        EventType.EXPERIMENT_COMPLETED,
        payload={"total_cases": len(cases), "succeeded": succeeded, "failed": failed},
    )

    return ExperimentResult(
        experiment_id=experiment.experiment_id,
        workflow_id=experiment.workflow.workflow_id,
        total_cases=len(cases),
        completed_cases=len(ordered_results),
        succeeded_cases=succeeded,
        failed_cases=failed,
        cancelled_cases=cancelled,
        cases=ordered_results,
        summary={
            "output_statistics": output_stats,
            "feasible_cases": sum(1 for r in ordered_results if r.feasible is True),
            "infeasible_cases": sum(1 for r in ordered_results if r.feasible is False),
            "best_observed_note": (
                "Best observed feasible sample from finite sweep; not a proven global optimum."
            ),
        },
        best_observed_case=best_case,
        duration_seconds=duration_s,
    )
