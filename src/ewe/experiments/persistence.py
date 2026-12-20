"""Durable experiment persistence and interrupted-experiment resumption."""

from __future__ import annotations

import json
import math
import time
from datetime import UTC, datetime
from typing import Any

from ewe.diagnostics.models import Diagnostic
from ewe.exceptions import EweError
from ewe.planning.planner import compile_execution_plan
from ewe.registry.registry import OperationRegistry
from ewe.runtime.engine import execute_plan
from ewe.runtime.experiments.models import (
    ExperimentCaseResult,
    ExperimentDefinition,
    ExperimentResult,
)
from ewe.runtime.experiments.runner import _evaluate_constraints, expand_experiment_cases
from ewe.runtime.policies import ExecutionPolicy
from ewe.runtime.states import WorkflowState
from ewe.storage.run_persistence import RunPersistenceCoordinator
from ewe.storage.workspace import Workspace


def _summarize_cases(
    experiment: ExperimentDefinition,
    ordered_results: tuple[ExperimentCaseResult, ...],
) -> tuple[dict[str, Any], ExperimentCaseResult | None]:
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
    summary = {
        "output_statistics": output_stats,
        "feasible_cases": sum(1 for r in ordered_results if r.feasible is True),
        "infeasible_cases": sum(1 for r in ordered_results if r.feasible is False),
        "best_observed_note": (
            "Best observed feasible sample from finite sweep; not a proven global optimum."
        ),
    }
    return summary, best_case


