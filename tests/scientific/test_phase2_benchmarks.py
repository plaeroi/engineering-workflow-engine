"""Independent analytical reference benchmarks and property-based tests for Phase 02."""

from __future__ import annotations

import math

from hypothesis import given, settings
from hypothesis import strategies as st

from ewe import WorkflowBuilder, WorkflowEngine, WorkflowState


def _run_single(
    op_id: str, inputs: dict[str, object], config: dict[str, object] | None = None
) -> dict[str, object]:
    builder = WorkflowBuilder(f"bench_{op_id}", op_id)
    builder.add_node("op", op_id, config=config or {})
    for port_name, val in inputs.items():
        builder.bind_literal("op", port_name, val)
    engine = WorkflowEngine()
    spec = engine.registry.get(op_id, "1.0.0").spec
    for out_port in spec.outputs:
        builder.declare_output(out_port.name, "op", out_port.name)
    res = engine.run(builder.build())
    assert res.state == WorkflowState.SUCCEEDED, f"{op_id} failed: {res.diagnostics}"
    return res.outputs


def test_isa_sea_level_reference() -> None:
    out = _run_single("aero.standard_atmosphere", {"altitude_m": 0.0})
    assert math.isclose(float(out["temperature_k"]), 288.15, abs_tol=1e-12)
    assert math.isclose(float(out["pressure_pa"]), 101325.0, abs_tol=1e-9)
    # rho = P / (R * T) = 101325 / (287.05287 * 288.15)
    expected_rho = 101325.0 / (287.05287 * 288.15)
    expected_a = math.sqrt(1.4 * 287.05287 * 288.15)
    assert math.isclose(float(out["density_kg_m3"]), expected_rho, rel_tol=1e-12)
    assert math.isclose(float(out["speed_of_sound_m_s"]), expected_a, rel_tol=1e-12)

    # Reject out-of-range altitude
    res_bad = WorkflowEngine().run(
        WorkflowBuilder("isa_bad", "Bad ISA")
        .add_node("isa", "aero.standard_atmosphere")
        .bind_literal("isa", "altitude_m", 60000.0)
        .build()
    )
    assert res_bad.state == WorkflowState.FAILED


def test_matrix_diagonal_2_5_reference() -> None:
    mat = {"rows": [[2.0, 0.0], [0.0, 5.0]]}
    det_out = _run_single("math.matrix_determinant", {"matrix": mat})
    assert math.isclose(float(det_out["determinant"]), 10.0, rel_tol=1e-12)

    eig_out = _run_single("math.eigenvalues", {"matrix": mat})
    eigs = eig_out["eigenvalues"]
    assert isinstance(eigs, dict)
    assert eigs["is_real"] is True
    assert sorted(eigs["real"]) == [2.0, 5.0]

    cond_out = _run_single("math.condition_number", {"matrix": mat}, {"p": "2"})
    assert math.isclose(float(cond_out["condition_number"]), 2.5, rel_tol=1e-12)


def test_integration_x_squared_over_0_1_reference() -> None:
    # Analytical integral of x^2 on [0, 1] = 1/3
    n = 101
    x = [i / (n - 1) for i in range(n)]
    y = [xi * xi for xi in x]
    trap_out = _run_single("num.trapezoidal_integral", {"x": x, "y": y})
    simp_out = _run_single("num.simpson_integral", {"x": x, "y": y})
    assert math.isclose(float(trap_out["integral"]), 1.0 / 3.0, abs_tol=1e-4)
    assert math.isclose(float(simp_out["integral"]), 1.0 / 3.0, abs_tol=1e-12)


def test_statistics_1_2_3_4_5_reference() -> None:
    vals = [1.0, 2.0, 3.0, 4.0, 5.0]
    out = _run_single("stats.summary", {"values": vals})
    s = out["summary"]
    assert isinstance(s, dict)
    assert math.isclose(float(s["mean"]), 3.0, rel_tol=1e-12)
    assert math.isclose(float(s["population_variance"]), 2.0, rel_tol=1e-12)
    assert math.isclose(float(s["sample_variance"]), 2.5, rel_tol=1e-12)


def test_thermal_conduction_800w_reference() -> None:
    out = _run_single(
        "thermo.fourier_conduction",
        {
            "thermal_conductivity": 10.0,
            "area": 2.0,
            "thickness": 0.5,
            "delta_t_k": 20.0,
        },
    )
    assert math.isclose(float(out["heat_rate_w"]), 800.0, rel_tol=1e-12)


