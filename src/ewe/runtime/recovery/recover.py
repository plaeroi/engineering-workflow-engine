"""Interrupted-run inspection and crash-recovery execution for pure computations."""

from __future__ import annotations

import json
import platform
from datetime import UTC, datetime
from typing import Any

from ewe.diagnostics.models import Diagnostic, ErrorCode
from ewe.exceptions import EweError
from ewe.graph.dag import WorkflowGraph
from ewe.planning.planner import compile_execution_plan
from ewe.registry.registry import OperationRegistry
from ewe.runtime.cache.store import compute_implementation_identity
from ewe.runtime.checkpoints.manager import CheckpointManager
from ewe.runtime.engine import ExecutionResult, execute_plan
from ewe.runtime.policies import ExecutionPolicy
from ewe.runtime.scheduler import validate_node_outputs
from ewe.runtime.states import WorkflowState
from ewe.serialization.json_io import load_workflow_json
from ewe.storage.run_persistence import RunPersistenceCoordinator
from ewe.storage.workspace import Workspace


def inspect_interrupted_runs(workspace: Workspace) -> list[dict[str, Any]]:
    """List runs currently left in RUNNING state along with checkpoint availability."""
    persistence = RunPersistenceCoordinator(workspace)
    cp_mgr = CheckpointManager(workspace)
    running = persistence.list_runs(state=WorkflowState.RUNNING.value, limit=200)
    results: list[dict[str, Any]] = []
    for row in running:
        cp = cp_mgr.get_latest_checkpoint(str(row["run_id"]))
        cp_ok = False
        if cp is not None:
            cp_ok, _errs = cp_mgr.verify_checkpoint(cp)
        results.append(
            {
                "run_id": row["run_id"],
                "workflow_id": row["workflow_id"],
                "workflow_revision": row["workflow_revision"],
                "started_at_utc": row["started_at_utc"],
                "has_checkpoint": cp is not None,
                "checkpoint_valid": cp_ok,
                "completed_nodes": list(cp.completed_nodes) if cp is not None else [],
            }
        )
    return results


def recover_run(
    workspace: Workspace,
    run_id: str,
    registry: OperationRegistry,
    *,
    policy: ExecutionPolicy | None = None,
) -> ExecutionResult:
    """Recover an interrupted run into a new linked run, reusing verified completed nodes."""
    persistence = RunPersistenceCoordinator(workspace)
    cp_mgr = CheckpointManager(workspace)

    run_row = persistence.get_run(run_id)
    if run_row is None:
        raise EweError(f"Unknown run '{run_id}'.", code=ErrorCode.INVALID_INPUT)
    if run_row["state"] != WorkflowState.RUNNING.value:
        raise EweError(
            f"Run '{run_id}' is in terminal state '{run_row['state']}'; "
            "only interrupted RUNNING runs can be recovered.",
            code=ErrorCode.INVALID_WORKFLOW,
        )

    rev_row = workspace.db.query_one(
        "SELECT definition_json FROM workflow_revisions WHERE workflow_id = ? AND revision = ?",
        (run_row["workflow_id"], int(run_row["workflow_revision"])),
    )
    if rev_row is None:
        raise EweError(
            f"Missing stored workflow revision {run_row['workflow_id']}@{run_row['workflow_revision']}.",
            code=ErrorCode.INVALID_WORKFLOW,
        )

    workflow = load_workflow_json(rev_row["definition_json"])
    effective_policy = policy or ExecutionPolicy.model_validate_json(run_row["policy_json"])
    plan = compile_execution_plan(workflow, registry, limits=effective_policy.limits)

    if plan.semantic_digest != run_row["semantic_digest"]:
        raise EweError(
            "Workflow semantic digest mismatch during recovery.",
            code=ErrorCode.INVALID_WORKFLOW,
        )

    raw_inputs = json.loads(run_row["inputs_json"])
    cp = cp_mgr.get_latest_checkpoint(run_id)
    reusable_outputs: dict[str, dict[str, Any]] = {}

    if cp is not None:
        cp_ok, _cp_errs = cp_mgr.verify_checkpoint(cp)
        if cp_ok and cp.python_version == platform.python_version():
            node_runs = {nr["node_id"]: nr for nr in persistence.get_node_runs(run_id)}
            for nid in cp.completed_nodes:
                if nid not in plan.nodes or nid not in node_runs:
                    continue
                planned = plan.nodes[nid]
                nr = node_runs[nid]
                expected_impl = compute_implementation_identity(planned.operation)
                if nr["implementation_digest"] != expected_impl:
                    continue
                art_id = cp.output_artifact_map.get(nid)
                if art_id is None:
                    continue
                try:
                    loaded_out = workspace.load_json_artifact(art_id)
                    validated_out = validate_node_outputs(planned, loaded_out, plan)
                    reusable_outputs[nid] = validated_out
                except Exception:
                    continue

    # Invalidate downstream nodes if any upstream dependency is not reusable
    graph = WorkflowGraph(workflow)
    for nid in plan.execution_order:
        if nid not in reusable_outputs:
            for desc in graph.descendants(nid):
                reusable_outputs.pop(desc, None)

    result = execute_plan(
        plan,
        inputs=raw_inputs,
        policy=effective_policy,
        workspace=workspace,
        preloaded_node_outputs=reusable_outputs,
        recovered_from_run_id=run_id,
    )

    # Preserve original interrupted run as FAILED with recovery reference (never rewrite to SUCCEEDED)
    persistence.finalize_run(
        run_id=run_id,
        state=WorkflowState.FAILED,
        outputs={},
        completed_at_utc=datetime.now(UTC),
        duration_seconds=0.0,
        diagnostics=(
            Diagnostic(
                code=ErrorCode.OPERATION_FAILED,
                message=f"Interrupted run; recovered by run '{result.run_id}'.",
                workflow_id=plan.workflow_id,
            ),
        ),
        provenance_json=run_row["provenance_json"],
    )
    return result