def run_persisted_experiment(
    workspace: Workspace,
    experiment: ExperimentDefinition,
    registry: OperationRegistry,
    *,
    policy: ExecutionPolicy | None = None,
    on_case_committed: Any = None,
) -> ExperimentResult:
    """Execute an experiment and persist each case atomically as it completes."""
    t0 = time.monotonic()
    effective_policy = policy or ExecutionPolicy()
    cases = expand_experiment_cases(experiment, policy=effective_policy)
    plan = compile_execution_plan(experiment.workflow, registry, limits=effective_policy.limits)

    persistence = RunPersistenceCoordinator(workspace)
    persistence.register_workflow_revision(experiment.workflow, plan.semantic_digest)

    now = datetime.now(UTC).isoformat()
    with workspace.db.transaction() as conn:
        conn.execute(
            """
            INSERT INTO experiments (
                experiment_id, revision, name, workflow_id, definition_json,
                total_cases, state, summary_json, created_at_utc
            ) VALUES (?, 1, ?, ?, ?, ?, 'RUNNING', '{}', ?)
            ON CONFLICT(experiment_id) DO UPDATE SET
                state = 'RUNNING',
                definition_json = excluded.definition_json,
                total_cases = excluded.total_cases
            """,
            (
                experiment.experiment_id,
                experiment.name,
                experiment.workflow.workflow_id,
                experiment.model_dump_json(),
                len(cases),
                now,
            ),
        )

    results: list[ExperimentCaseResult] = []
    for idx, (case_id, params) in enumerate(cases):
        merged_inputs = dict(experiment.base_inputs)
        merged_inputs.update(params)
        res = execute_plan(plan, inputs=merged_inputs, policy=effective_policy, workspace=workspace)
        feasible: bool | None = None
        if res.state == WorkflowState.SUCCEEDED:
            feasible = (
                _evaluate_constraints(res.outputs, experiment.constraints)
                if experiment.constraints
                else True
            )
        case_res = ExperimentCaseResult(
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
        _commit_case(workspace, experiment.experiment_id, case_res)
        results.append(case_res)
        if on_case_committed is not None:
            on_case_committed(idx, case_res)

    return _finalize_experiment(workspace, experiment, tuple(results), time.monotonic() - t0)


def resume_persisted_experiment(
    workspace: Workspace,
    experiment_id: str,
    registry: OperationRegistry,
    *,
    policy: ExecutionPolicy | None = None,
) -> ExperimentResult:
    """Resume an interrupted persisted experiment, executing only unfinished cases."""
    t0 = time.monotonic()
    exp_row = workspace.db.query_one(
        "SELECT * FROM experiments WHERE experiment_id = ?",
        (experiment_id,),
    )
    if exp_row is None:
        raise EweError(f"Unknown experiment '{experiment_id}'.")

    experiment = ExperimentDefinition.model_validate_json(exp_row["definition_json"])
    effective_policy = policy or ExecutionPolicy()
    cases = expand_experiment_cases(experiment, policy=effective_policy)
    plan = compile_execution_plan(experiment.workflow, registry, limits=effective_policy.limits)

    existing_rows = workspace.db.query_all(
        "SELECT * FROM experiment_cases WHERE experiment_id = ? ORDER BY case_index ASC",
        (experiment_id,),
    )
    existing_by_idx: dict[int, ExperimentCaseResult] = {}
    for row in existing_rows:
        st = WorkflowState(row["state"])
        if st in (WorkflowState.SUCCEEDED, WorkflowState.FAILED):
            existing_by_idx[int(row["case_index"])] = ExperimentCaseResult(
                case_index=int(row["case_index"]),
                case_id=row["case_id"],
                parameters=json.loads(row["parameters_json"]),
                state=st,
                outputs=json.loads(row["outputs_json"]),
                feasible=bool(row["feasible"]) if row["feasible"] is not None else None,
                diagnostics=tuple(
                    Diagnostic.model_validate(d) for d in json.loads(row["diagnostics_json"])
                ),
                run_id=row["run_id"] or "",
                duration_seconds=float(row["duration_seconds"] or 0.0),
            )

    ordered: list[ExperimentCaseResult] = []
    for idx, (case_id, params) in enumerate(cases):
        if idx in existing_by_idx:
            ordered.append(existing_by_idx[idx])
            continue
        merged_inputs = dict(experiment.base_inputs)
        merged_inputs.update(params)
        res = execute_plan(plan, inputs=merged_inputs, policy=effective_policy, workspace=workspace)
        feasible: bool | None = None
        if res.state == WorkflowState.SUCCEEDED:
            feasible = (
                _evaluate_constraints(res.outputs, experiment.constraints)
                if experiment.constraints
                else True
            )
        case_res = ExperimentCaseResult(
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
        _commit_case(workspace, experiment.experiment_id, case_res)
        ordered.append(case_res)

    return _finalize_experiment(workspace, experiment, tuple(ordered), time.monotonic() - t0)


def _commit_case(
    workspace: Workspace,
    experiment_id: str,
    case_res: ExperimentCaseResult,
) -> None:
    with workspace.db.transaction() as conn:
        conn.execute(
            """
            INSERT INTO experiment_cases (
                experiment_id, case_index, case_id, parameters_json, state,
                run_id, outputs_json, feasible, diagnostics_json, duration_seconds
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(experiment_id, case_index) DO UPDATE SET
                state = excluded.state,
                run_id = excluded.run_id,
                outputs_json = excluded.outputs_json,
                feasible = excluded.feasible,
                diagnostics_json = excluded.diagnostics_json,
                duration_seconds = excluded.duration_seconds
            """,
            (
                experiment_id,
                case_res.case_index,
                case_res.case_id,
                json.dumps(case_res.parameters),
                case_res.state.value,
                case_res.run_id,
                json.dumps(case_res.outputs),
                1 if case_res.feasible is True else (0 if case_res.feasible is False else None),
                json.dumps([d.model_dump(mode="json") for d in case_res.diagnostics]),
                case_res.duration_seconds,
            ),
        )
        now = datetime.now(UTC).isoformat()
        conn.execute(
            """
            INSERT OR IGNORE INTO provenance_edges (
                source_kind, source_id, relation, target_kind, target_id, metadata_json, created_at_utc
            ) VALUES ('experiment', ?, 'contains_case', 'run', ?, '{}', ?)
            """,
            (experiment_id, case_res.run_id, now),
        )


def _finalize_experiment(
    workspace: Workspace,
    experiment: ExperimentDefinition,
    ordered_results: tuple[ExperimentCaseResult, ...],
    duration_s: float,
) -> ExperimentResult:
    succeeded = sum(1 for r in ordered_results if r.state == WorkflowState.SUCCEEDED)
    failed = sum(1 for r in ordered_results if r.state == WorkflowState.FAILED)
    cancelled = sum(1 for r in ordered_results if r.state == WorkflowState.CANCELLED)
    summary, best_case = _summarize_cases(experiment, ordered_results)
    final_state = (
        WorkflowState.FAILED.value
        if failed > 0
        else (WorkflowState.CANCELLED.value if cancelled > 0 else WorkflowState.SUCCEEDED.value)
    )
    workspace.db.execute(
        "UPDATE experiments SET state = ?, summary_json = ?, completed_at_utc = ? "
        "WHERE experiment_id = ?",
        (final_state, json.dumps(summary), datetime.now(UTC).isoformat(), experiment.experiment_id),
    )
    return ExperimentResult(
        experiment_id=experiment.experiment_id,
        workflow_id=experiment.workflow.workflow_id,
        total_cases=len(ordered_results),
        completed_cases=len(ordered_results),
        succeeded_cases=succeeded,
        failed_cases=failed,
        cancelled_cases=cancelled,
        cases=ordered_results,
        summary=summary,
        best_observed_case=best_case,
        duration_seconds=max(0.0, duration_s),
    )