def test_laminar_pipe_flow_re_1000_reference() -> None:
    out = _run_single("fluid.laminar_friction_factor", {"reynolds_number": 1000.0})
    assert math.isclose(float(out["darcy_friction_factor"]), 0.064, rel_tol=1e-12)
    assert math.isclose(float(out["fanning_friction_factor"]), 0.016, rel_tol=1e-12)

    # Re > 2300 rejected for laminar model
    res_turb = WorkflowEngine().run(
        WorkflowBuilder("turb", "Turb")
        .add_node("f", "fluid.laminar_friction_factor")
        .bind_literal("f", "reynolds_number", 3000.0)
        .build()
    )
    assert res_turb.state == WorkflowState.FAILED


def test_second_order_convergence_reference() -> None:
    # Exact = 1.0; error = 0.01 * h^2 with h = [1, 2, 4] -> f = [1.01, 1.04, 1.16]
    out = _run_single(
        "verify.convergence_order",
        {
            "f_fine": 1.01,
            "f_medium": 1.04,
            "f_coarse": 1.16,
            "refinement_ratio": 2.0,
        },
    )
    assert math.isclose(float(out["observed_order"]), 2.0, rel_tol=1e-12)
    assert math.isclose(float(out["richardson_extrapolated"]), 1.0, abs_tol=1e-12)
    assert out["behavior"] == "monotonic_convergent"


def test_compressible_uncertainty_and_data_ops() -> None:
    # Isentropic M=0 -> ratios = 1.0
    iso0 = _run_single("aero.isentropic_ratios", {"mach": 0.0, "gamma": 1.4})
    assert iso0["t0_over_t"] == 1.0
    assert iso0["p0_over_p"] == 1.0

    # Covariance-aware linear propagation: c=[1, 1], Sigma=[[3, 0], [0, 4]] -> var=7
    unc = _run_single(
        "uncertainty.linear_propagation",
        {"sensitivities": [1.0, 1.0], "covariance_matrix": {"rows": [[3.0, 0.0], [0.0, 4.0]]}},
    )
    assert math.isclose(float(unc["combined_variance"]), 7.0, rel_tol=1e-12)

    # Coordinate alignment
    aligned = _run_single(
        "data.coordinate_align",
        {
            "x_a": [1.0, 2.0, 3.0],
            "y_a": [10.0, 20.0, 30.0],
            "x_b": [2.0, 3.0, 4.0],
            "y_b": [200.0, 300.0, 400.0],
        },
    )
    assert aligned["x_common"] == [2.0, 3.0]
    assert aligned["y_a_aligned"] == [20.0, 30.0]
    assert aligned["y_b_aligned"] == [200.0, 300.0]


@settings(max_examples=25, deadline=None)
@given(
    a=st.lists(
        st.floats(min_value=-100.0, max_value=100.0, allow_nan=False, allow_infinity=False),
        min_size=3,
        max_size=3,
    ),
    b=st.lists(
        st.floats(min_value=-100.0, max_value=100.0, allow_nan=False, allow_infinity=False),
        min_size=3,
        max_size=3,
    ),
)
def test_hypothesis_vector_dot_symmetry_and_norm_nonnegativity(
    a: list[float], b: list[float]
) -> None:
    d1 = _run_single("math.vector_dot", {"a": a, "b": b})["result"]
    d2 = _run_single("math.vector_dot", {"a": b, "b": a})["result"]
    assert math.isclose(float(d1), float(d2), rel_tol=1e-12, abs_tol=1e-12)  # type: ignore[arg-type]
    mag = _run_single("math.vector_magnitude", {"v": a})["magnitude"]
    assert float(mag) >= 0.0  # type: ignore[arg-type]


@settings(max_examples=15, deadline=None)
@given(
    rows=st.lists(
        st.lists(
            st.floats(min_value=-50.0, max_value=50.0, allow_nan=False, allow_infinity=False),
            min_size=2,
            max_size=2,
        ),
        min_size=2,
        max_size=2,
    )
)
def test_hypothesis_matrix_transpose_involution(rows: list[list[float]]) -> None:
    mat = {"rows": rows}
    t1 = _run_single("math.matrix_transpose", {"matrix": mat})["result"]
    t2 = _run_single("math.matrix_transpose", {"matrix": t1})["result"]
    assert t2 == mat
