"""Phase 04 scientific persistence examples (Examples A-F)."""

from __future__ import annotations

import tempfile
from pathlib import Path

from ewe import (
    CachePolicy,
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
from ewe.experiments.persistence import resume_persisted_experiment, run_persisted_experiment
from ewe.runtime.recovery import recover_run


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        ws_path = Path(tmp) / "ws"
        ws_b_path = Path(tmp) / "ws_import"

        # Example A: Durable aerodynamic workflow
        b_aero = WorkflowBuilder("aero_durable", "Durable Aero")
        b_aero.add_node("q", "aero.dynamic_pressure")
        b_aero.bind_literal("q", "density", 1.225)
        b_aero.bind_literal("q", "velocity", 100.0)
        b_aero.add_node("lift", "aero.lift_force")
        b_aero.connect("q", "dynamic_pressure", "lift", "dynamic_pressure")
        b_aero.bind_literal("lift", "reference_area", 20.0)
        b_aero.bind_literal("lift", "lift_coefficient", 0.5)
        b_aero.declare_output("lift_force_n", "lift", "lift_force")
        wf_aero = b_aero.build()

        with Workspace.init(ws_path) as ws:
            eng = WorkflowEngine(workspace=ws)
            pol = ExecutionPolicy(
                mode=ExecutionMode.SEQUENTIAL, cache_policy=CachePolicy.READ_WRITE
            )
            r1 = eng.run(wf_aero, policy=pol)
            assert r1.state == WorkflowState.SUCCEEDED
            print(f"Example A: persisted run {r1.run_id} -> {r1.outputs}")

            # Example B: Durable cache reuse in a fresh WorkflowEngine
            eng2 = WorkflowEngine(workspace=ws)
            r2 = eng2.run(wf_aero, policy=pol)
            assert r2.metrics is not None and r2.metrics.cache_hits >= 1
            print(f"Example B: persistent cache hits={r2.metrics.cache_hits}")

            # Example E: Workflow revision comparison
            b_aero2 = WorkflowBuilder("aero_durable", "Durable Aero v2", revision=2)
            b_aero2.add_node("q", "aero.dynamic_pressure")
            b_aero2.bind_literal("q", "density", 1.225)
            b_aero2.bind_literal("q", "velocity", 120.0)
            b_aero2.add_node("lift", "aero.lift_force")
            b_aero2.connect("q", "dynamic_pressure", "lift", "dynamic_pressure")
            b_aero2.bind_literal("lift", "reference_area", 20.0)
            b_aero2.bind_literal("lift", "lift_coefficient", 0.5)
            b_aero2.declare_output("lift_force_n", "lift", "lift_force")
            wf_aero2 = b_aero2.build()
            r_v2 = eng.run(wf_aero2)
            diff = eng.diff_workflows(wf_aero, wf_aero2)
            cmp = eng.compare_results(r1.outputs, r_v2.outputs)
            print(f"Example E: diff semantic_changed={diff['semantic_digest_changed']}, cmp={cmp}")

            # Example F: Portable bundle export & import into separate workspace
            bundle_zip = Path(tmp) / "aero_bundle.zip"
            eng.export_bundle(r1.run_id, bundle_zip)
            with Workspace.init(ws_b_path) as ws_b:
                eng_b = WorkflowEngine(workspace=ws_b)
                imp = eng_b.import_bundle(bundle_zip)
                assert imp["imported"] is True
                print(f"Example F: imported bundle artifacts={imp['imported_artifacts']}")

            # Example D: Resumable velocity sweep
            b_vel = WorkflowBuilder("vel_pt", "Velocity Point")
            b_vel.declare_input("velocity", PortType.FLOAT)
            b_vel.add_node("q", "aero.dynamic_pressure")
            b_vel.bind_literal("q", "density", 1.225)
            b_vel.bind_workflow_input("q", "velocity", "velocity")
            b_vel.declare_output("q", "q", "dynamic_pressure")
            exp = ExperimentDefinition(
                experiment_id="exp_vel_resume",
                name="Resumable Velocity Sweep",
                workflow=b_vel.build(),
                parameters=(ValuesParameter(name="velocity", values=(50.0, 75.0, 100.0)),),
            )
            res_exp = run_persisted_experiment(ws, exp, eng.registry)
            res_resumed = resume_persisted_experiment(ws, exp.experiment_id, eng.registry)
            assert res_resumed.succeeded_cases == res_exp.succeeded_cases == 3
            print(f"Example D: persisted & resumed {res_resumed.succeeded_cases} cases")

        with Workspace.open(ws_path, mode=WorkspaceAccessMode.READ_ONLY) as ws_ro:
            integrity = ws_ro.verify_integrity()
            assert integrity["healthy"] is True
            print(f"Workspace integrity verified: healthy={integrity['healthy']}")


if __name__ == "__main__":
    _ = recover_run  # imported for reference
    main()
