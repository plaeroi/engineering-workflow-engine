"""Integration tests for Phase 4 workspace, CAS, cache, crash recovery, bundles, and CLI."""

from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path

import pytest

from ewe import (
    ArtifactCategory,
    CachePolicy,
    EweError,
    ExecutionMode,
    ExecutionPolicy,
    ExperimentDefinition,
    PortType,
    ValuesParameter,
    WorkflowBuilder,
    WorkflowEngine,
    WorkflowState,
    Workspace,
    WorkspaceAccessMode,
)
from ewe.artifacts.codecs import (
    decode_csv_dataset,
    decode_npy_array,
    encode_csv_dataset,
    encode_npy_array,
)
from ewe.cli.main import main as cli_main
from ewe.experiments.persistence import resume_persisted_experiment, run_persisted_experiment
from ewe.runtime.recovery import inspect_interrupted_runs, recover_run


def test_workspace_lock_backup_cas_dedup_and_codecs(tmp_path: Path) -> None:
    ws_dir = tmp_path / "ws"
    with Workspace.init(ws_dir) as ws:
        # Single-writer contention rejected while open
        with pytest.raises(EweError):
            Workspace.open(ws_dir, mode=WorkspaceAccessMode.SINGLE_WRITER)

        # Read-only inspection allowed
        with Workspace.open(ws_dir, mode=WorkspaceAccessMode.READ_ONLY) as ws_ro:
            assert ws_ro.verify_integrity()["healthy"] is True

        # CAS deduplication
        a1 = ws.store_json_artifact({"x": 42}, category=ArtifactCategory.SCALAR_RESULT)
        a2 = ws.store_json_artifact({"x": 42}, category=ArtifactCategory.SCALAR_RESULT)
        assert a1.content_digest == a2.content_digest
        assert a1.artifact_id != a2.artifact_id
        assert len(ws.store.list_digests()) == 1

        # SQLite backup API
        backup_path = tmp_path / "backup.sqlite3"
        ws.db.backup_to(backup_path)
        assert backup_path.is_file()

    # CSV codec preserves missing cells as None (not 0.0)
    csv_bytes = encode_csv_dataset({"a": [1, None, 3], "b": ["x", "y", "z"]})
    decoded_csv = decode_csv_dataset(csv_bytes)
    assert decoded_csv["a"] == ["1", None, "3"]

    # Safe NPY codec round-trip
    import numpy as np

    npy_bytes = encode_npy_array(np.array([1.0, 2.5, 3.0]))
    arr_out = decode_npy_array(npy_bytes)
    assert arr_out.tolist() == [1.0, 2.5, 3.0]


def test_persistent_cache_across_engine_instances(tmp_path: Path) -> None:
    ws_dir = tmp_path / "ws_cache"
    b = WorkflowBuilder("cache_p4", "Persistent Cache")
    b.declare_input("v", PortType.FLOAT)
    b.add_node("q", "aero.dynamic_pressure")
    b.bind_literal("q", "density", 1.225)
    b.bind_workflow_input("q", "velocity", "v")
    b.declare_output("q", "q", "dynamic_pressure")
    wf = b.build()

    pol = ExecutionPolicy(mode=ExecutionMode.SEQUENTIAL, cache_policy=CachePolicy.READ_WRITE)
    with Workspace.init(ws_dir) as ws:
        r1 = WorkflowEngine(workspace=ws).run(wf, inputs={"v": 100.0}, policy=pol)
        assert r1.state == WorkflowState.SUCCEEDED
        assert r1.metrics is not None and r1.metrics.cache_misses == 1

    with Workspace.open(ws_dir) as ws2:
        eng2 = WorkflowEngine(workspace=ws2)
        r2 = eng2.run(wf, inputs={"v": 100.0}, policy=pol)
        assert r2.metrics is not None and r2.metrics.cache_hits == 1
        assert math.isclose(r2.outputs["q"], 6125.0, rel_tol=1e-12)

        # Changed input misses cache
        r3 = eng2.run(wf, inputs={"v": 120.0}, policy=pol)
        assert r3.metrics is not None and r3.metrics.cache_misses == 1


