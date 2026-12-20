"""Integration tests for parameter sweeps, experiments, sensitivity, and CLI."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from ewe import (
    CancellationToken,
    DesignConstraintSpec,
    ExecutionMode,
    ExecutionPolicy,
    ExperimentDefinition,
    LinearRangeParameter,
    LogRangeParameter,
    ObjectiveSpec,
    PortType,
    ResourceLimitError,
    SensitivityStudySpec,
    SweepCombinationMode,
    ValuesParameter,
    WorkflowBuilder,
    WorkflowEngine,
    WorkflowState,
)
from ewe.cli.main import main as cli_main


def test_cartesian_paired_log_sweeps_and_bounds() -> None:
    b = WorkflowBuilder("xy", "XY")
    b.declare_input("x", PortType.FLOAT)
    b.declare_input("y", PortType.FLOAT)
    b.add_node("mul", "math.multiply")
    b.bind_workflow_input("mul", "a", "x")
    b.bind_workflow_input("mul", "b", "y")
    b.declare_output("prod", "mul", "result")
    wf = b.build()

    engine = WorkflowEngine()
    exp_cart = ExperimentDefinition(
        experiment_id="exp_cart",
        name="Cartesian",
        workflow=wf,
        parameters=(
            LinearRangeParameter(name="x", start=1.0, stop=3.0, count=3),
            LogRangeParameter(name="y", start=1.0, stop=100.0, count=3),
        ),
        combination_mode=SweepCombinationMode.CARTESIAN,
    )
    res = engine.run_experiment(
        exp_cart,
        policy=ExecutionPolicy(mode=ExecutionMode.THREAD, max_concurrent_nodes=3),
    )
    assert res.total_cases == 9
    assert res.succeeded_cases == 9
    assert [c.case_index for c in res.cases] == list(range(9))

    exp_too_big = ExperimentDefinition(
        experiment_id="exp_big",
        name="Too Big",
        workflow=wf,
        parameters=(
            LinearRangeParameter(name="x", start=1.0, stop=10.0, count=10),
            LinearRangeParameter(name="y", start=1.0, stop=10.0, count=10),
        ),
        max_cases=50,
    )
    with pytest.raises(ResourceLimitError):
        engine.validate_experiment(exp_too_big)


def test_design_space_constraints_cancellation_and_sensitivity() -> None:
    b = WorkflowBuilder("aero_exp", "Aero Exp")
    b.declare_input("velocity", PortType.FLOAT)
    b.add_node("q", "aero.dynamic_pressure")
    b.bind_literal("q", "density", 1.225)
    b.bind_workflow_input("q", "velocity", "velocity")
    b.declare_output("q", "q", "dynamic_pressure")
    wf = b.build()

    engine = WorkflowEngine()
    exp = ExperimentDefinition(
        experiment_id="exp_q",
        name="Q Sweep",
        workflow=wf,
        parameters=(ValuesParameter(name="velocity", values=(50.0, 100.0, 150.0)),),
        objective=ObjectiveSpec(output_name="q", direction="maximize"),
        constraints=(DesignConstraintSpec(output_name="q", operator="le", threshold=7000.0),),
    )
    res = engine.run_experiment(exp)
    assert res.best_observed_case is not None
    assert res.best_observed_case.parameters["velocity"] == 100.0
    assert math.isclose(res.best_observed_case.outputs["q"], 6125.0, rel_tol=1e-12)

    # Local sensitivity of q = 0.5 * 1.225 * V^2 at V=100 -> dq/dV = 1.225 * 100 = 122.5
    sens = engine.run_local_sensitivity(
        SensitivityStudySpec(
            workflow=wf,
            base_inputs={"velocity": 100.0},
            parameter_name="velocity",
            perturbation_delta=0.01,
            output_name="q",
            method="central",
        )
    )
    assert math.isclose(sens["local_sensitivity"], 122.5, rel_tol=1e-6)

    # Experiment cancellation
    tok = CancellationToken()
    tok.cancel("Cancelled before start")
    res_can = engine.run_experiment(exp, cancellation_token=tok)
    assert res_can.cancelled_cases == 3
    assert all(c.state == WorkflowState.CANCELLED for c in res_can.cases)


def test_cli_phase3_commands() -> None:
    exp_path = (
        Path(__file__).resolve().parents[2]
        / "examples"
        / "experiments"
        / "experiment_a_velocity_sweep.json"
    )
    assert cli_main(["experiment", "validate", str(exp_path)]) == 0
    assert cli_main(["experiment", "run", str(exp_path), "--mode", "thread", "--workers", "2"]) == 0
    assert cli_main(["cache", "info"]) == 0
    assert cli_main(["cache", "clear"]) == 0
    assert cli_main(["operations", "verify"]) == 0
