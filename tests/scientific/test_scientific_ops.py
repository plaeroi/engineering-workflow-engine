"""Scientific verification tests against independent analytical reference cases."""

from __future__ import annotations

import math

from hypothesis import given
from hypothesis import strategies as st

from ewe import PortType, WorkflowBuilder, WorkflowEngine, WorkflowState


def test_aerospace_analytical_reference_cases() -> None:
    # Independent analytical references:
    # rho = 1.225 kg/m^3, V = 100 m/s, S = 20 m^2, CL = 0.5, CD = 0.03
    # q = 0.5 * 1.225 * 100^2 = 6125 Pa
    # L = 6125 * 20 * 0.5 = 61250 N
    # D = 6125 * 20 * 0.03 = 3675 N
    builder = WorkflowBuilder("aero_ref", "Aero Reference")
    builder.declare_input("density", PortType.FLOAT)
    builder.declare_input("velocity", PortType.FLOAT)
    builder.add_node("q", "aero.dynamic_pressure")
    builder.bind_workflow_input("q", "density", "density")
    builder.bind_workflow_input("q", "velocity", "velocity")

    builder.add_node("lift", "aero.lift_force")
    builder.connect("q", "dynamic_pressure", "lift", "dynamic_pressure")
    builder.bind_literal("lift", "reference_area", 20.0)
    builder.bind_literal("lift", "lift_coefficient", 0.5)

    builder.add_node("drag", "aero.drag_force")
    builder.connect("q", "dynamic_pressure", "drag", "dynamic_pressure")
    builder.bind_literal("drag", "reference_area", 20.0)
    builder.bind_literal("drag", "drag_coefficient", 0.03)

    builder.declare_output("q", "q", "dynamic_pressure")
    builder.declare_output("lift", "lift", "lift_force")
    builder.declare_output("drag", "drag", "drag_force")

    engine = WorkflowEngine()
    res = engine.run(builder.build(), inputs={"density": 1.225, "velocity": 100.0})
    assert res.state == WorkflowState.SUCCEEDED
    assert math.isclose(res.outputs["q"], 6125.0, rel_tol=1e-12)
    assert math.isclose(res.outputs["lift"], 61250.0, rel_tol=1e-12)
    assert math.isclose(res.outputs["drag"], 3675.0, rel_tol=1e-12)


def test_reynolds_number_analytical_reference() -> None:
    rho = 1.225
    vel = 100.0
    length = 1.0
    mu = 1.7894e-5
    expected_re = (rho * abs(vel) * length) / mu

    builder = WorkflowBuilder("re_ref", "Reynolds Reference")
    builder.add_node("re", "fluid.reynolds_number")
    builder.bind_literal("re", "density", rho)
    builder.bind_literal("re", "velocity", vel)
    builder.bind_literal("re", "characteristic_length", length)
    builder.bind_literal("re", "dynamic_viscosity", mu)
    builder.declare_output("re", "re", "reynolds_number")

    res = WorkflowEngine().run(builder.build())
    assert res.state == WorkflowState.SUCCEEDED
    assert math.isclose(res.outputs["re"], expected_re, rel_tol=1e-12)


def test_physical_domain_validation_and_signed_cl() -> None:
    engine = WorkflowEngine()

    # Negative density rejected
    b_neg_rho = WorkflowBuilder("neg_rho", "Neg Rho")
    b_neg_rho.add_node("q", "aero.dynamic_pressure")
    b_neg_rho.bind_literal("q", "density", -0.1)
    b_neg_rho.bind_literal("q", "velocity", 50.0)
    assert engine.run(b_neg_rho.build()).state == WorkflowState.FAILED

    # Negative lift coefficient allowed (e.g., inverted flight / negative camber)
    b_neg_cl = WorkflowBuilder("neg_cl", "Neg CL")
    b_neg_cl.add_node("lift", "aero.lift_force")
    b_neg_cl.bind_literal("lift", "dynamic_pressure", 1000.0)
    b_neg_cl.bind_literal("lift", "reference_area", 2.0)
    b_neg_cl.bind_literal("lift", "lift_coefficient", -0.25)
    b_neg_cl.declare_output("lift", "lift", "lift_force")
    res_cl = engine.run(b_neg_cl.build())
    assert res_cl.state == WorkflowState.SUCCEEDED
    assert math.isclose(res_cl.outputs["lift"], -500.0, rel_tol=1e-12)

    # Negative drag coefficient rejected
    b_neg_cd = WorkflowBuilder("neg_cd", "Neg CD")
    b_neg_cd.add_node("drag", "aero.drag_force")
    b_neg_cd.bind_literal("drag", "dynamic_pressure", 1000.0)
    b_neg_cd.bind_literal("drag", "reference_area", 2.0)
    b_neg_cd.bind_literal("drag", "drag_coefficient", -0.01)
    assert engine.run(b_neg_cd.build()).state == WorkflowState.FAILED

    # Zero viscosity rejected
    b_zero_mu = WorkflowBuilder("zero_mu", "Zero Mu")
    b_zero_mu.add_node("re", "fluid.reynolds_number")
    b_zero_mu.bind_literal("re", "density", 1.225)
    b_zero_mu.bind_literal("re", "velocity", 10.0)
    b_zero_mu.bind_literal("re", "characteristic_length", 1.0)
    b_zero_mu.bind_literal("re", "dynamic_viscosity", 0.0)
    assert engine.run(b_zero_mu.build()).state == WorkflowState.FAILED


def test_math_rms_and_min_max_and_sum() -> None:
    builder = WorkflowBuilder("math_stats", "Math Stats")
    builder.add_node("arr", "core.constant_array", config={"values": [3.0, 4.0]})
    builder.add_node("rms", "math.rms")
    builder.add_node("mm", "math.min_max")
    builder.add_node("sm", "math.sum")
    builder.connect("arr", "values", "rms", "values")
    builder.connect("arr", "values", "mm", "values")
    builder.connect("arr", "values", "sm", "values")
    builder.declare_output("rms", "rms", "rms")
    builder.declare_output("min", "mm", "min")
    builder.declare_output("max", "mm", "max")
    builder.declare_output("sum", "sm", "sum")

    res = WorkflowEngine().run(builder.build())
    assert res.state == WorkflowState.SUCCEEDED
    expected_rms = math.sqrt((9.0 + 16.0) / 2.0)
    assert math.isclose(res.outputs["rms"], expected_rms, rel_tol=1e-12)
    assert res.outputs["min"] == 3.0
    assert res.outputs["max"] == 4.0
    assert res.outputs["sum"] == 7.0


@given(
    rho=st.floats(min_value=0.0, max_value=1e4, allow_nan=False, allow_infinity=False),
    vel=st.floats(min_value=-1e4, max_value=1e4, allow_nan=False, allow_infinity=False),
)
def test_hypothesis_dynamic_pressure_nonnegative(rho: float, vel: float) -> None:
    builder = WorkflowBuilder("hyp_q", "Hyp Q")
    builder.add_node("q", "aero.dynamic_pressure")
    builder.bind_literal("q", "density", rho)
    builder.bind_literal("q", "velocity", vel)
    builder.declare_output("q", "q", "dynamic_pressure")
    res = WorkflowEngine().run(builder.build())
    assert res.state == WorkflowState.SUCCEEDED
    assert res.outputs["q"] >= 0.0