def test_real_subprocess_interruption_and_recovery(tmp_path: Path) -> None:
    ws_dir = tmp_path / "ws_crash"
    Workspace.init(ws_dir).close()

    # Spawn a real subprocess that commits node 'q' + checkpoint and crashes via os._exit(1)
    crash_script = f"""
import os
from pathlib import Path
from ewe import WorkflowBuilder, WorkflowEngine, Workspace
from ewe.runtime.engine import execute_plan

b = WorkflowBuilder("crash_wf", "Crash Workflow")
b.add_node("q", "aero.dynamic_pressure")
b.bind_literal("q", "density", 1.225)
b.bind_literal("q", "velocity", 100.0)
b.add_node("lift", "aero.lift_force")
b.connect("q", "dynamic_pressure", "lift", "dynamic_pressure")
b.bind_literal("lift", "reference_area", 20.0)
b.bind_literal("lift", "lift_coefficient", 0.5)
b.declare_output("lift", "lift", "lift_force")
wf = b.build()

ws = Workspace.open(Path(r"{ws_dir}"))
eng = WorkflowEngine(workspace=ws)
plan = eng.plan(wf)
from ewe.storage.run_persistence import RunPersistenceCoordinator
RunPersistenceCoordinator(ws).register_workflow_revision(wf, plan.semantic_digest)

def _crash_after_q(nid: str) -> None:
    if nid == "q":
        os._exit(1)

execute_plan(plan, workspace=ws, on_node_committed=_crash_after_q)
"""
    proc = subprocess.run([sys.executable, "-c", crash_script], check=False)
    assert proc.returncode != 0

    # Clean stale writer lock from crashed subprocess to reopen workspace
    (ws_dir / ".writer.lock").unlink(missing_ok=True)

    with Workspace.open(ws_dir) as ws:
        interrupted = inspect_interrupted_runs(ws)
        assert len(interrupted) == 1
        old_run_id = interrupted[0]["run_id"]
        assert interrupted[0]["checkpoint_valid"] is True
        assert interrupted[0]["completed_nodes"] == ["q"]

        eng = WorkflowEngine(workspace=ws)
        recovered = recover_run(ws, old_run_id, eng.registry)
        assert recovered.state == WorkflowState.SUCCEEDED
        assert math.isclose(recovered.outputs["lift"], 61250.0, rel_tol=1e-12)

        # Original interrupted run preserved as FAILED
        old_row = eng.list_runs(state="FAILED")
        assert any(r["run_id"] == old_run_id for r in old_row)

        # Provenance & bundle round-trip
        lineage = eng.provenance_lineage(recovered.run_id)
        assert lineage["recovered_from_run_id"] == old_run_id

        bundle_zip = tmp_path / "recovered.zip"
        eng.export_bundle(recovered.run_id, bundle_zip)
        with Workspace.init(tmp_path / "ws_imp") as ws_imp:
            imp = WorkflowEngine(workspace=ws_imp).import_bundle(bundle_zip)
            assert imp["imported"] is True
            assert math.isclose(imp["outputs"]["lift"], 61250.0, rel_tol=1e-12)


def test_experiment_resumption_and_gc_and_cli(tmp_path: Path) -> None:
    ws_dir = tmp_path / "ws_exp"
    b = WorkflowBuilder("exp_res_wf", "Exp Resume")
    b.declare_input("v", PortType.FLOAT)
    b.add_node("q", "aero.dynamic_pressure")
    b.bind_literal("q", "density", 1.225)
    b.bind_workflow_input("q", "velocity", "v")
    b.declare_output("q", "q", "dynamic_pressure")
    exp = ExperimentDefinition(
        experiment_id="exp_p4_res",
        name="Exp P4",
        workflow=b.build(),
        parameters=(ValuesParameter(name="v", values=(50.0, 100.0, 150.0)),),
    )

    class _AbortAfterTwo(RuntimeError):
        pass

    with Workspace.init(ws_dir) as ws:
        eng = WorkflowEngine(workspace=ws)
        with pytest.raises(_AbortAfterTwo):
            run_persisted_experiment(
                ws,
                exp,
                eng.registry,
                on_case_committed=lambda idx, _c: (
                    (_ for _ in ()).throw(_AbortAfterTwo()) if idx == 1 else None
                ),
            )

        resumed = resume_persisted_experiment(ws, exp.experiment_id, eng.registry)
        assert resumed.total_cases == 3
        assert resumed.succeeded_cases == 3
        assert math.isclose(resumed.cases[1].outputs["q"], 6125.0, rel_tol=1e-12)

        # Conservative GC preserves referenced artifacts, removes unreferenced
        ws.store.put_bytes(b'{"orphan": true}')
        gc_dry = eng.garbage_collect(dry_run=True)
        assert gc_dry["unreferenced_artifact_count"] == 1
        assert gc_dry["deleted_artifacts"] == 0
        gc_real = eng.garbage_collect(dry_run=False, confirm=True)
        assert gc_real["deleted_artifacts"] == 1
        assert ws.verify_integrity()["healthy"] is True

    # CLI checks
    assert cli_main(["workspace", "info", str(ws_dir)]) == 0
    assert cli_main(["workspace", "verify", str(ws_dir)]) == 0
    assert cli_main(["runs", "list", "--workspace", str(ws_dir)]) == 0
    assert cli_main(["artifacts", "list", "--workspace", str(ws_dir)]) == 0
    assert cli_main(["experiments", "list", "--workspace", str(ws_dir)]) == 0
    assert cli_main(["storage", "info", "--workspace", str(ws_dir)]) == 0
    assert cli_main(["storage", "gc", "--workspace", str(ws_dir), "--dry-run"]) == 0
    # Verify JSON comparison insufficient context on unit mismatch
    cmp = WorkflowEngine().compare_results(
        {"p": 100.0}, {"p": 100.0}, baseline_units={"p": "Pa"}, modified_units={"p": "kPa"}
    )
    assert cmp["comparisons"]["p"]["status"] == "INSUFFICIENT_CONTEXT"
    _ = json.dumps(cmp)
