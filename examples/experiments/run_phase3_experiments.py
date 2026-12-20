"""Run all Phase 03 scientific experiment templates (A-F)."""

from __future__ import annotations

import math
from pathlib import Path

from ewe import (
    ExecutionMode,
    ExecutionPolicy,
    ExperimentDefinition,
    FailurePolicy,
    LinearRangeParameter,
    NodeState,
    PortType,
    ValuesParameter,
    WorkflowBuilder,
    WorkflowEngine,
    WorkflowState,
)


def main() -> None:
    exp_dir = Path(__file__).resolve().parent
    engine = WorkflowEngine()
    thread_policy = ExecutionPolicy(mode=ExecutionMode.THREAD, max_concurrent_nodes=4)

    # Template A: Aircraft velocity sweep
    exp_a = ExperimentDefinition.model_validate_json(
        (exp_dir / "experiment_a_velocity_sweep.json").read_text(encoding="utf-8")
    )
    res_a = engine.run_experiment(exp_a, policy=thread_policy)
    assert res_a.succeeded_cases == 5
    case_100 = next(c for c in res_a.cases if c.parameters["velocity"] == 100.0)
    assert math.isclose(case_100.outputs["dynamic_pressure_pa"], 6125.0, rel_tol=1e-12)
    assert math.isclose(case_100.outputs["lift_force_n"], 61250.0, rel_tol=1e-12)
    assert math.isclose(case_100.outputs["drag_force_n"], 3675.0, rel_tol=1e-12)
    print(
        f"Template A: {res_a.succeeded_cases}/{res_a.total_cases} succeeded (V=100 -> L={case_100.outputs['lift_force_n']} N)"
    )

    # Template B: Atmospheric altitude sweep
    b_alt = WorkflowBuilder("alt_sweep_wf", "Altitude Sweep")
    b_alt.declare_input("altitude_m", PortType.FLOAT, unit_hint="m")
    b_alt.add_node("isa", "aero.standard_atmosphere")
    b_alt.bind_workflow_input("isa", "altitude_m", "altitude_m")
    b_alt.add_node("mach", "aero.mach_number")
    b_alt.bind_literal("mach", "velocity", 250.0)
    b_alt.connect("isa", "speed_of_sound_m_s", "mach", "speed_of_sound")
    b_alt.declare_output("temperature_k", "isa", "temperature_k")
    b_alt.declare_output("pressure_pa", "isa", "pressure_pa")
    b_alt.declare_output("density_kg_m3", "isa", "density_kg_m3")
    b_alt.declare_output("speed_of_sound_m_s", "isa", "speed_of_sound_m_s")
    b_alt.declare_output("mach", "mach", "mach")
    exp_b = ExperimentDefinition(
        experiment_id="exp_b_altitude_sweep",
        name="Template B - Atmospheric Altitude Sweep",
        workflow=b_alt.build(),
        parameters=(LinearRangeParameter(name="altitude_m", start=0.0, stop=20000.0, count=5),),
    )
    res_b = engine.run_experiment(exp_b, policy=thread_policy)
    assert res_b.succeeded_cases == 5
    print(f"Template B: {res_b.succeeded_cases}/{res_b.total_cases} succeeded")

    # Template C: Drag polar design-space exploration
    exp_c = ExperimentDefinition.model_validate_json(
        (exp_dir / "experiment_c_drag_polar_design.json").read_text(encoding="utf-8")
    )
    res_c = engine.run_experiment(exp_c, policy=thread_policy)
    assert res_c.best_observed_case is not None
    print(
        f"Template C: best sampled CL={res_c.best_observed_case.parameters['lift_coefficient']:.2f} "
        f"-> L/D={res_c.best_observed_case.outputs['lift_to_drag']:.4f} "
        f"(analytical max L/D = {1.0 / (2.0 * math.sqrt(0.02 * 0.045)):.4f})"
    )

    # Template D: Thermal design experiment
    exp_d = ExperimentDefinition.model_validate_json(
        (exp_dir / "experiment_d_thermal_design.json").read_text(encoding="utf-8")
    )
    res_d = engine.run_experiment(exp_d, policy=thread_policy)
    assert res_d.succeeded_cases == 8
    print(f"Template D: {res_d.succeeded_cases}/{res_d.total_cases} succeeded")

    # Template E: Numerical convergence experiment
    b_conv = WorkflowBuilder("conv_exp_wf", "Convergence Sweep")
    b_conv.declare_input("refinement_ratio", PortType.FLOAT)
    b_conv.add_node("conv", "verify.convergence_order")
    b_conv.bind_literal("conv", "f_fine", 1.01)
    b_conv.bind_literal("conv", "f_medium", 1.04)
    b_conv.bind_literal("conv", "f_coarse", 1.16)
    b_conv.bind_workflow_input("conv", "refinement_ratio", "refinement_ratio")
    b_conv.declare_output("observed_order", "conv", "observed_order")
    exp_e = ExperimentDefinition(
        experiment_id="exp_e_convergence",
        name="Template E - Numerical Convergence Experiment",
        workflow=b_conv.build(),
        parameters=(ValuesParameter(name="refinement_ratio", values=(2.0,)),),
    )
    res_e = engine.run_experiment(exp_e)
    assert math.isclose(res_e.cases[0].outputs["observed_order"], 2.0, rel_tol=1e-12)
    print(f"Template E: observed_order={res_e.cases[0].outputs['observed_order']}")

    # Template F: Runtime failure demonstration (sequential & parallel continue_independent)
    b_fail = WorkflowBuilder("fail_demo", "Runtime Failure Demo")
    b_fail.add_node("ind_ok", "core.constant_scalar", config={"value": 42.0})
    b_fail.add_node("bad_div", "math.divide")
    b_fail.bind_literal("bad_div", "numerator", 10.0)
    b_fail.bind_literal("bad_div", "denominator", 0.0)
    b_fail.add_node("dep_skip", "math.linear_transform", config={"scale": 2.0, "offset": 0.0})
    b_fail.connect("bad_div", "result", "dep_skip", "x")
    b_fail.declare_output("ok_val", "ind_ok", "value")
    wf_fail = b_fail.build()

    for mode in (ExecutionMode.SEQUENTIAL, ExecutionMode.THREAD):
        pol = ExecutionPolicy(mode=mode, failure_policy=FailurePolicy.CONTINUE_INDEPENDENT)
        r_f = engine.run(wf_fail, policy=pol)
        assert r_f.state == WorkflowState.FAILED
        assert r_f.node_results["ind_ok"].state == NodeState.SUCCEEDED
        assert r_f.node_results["bad_div"].state == NodeState.FAILED
        assert r_f.node_results["dep_skip"].state == NodeState.SKIPPED
    print("Template F: sequential and parallel continue_independent verified")


if __name__ == "__main__":
    main()
