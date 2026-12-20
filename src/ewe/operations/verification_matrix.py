"""Systematic verification matrix covering every registered built-in operation."""

from __future__ import annotations

import math
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from ewe.operations._helpers import has_optional_dependency
from ewe.operations.builtin import create_default_registry
from ewe.registry.registry import OperationRegistry
from ewe.runtime.states import WorkflowState
from ewe.sdk import WorkflowBuilder, WorkflowEngine


class OperationVerificationCase(BaseModel):
    """Analytical reference case for a single registered operation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    operation_id: str
    config: dict[str, Any] = Field(default_factory=dict)
    valid_inputs: dict[str, Any] = Field(default_factory=dict)
    expected_outputs: dict[str, Any] = Field(default_factory=dict)
    rel_tol: float = 1e-9
    abs_tol: float = 1e-9
    invalid_inputs: dict[str, Any] | None = None
    invalid_config: dict[str, Any] | None = None
    reference_note: str = "Analytical reference"


class OperationVerificationEntry(BaseModel):
    """Verification outcome for one registered operation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    operation_id: str
    version: str
    category: str
    required_dependencies: tuple[str, ...]
    determinism: str
    backends_supported: tuple[str, ...]
    tolerance: str
    verified_valid_case: bool
    verified_invalid_case: bool | None
    status: str
    notes: str = ""


class VerificationMatrixReport(BaseModel):
    """Complete verification matrix summary across the operation registry."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    total_operations: int
    verified_count: int
    skipped_missing_dep_count: int
    failed_count: int
    untested_count: int
    entries: tuple[OperationVerificationEntry, ...]


def _approx_equal(actual: Any, expected: Any, rel_tol: float, abs_tol: float) -> bool:
    if isinstance(expected, bool):
        return isinstance(actual, bool) and actual == expected
    if isinstance(expected, int) and not isinstance(actual, bool) and isinstance(actual, int):
        return actual == expected
    if (
        isinstance(expected, int | float)
        and not isinstance(actual, bool)
        and isinstance(actual, int | float)
    ):
        return math.isclose(float(actual), float(expected), rel_tol=rel_tol, abs_tol=abs_tol)
    if isinstance(expected, list) and isinstance(actual, list) and len(expected) == len(actual):
        return all(
            _approx_equal(a, e, rel_tol, abs_tol) for a, e in zip(actual, expected, strict=True)
        )
    if isinstance(expected, dict) and isinstance(actual, dict):
        return all(
            k in actual and _approx_equal(actual[k], v, rel_tol, abs_tol)
            for k, v in expected.items()
        )
    return bool(actual == expected)


def build_reference_cases() -> dict[str, OperationVerificationCase]:
    """Return independent analytical reference cases for all 131 built-in operations."""
    cases: list[OperationVerificationCase] = [
        # Core inputs
        OperationVerificationCase(
            operation_id="core.constant_scalar",
            config={"value": 3.5},
            expected_outputs={"value": 3.5},
        ),
        OperationVerificationCase(
            operation_id="core.constant_array",
            config={"values": [1.0, 2.0, 3.0]},
            expected_outputs={"values": [1.0, 2.0, 3.0]},
        ),
        OperationVerificationCase(
            operation_id="core.workflow_parameter",
            valid_inputs={"value": 9.0},
            expected_outputs={"value": 9.0},
        ),
        # Phase 1 math
        OperationVerificationCase(
            operation_id="math.add",
            valid_inputs={"a": 2.0, "b": 3.0},
            expected_outputs={"result": 5.0},
        ),
        OperationVerificationCase(
            operation_id="math.subtract",
            valid_inputs={"a": 7.0, "b": 4.0},
            expected_outputs={"result": 3.0},
        ),
        OperationVerificationCase(
            operation_id="math.multiply",
            valid_inputs={"a": 6.0, "b": 7.0},
            expected_outputs={"result": 42.0},
        ),
        OperationVerificationCase(
            operation_id="math.divide",
            valid_inputs={"numerator": 15.0, "denominator": 3.0},
            expected_outputs={"result": 5.0},
            invalid_inputs={"numerator": 1.0, "denominator": 0.0},
        ),
        OperationVerificationCase(
            operation_id="math.mean",
            valid_inputs={"values": [2.0, 4.0, 6.0]},
            expected_outputs={"mean": 4.0},
        ),
        OperationVerificationCase(
            operation_id="math.min_max",
            valid_inputs={"values": [5.0, 1.0, 9.0]},
            expected_outputs={"min": 1.0, "max": 9.0},
        ),
        OperationVerificationCase(
            operation_id="math.sum",
            valid_inputs={"values": [1.0, 2.0, 3.0, 4.0]},
            expected_outputs={"sum": 10.0},
        ),
        OperationVerificationCase(
            operation_id="math.rms",
            valid_inputs={"values": [3.0, 4.0]},
            expected_outputs={"rms": math.sqrt(12.5)},
        ),
        OperationVerificationCase(
            operation_id="math.linear_transform",
            config={"scale": 2.0, "offset": 5.0},
            valid_inputs={"x": 3.0},
            expected_outputs={"y": 11.0},
        ),
        # Phase 2 scalar math
        OperationVerificationCase(
            operation_id="math.abs",
            valid_inputs={"x": -7.5},
            expected_outputs={"result": 7.5},
        ),
        OperationVerificationCase(
            operation_id="math.power",
            valid_inputs={"base": 2.0, "exponent": 5.0},
            expected_outputs={"result": 32.0},
            invalid_inputs={"base": 0.0, "exponent": -1.0},
        ),
        OperationVerificationCase(
            operation_id="math.sqrt",
            valid_inputs={"x": 25.0},
            expected_outputs={"result": 5.0},
            invalid_inputs={"x": -1.0},
        ),
        OperationVerificationCase(
            operation_id="math.exp",
            valid_inputs={"x": 1.0},
            expected_outputs={"result": math.e},
        ),
        OperationVerificationCase(
            operation_id="math.ln",
            valid_inputs={"x": math.e},
            expected_outputs={"result": 1.0},
            invalid_inputs={"x": 0.0},
        ),
        OperationVerificationCase(
            operation_id="math.log10",
            valid_inputs={"x": 1000.0},
            expected_outputs={"result": 3.0},
            invalid_inputs={"x": -5.0},
        ),
        OperationVerificationCase(
            operation_id="math.sin",
            config={"angle_unit": "deg"},
            valid_inputs={"angle": 30.0},
            expected_outputs={"result": 0.5},
        ),
        OperationVerificationCase(
            operation_id="math.cos",
            config={"angle_unit": "deg"},
            valid_inputs={"angle": 60.0},
            expected_outputs={"result": 0.5},
        ),
        OperationVerificationCase(
            operation_id="math.tan",
            config={"angle_unit": "deg"},
            valid_inputs={"angle": 45.0},
            expected_outputs={"result": 1.0},
            invalid_inputs={"angle": 90.0},
        ),
        OperationVerificationCase(
            operation_id="math.angle_convert",
            config={"from_unit": "deg", "to_unit": "rad"},
            valid_inputs={"angle": 180.0},
            expected_outputs={"result": math.pi},
        ),
        OperationVerificationCase(
            operation_id="math.bounded_normalize",
            config={"min_value": 10.0, "max_value": 20.0, "clamp": False},
            valid_inputs={"x": 15.0},
            expected_outputs={"result": 0.5},
        ),
        # Vector math
        OperationVerificationCase(
            operation_id="math.vector_add",
            valid_inputs={"a": [1.0, 2.0], "b": [3.0, 4.0]},
            expected_outputs={"result": [4.0, 6.0]},
            invalid_inputs={"a": [1.0, 2.0], "b": [3.0]},
        ),
        OperationVerificationCase(
            operation_id="math.vector_subtract",
            valid_inputs={"a": [5.0, 3.0], "b": [2.0, 1.0]},
            expected_outputs={"result": [3.0, 2.0]},
        ),
        OperationVerificationCase(
            operation_id="math.vector_dot",
            valid_inputs={"a": [1.0, 2.0, 3.0], "b": [4.0, 5.0, 6.0]},
            expected_outputs={"result": 32.0},
        ),
        OperationVerificationCase(
            operation_id="math.vector_cross",
            valid_inputs={"a": [1.0, 0.0, 0.0], "b": [0.0, 1.0, 0.0]},
            expected_outputs={"result": [0.0, 0.0, 1.0]},
        ),
        OperationVerificationCase(
            operation_id="math.vector_magnitude",
            valid_inputs={"v": [3.0, 4.0]},
            expected_outputs={"magnitude": 5.0},
        ),
        OperationVerificationCase(
            operation_id="math.vector_normalize",
            valid_inputs={"v": [0.0, 5.0]},
            expected_outputs={"unit_vector": [0.0, 1.0]},
            invalid_inputs={"v": [0.0, 0.0]},
        ),
        OperationVerificationCase(
            operation_id="math.vector_angle",
            valid_inputs={"a": [1.0, 0.0], "b": [0.0, 1.0]},
            expected_outputs={"angle_rad": math.pi / 2.0, "angle_deg": 90.0},
            invalid_inputs={"a": [0.0, 0.0], "b": [1.0, 0.0]},
        ),
        OperationVerificationCase(
            operation_id="math.vector_projection",
            valid_inputs={"a": [3.0, 4.0], "b": [2.0, 0.0]},
            expected_outputs={"projection": [3.0, 0.0]},
            invalid_inputs={"a": [1.0, 1.0], "b": [0.0, 0.0]},
        ),
        OperationVerificationCase(
            operation_id="math.point_distance",
            valid_inputs={"a": [1.0, 2.0], "b": [4.0, 6.0]},
            expected_outputs={"distance": 5.0},
        ),
        # Matrix math
        OperationVerificationCase(
            operation_id="math.matrix_add",
            valid_inputs={"a": {"rows": [[1.0, 2.0]]}, "b": {"rows": [[3.0, 4.0]]}},
            expected_outputs={"result": {"rows": [[4.0, 6.0]]}},
        ),
        OperationVerificationCase(
            operation_id="math.matrix_multiply",
            valid_inputs={
                "a": {"rows": [[1.0, 2.0], [3.0, 4.0]]},
                "b": {"rows": [[2.0, 0.0], [0.0, 2.0]]},
            },
            expected_outputs={"result": {"rows": [[2.0, 4.0], [6.0, 8.0]]}},
        ),
        OperationVerificationCase(
            operation_id="math.matrix_transpose",
            valid_inputs={"matrix": {"rows": [[1.0, 2.0, 3.0]]}},
            expected_outputs={"result": {"rows": [[1.0], [2.0], [3.0]]}},
        ),
        OperationVerificationCase(
            operation_id="math.matrix_determinant",
            valid_inputs={"matrix": {"rows": [[2.0, 0.0], [0.0, 5.0]]}},
            expected_outputs={"determinant": 10.0},
        ),
        OperationVerificationCase(
            operation_id="math.matrix_rank",
            valid_inputs={"matrix": {"rows": [[1.0, 0.0], [2.0, 0.0]]}},
            expected_outputs={"rank": 1},
        ),
        OperationVerificationCase(
            operation_id="math.matrix_norm",
            config={"ord": "fro"},
            valid_inputs={"matrix": {"rows": [[3.0, 0.0], [0.0, 4.0]]}},
            expected_outputs={"norm": 5.0},
        ),
        OperationVerificationCase(
            operation_id="math.linear_solve",
            valid_inputs={"a": {"rows": [[2.0, 0.0], [0.0, 4.0]]}, "b": [6.0, 8.0]},
            expected_outputs={"x": [3.0, 2.0]},
            invalid_inputs={"a": {"rows": [[1.0, 1.0], [2.0, 2.0]]}, "b": [1.0, 2.0]},
        ),
        OperationVerificationCase(
            operation_id="math.least_squares",
            valid_inputs={"a": {"rows": [[1.0], [1.0]]}, "b": [2.0, 4.0]},
            expected_outputs={"x": [3.0], "rank": 1},
        ),
        OperationVerificationCase(
            operation_id="math.svd",
            valid_inputs={"matrix": {"rows": [[3.0, 0.0], [0.0, 2.0]]}},
            expected_outputs={"singular_values": [3.0, 2.0]},
        ),
        OperationVerificationCase(
            operation_id="math.qr",
            valid_inputs={"matrix": {"rows": [[1.0, 0.0], [0.0, 1.0]]}},
            expected_outputs={"q": {"rows": [[1.0, 0.0], [0.0, 1.0]]}},
        ),
        OperationVerificationCase(
            operation_id="math.eigenvalues",
            valid_inputs={"matrix": {"rows": [[2.0, 0.0], [0.0, 5.0]]}},
            expected_outputs={
                "eigenvalues": {"real": [2.0, 5.0], "imag": [0.0, 0.0], "is_real": True}
            },
        ),
        OperationVerificationCase(
            operation_id="math.condition_number",
            config={"p": "2"},
            valid_inputs={"matrix": {"rows": [[2.0, 0.0], [0.0, 5.0]]}},
            expected_outputs={"condition_number": 2.5},
        ),
        # Numerical methods
        OperationVerificationCase(
            operation_id="num.finite_difference_derivative",
            valid_inputs={"x": [0.0, 1.0, 2.0], "y": [0.0, 2.0, 4.0]},
            expected_outputs={"dy_dx": [2.0, 2.0, 2.0]},
            invalid_inputs={"x": [1.0, 1.0], "y": [0.0, 1.0]},
        ),
        OperationVerificationCase(
            operation_id="num.gradient",
            valid_inputs={"x": [0.0, 1.0, 2.0], "y": [0.0, 3.0, 6.0]},
            expected_outputs={"gradient": [3.0, 3.0, 3.0]},
        ),
        OperationVerificationCase(
            operation_id="num.trapezoidal_integral",
            valid_inputs={"x": [0.0, 2.0], "y": [0.0, 4.0]},
            expected_outputs={"integral": 4.0},
        ),
        OperationVerificationCase(
            operation_id="num.simpson_integral",
            valid_inputs={"x": [0.0, 0.5, 1.0], "y": [0.0, 0.25, 1.0]},
            expected_outputs={"integral": 1.0 / 3.0},
        ),
        OperationVerificationCase(
            operation_id="num.linear_interp",
            valid_inputs={"x": [0.0, 2.0], "y": [0.0, 10.0], "x_query": [1.0]},
            expected_outputs={"y_query": [5.0]},
            invalid_inputs={"x": [0.0, 2.0], "y": [0.0, 10.0], "x_query": [3.0]},
        ),
        OperationVerificationCase(
            operation_id="num.cubic_spline_interp",
            valid_inputs={"x": [0.0, 1.0, 2.0, 3.0], "y": [0.0, 1.0, 4.0, 9.0], "x_query": [1.5]},
            expected_outputs={"y_query": [2.25]},
        ),
        OperationVerificationCase(
            operation_id="num.pchip_interp",
            valid_inputs={"x": [0.0, 1.0, 2.0], "y": [0.0, 2.0, 4.0], "x_query": [0.5]},
            expected_outputs={"y_query": [1.0]},
        ),
        OperationVerificationCase(
            operation_id="num.tabulated_root",
            valid_inputs={"x": [-1.0, 0.0, 1.0], "y": [-1.0, 0.0, 1.0]},
            expected_outputs={"root": 0.0, "residual": 0.0},
            invalid_inputs={"x": [0.0, 1.0], "y": [1.0, 2.0]},
        ),
        OperationVerificationCase(
            operation_id="num.residual_eval",
            valid_inputs={"computed": [1.5, 2.5], "reference": [1.0, 2.0]},
            expected_outputs={"residuals": [0.5, 0.5]},
        ),
        OperationVerificationCase(
            operation_id="num.sensitivity_fd",
            config={"scheme": "central"},
            valid_inputs={"f_plus": 12.0, "f_other": 8.0, "delta": 2.0},
            expected_outputs={"sensitivity": 1.0},
            invalid_inputs={"f_plus": 12.0, "f_other": 8.0, "delta": 0.0},
        ),
        # Statistics
        OperationVerificationCase(
            operation_id="stats.weighted_mean",
            valid_inputs={"values": [10.0, 20.0], "weights": [1.0, 3.0]},
            expected_outputs={"weighted_mean": 17.5},
        ),
        OperationVerificationCase(
            operation_id="stats.summary",
            valid_inputs={"values": [1.0, 2.0, 3.0, 4.0, 5.0]},
            expected_outputs={
                "summary": {"mean": 3.0, "population_variance": 2.0, "sample_variance": 2.5}
            },
        ),
        OperationVerificationCase(
            operation_id="stats.quantile",
            config={"q": 0.5},
            valid_inputs={"values": [1.0, 2.0, 3.0, 4.0, 5.0]},
            expected_outputs={"quantile": 3.0},
        ),
        OperationVerificationCase(
            operation_id="stats.covariance",
            config={"ddof": 1},
            valid_inputs={"x": [1.0, 2.0, 3.0], "y": [2.0, 4.0, 6.0]},
            expected_outputs={"covariance": 2.0},
        ),
        OperationVerificationCase(
            operation_id="stats.pearson_correlation",
            valid_inputs={"x": [1.0, 2.0, 3.0], "y": [2.0, 4.0, 6.0]},
            expected_outputs={"r": 1.0},
            invalid_inputs={"x": [1.0, 1.0, 1.0], "y": [2.0, 4.0, 6.0]},
        ),
        OperationVerificationCase(
            operation_id="stats.spearman_correlation",
            valid_inputs={"x": [1.0, 2.0, 3.0], "y": [10.0, 20.0, 30.0]},
            expected_outputs={"rho": 1.0},
        ),
        OperationVerificationCase(
            operation_id="stats.linear_regression",
            valid_inputs={"x": [0.0, 1.0, 2.0], "y": [1.0, 3.0, 5.0]},
            expected_outputs={"slope": 2.0, "intercept": 1.0, "r_squared": 1.0, "rmse": 0.0},
        ),
        OperationVerificationCase(
            operation_id="stats.polynomial_regression",
            config={"degree": 2},
            valid_inputs={"x": [0.0, 1.0, 2.0, 3.0], "y": [0.0, 1.0, 4.0, 9.0]},
            expected_outputs={"coefficients": [1.0, 0.0, 0.0], "r_squared": 1.0},
        ),
        OperationVerificationCase(
            operation_id="stats.error_metrics",
            valid_inputs={"y_true": [1.0, 2.0, 3.0], "y_pred": [1.0, 2.0, 3.0]},
            expected_outputs={"rmse": 0.0, "mae": 0.0, "r_squared": 1.0},
        ),
        OperationVerificationCase(
            operation_id="stats.histogram",
            config={"bins": 2},
            valid_inputs={"values": [0.5, 1.5]},
            expected_outputs={"counts": [1, 1], "bin_edges": [0.5, 1.0, 1.5]},
        ),
        OperationVerificationCase(
            operation_id="stats.outlier_flags",
            valid_inputs={"values": [10.0, 10.1, 10.2, 9.9, 100.0]},
            expected_outputs={"outlier_count": 1, "outlier_indices": [4]},
        ),
        # Aerospace
        OperationVerificationCase(
            operation_id="aero.standard_atmosphere",
            valid_inputs={"altitude_m": 0.0},
            expected_outputs={"temperature_k": 288.15, "pressure_pa": 101325.0},
            invalid_inputs={"altitude_m": 60000.0},
        ),
        OperationVerificationCase(
            operation_id="aero.dynamic_pressure",
            valid_inputs={"density": 1.225, "velocity": 100.0},
            expected_outputs={"dynamic_pressure": 6125.0},
            invalid_inputs={"density": -1.0, "velocity": 100.0},
        ),
        OperationVerificationCase(
            operation_id="aero.lift_force",
            valid_inputs={
                "dynamic_pressure": 6125.0,
                "reference_area": 20.0,
                "lift_coefficient": 0.5,
            },
            expected_outputs={"lift_force": 61250.0},
        ),
        OperationVerificationCase(
            operation_id="aero.drag_force",
            valid_inputs={
                "dynamic_pressure": 6125.0,
                "reference_area": 20.0,
                "drag_coefficient": 0.03,
            },
            expected_outputs={"drag_force": 3675.0},
        ),
        OperationVerificationCase(
            operation_id="aero.mach_number",
            valid_inputs={"velocity": 170.0, "speed_of_sound": 340.0},
            expected_outputs={"mach": 0.5},
        ),
        OperationVerificationCase(
            operation_id="aero.lift_coefficient",
            valid_inputs={
                "lift_force": 61250.0,
                "dynamic_pressure": 6125.0,
                "reference_area": 20.0,
            },
            expected_outputs={"lift_coefficient": 0.5},
        ),
        OperationVerificationCase(
            operation_id="aero.drag_coefficient",
            valid_inputs={"drag_force": 3675.0, "dynamic_pressure": 6125.0, "reference_area": 20.0},
            expected_outputs={"drag_coefficient": 0.03},
        ),
        OperationVerificationCase(
            operation_id="aero.lift_to_drag_ratio",
            valid_inputs={"lift": 61250.0, "drag": 3675.0},
            expected_outputs={"lift_to_drag": 61250.0 / 3675.0},
        ),
        OperationVerificationCase(
            operation_id="aero.wing_aspect_ratio",
            valid_inputs={"wingspan": 10.0, "reference_area": 20.0},
            expected_outputs={"aspect_ratio": 5.0},
        ),
        OperationVerificationCase(
            operation_id="aero.wing_loading",
            valid_inputs={"weight": 20000.0, "reference_area": 20.0},
            expected_outputs={"wing_loading": 1000.0},
        ),
        OperationVerificationCase(
            operation_id="aero.induced_drag_coefficient",
            valid_inputs={"lift_coefficient": 0.5, "aspect_ratio": 8.0, "oswald_efficiency": 0.8},
            expected_outputs={"induced_drag_coefficient": 0.25 / (math.pi * 6.4)},
        ),
        OperationVerificationCase(
            operation_id="aero.parabolic_drag_polar",
            valid_inputs={"cd0": 0.02, "k": 0.05, "lift_coefficient": 0.6},
            expected_outputs={"drag_coefficient": 0.038, "induced_drag_coefficient": 0.018},
        ),
        OperationVerificationCase(
            operation_id="aero.max_lift_to_drag",
            valid_inputs={"cd0": 0.02, "k": 0.05},
            expected_outputs={
                "cl_optimal": math.sqrt(0.4),
                "cd_optimal": 0.04,
                "max_lift_to_drag": 1.0 / (2.0 * math.sqrt(0.001)),
            },
        ),
        OperationVerificationCase(
            operation_id="aero.stall_speed",
            valid_inputs={
                "weight": 10000.0,
                "density": 1.25,
                "reference_area": 16.0,
                "cl_max": 1.0,
            },
            expected_outputs={"stall_speed": math.sqrt(20000.0 / 20.0)},
        ),
        OperationVerificationCase(
            operation_id="aero.power_required",
            valid_inputs={"drag_force": 3675.0, "velocity": 100.0},
            expected_outputs={"power_required": 367500.0},
        ),
        OperationVerificationCase(
            operation_id="aero.isentropic_ratios",
            valid_inputs={"mach": 0.0, "gamma": 1.4},
            expected_outputs={"t0_over_t": 1.0, "p0_over_p": 1.0, "rho0_over_rho": 1.0},
        ),
        OperationVerificationCase(
            operation_id="aero.isentropic_stagnation",
            valid_inputs={
                "mach": 0.0,
                "static_temperature_k": 300.0,
                "static_pressure_pa": 100000.0,
                "static_density_kg_m3": 1.2,
                "gamma": 1.4,
            },
            expected_outputs={
                "stagnation_temperature_k": 300.0,
                "stagnation_pressure_pa": 100000.0,
                "stagnation_density_kg_m3": 1.2,
            },
        ),
        OperationVerificationCase(
            operation_id="aero.isentropic_area_ratio",
            valid_inputs={"mach": 1.0, "gamma": 1.4},
            expected_outputs={"area_ratio": 1.0},
            invalid_inputs={"mach": 0.0, "gamma": 1.4},
        ),
        # Fluid mechanics
        OperationVerificationCase(
            operation_id="fluid.reynolds_number",
            valid_inputs={
                "density": 1000.0,
                "velocity": 0.05,
                "characteristic_length": 0.02,
                "dynamic_viscosity": 0.001,
            },
            expected_outputs={"reynolds_number": 1000.0},
        ),
        OperationVerificationCase(
            operation_id="fluid.volumetric_flow_rate",
            valid_inputs={"area": 0.5, "velocity": 4.0},
            expected_outputs={"volumetric_flow_rate": 2.0},
        ),
        OperationVerificationCase(
            operation_id="fluid.mass_flow_rate",
            valid_inputs={"density": 1000.0, "volumetric_flow_rate": 0.02},
            expected_outputs={"mass_flow_rate": 20.0},
        ),
        OperationVerificationCase(
            operation_id="fluid.continuity_velocity",
            valid_inputs={
                "density_1": 1.0,
                "area_1": 2.0,
                "velocity_1": 5.0,
                "density_2": 1.0,
                "area_2": 1.0,
            },
            expected_outputs={"velocity_2": 10.0},
        ),
        OperationVerificationCase(
            operation_id="fluid.hydraulic_diameter",
            valid_inputs={"area": 1.0, "wetted_perimeter": 4.0},
            expected_outputs={"hydraulic_diameter": 1.0},
        ),
        OperationVerificationCase(
            operation_id="fluid.kinematic_viscosity",
            valid_inputs={"dynamic_viscosity": 0.001, "density": 1000.0},
            expected_outputs={"kinematic_viscosity": 1e-6},
        ),
        OperationVerificationCase(
            operation_id="fluid.froude_number",
            valid_inputs={"velocity": 10.0, "characteristic_length": 10.0, "gravity": 10.0},
            expected_outputs={"froude_number": 1.0},
        ),
        OperationVerificationCase(
            operation_id="fluid.weber_number",
            valid_inputs={
                "density": 1000.0,
                "velocity": 2.0,
                "characteristic_length": 0.01,
                "surface_tension": 0.08,
            },
            expected_outputs={"weber_number": 500.0},
        ),
        OperationVerificationCase(
            operation_id="fluid.strouhal_number",
            valid_inputs={"frequency": 10.0, "characteristic_length": 0.5, "velocity": 5.0},
            expected_outputs={"strouhal_number": 1.0},
        ),
        OperationVerificationCase(
            operation_id="fluid.prandtl_number",
            valid_inputs={
                "specific_heat_cp": 1000.0,
                "dynamic_viscosity": 0.001,
                "thermal_conductivity": 0.5,
            },
            expected_outputs={"prandtl_number": 2.0},
        ),
        OperationVerificationCase(
            operation_id="fluid.nusselt_number",
            valid_inputs={
                "heat_transfer_coeff": 50.0,
                "characteristic_length": 0.2,
                "thermal_conductivity": 0.5,
            },
            expected_outputs={"nusselt_number": 20.0},
        ),
        OperationVerificationCase(
            operation_id="fluid.peclet_number",
            valid_inputs={"reynolds_number": 100.0, "prandtl_number": 0.7},
            expected_outputs={"peclet_number": 70.0},
        ),
        OperationVerificationCase(
            operation_id="fluid.bernoulli_pressure",
            valid_inputs={
                "pressure_1": 100000.0,
                "velocity_1": 2.0,
                "elevation_1": 0.0,
                "velocity_2": 2.0,
                "elevation_2": 0.0,
                "density": 1000.0,
                "gravity": 9.80665,
            },
            expected_outputs={"pressure_2": 100000.0},
        ),
        OperationVerificationCase(
            operation_id="fluid.laminar_friction_factor",
            valid_inputs={"reynolds_number": 1000.0},
            expected_outputs={"darcy_friction_factor": 0.064, "fanning_friction_factor": 0.016},
            invalid_inputs={"reynolds_number": 3000.0},
        ),
        OperationVerificationCase(
            operation_id="fluid.darcy_weisbach_loss",
            valid_inputs={
                "darcy_friction_factor": 0.064,
                "length": 10.0,
                "diameter": 0.02,
                "density": 1000.0,
                "velocity": 0.05,
            },
            expected_outputs={"pressure_loss_pa": 40.0},
        ),
        # Thermodynamics
        OperationVerificationCase(
            operation_id="thermo.ideal_gas_pressure",
            valid_inputs={"density": 1.0, "specific_gas_constant": 287.0, "temperature_k": 300.0},
            expected_outputs={"pressure_pa": 86100.0},
            invalid_inputs={"density": 1.0, "specific_gas_constant": 287.0, "temperature_k": -10.0},
        ),
        OperationVerificationCase(
            operation_id="thermo.specific_gas_constant",
            valid_inputs={"molar_mass_kg_mol": 0.0289647},
            expected_outputs={"specific_gas_constant": 8.31446261815324 / 0.0289647},
        ),
        OperationVerificationCase(
            operation_id="thermo.sensible_heat",
            valid_inputs={"mass_kg": 2.0, "specific_heat": 4184.0, "delta_t_k": 10.0},
            expected_outputs={"heat_j": 83680.0},
        ),
        OperationVerificationCase(
            operation_id="thermo.heat_capacity",
            valid_inputs={"mass_kg": 2.0, "specific_heat": 500.0},
            expected_outputs={"heat_capacity_j_k": 1000.0},
        ),
        OperationVerificationCase(
            operation_id="thermo.first_law_closed_system",
            valid_inputs={"heat_in_j": 500.0, "work_out_j": 200.0},
            expected_outputs={"delta_internal_energy_j": 300.0},
        ),
        OperationVerificationCase(
            operation_id="thermo.fourier_conduction",
            valid_inputs={
                "thermal_conductivity": 10.0,
                "area": 2.0,
                "thickness": 0.5,
                "delta_t_k": 20.0,
            },
            expected_outputs={"heat_rate_w": 800.0},
        ),
        OperationVerificationCase(
            operation_id="thermo.newton_cooling",
            valid_inputs={
                "heat_transfer_coeff": 25.0,
                "area": 2.0,
                "surface_temperature_k": 350.0,
                "fluid_temperature_k": 300.0,
            },
            expected_outputs={"heat_rate_w": 2500.0},
        ),
        OperationVerificationCase(
            operation_id="thermo.stefan_boltzmann_radiation",
            valid_inputs={
                "emissivity": 1.0,
                "area": 1.0,
                "surface_temperature_k": 100.0,
                "surroundings_temperature_k": 0.0,
            },
            expected_outputs={"heat_rate_w": 5.670374419e-8 * (100.0**4)},
        ),
        OperationVerificationCase(
            operation_id="thermo.thermal_resistance",
            config={"mode": "conduction"},
            valid_inputs={"area": 2.0, "k_or_h": 10.0, "length_or_one": 0.5},
            expected_outputs={"thermal_resistance_k_w": 0.025},
        ),
        OperationVerificationCase(
            operation_id="thermo.thermal_diffusivity",
            valid_inputs={"thermal_conductivity": 100.0, "density": 2000.0, "specific_heat": 500.0},
            expected_outputs={"thermal_diffusivity": 1e-4},
        ),
        OperationVerificationCase(
            operation_id="thermo.biot_number",
            valid_inputs={
                "heat_transfer_coeff": 10.0,
                "characteristic_length": 0.05,
                "thermal_conductivity": 50.0,
            },
            expected_outputs={"biot_number": 0.01},
        ),
        OperationVerificationCase(
            operation_id="thermo.fourier_number",
            valid_inputs={
                "thermal_diffusivity": 1e-4,
                "time_s": 100.0,
                "characteristic_length": 0.1,
            },
            expected_outputs={"fourier_number": 1.0},
        ),
        # Data processing
        OperationVerificationCase(
            operation_id="data.array_slice",
            config={"start": 1, "stop": 3, "step": 1},
            valid_inputs={"values": [10.0, 20.0, 30.0, 40.0]},
            expected_outputs={"values": [20.0, 30.0]},
        ),
        OperationVerificationCase(
            operation_id="data.array_concat",
            valid_inputs={"a": [1.0, 2.0], "b": [3.0]},
            expected_outputs={"values": [1.0, 2.0, 3.0]},
        ),
        OperationVerificationCase(
            operation_id="data.array_filter",
            config={"operator": "gt", "threshold": 5.0},
            valid_inputs={"values": [2.0, 6.0, 4.0, 8.0]},
            expected_outputs={"values": [6.0, 8.0], "indices": [1.0, 3.0]},
        ),
        OperationVerificationCase(
            operation_id="data.array_sort",
            config={"descending": False},
            valid_inputs={"values": [3.0, 1.0, 2.0]},
            expected_outputs={"values": [1.0, 2.0, 3.0], "permutation_indices": [1.0, 2.0, 0.0]},
        ),
        OperationVerificationCase(
            operation_id="data.array_normalize",
            config={"method": "minmax"},
            valid_inputs={"values": [10.0, 15.0, 20.0]},
            expected_outputs={"values": [0.0, 0.5, 1.0]},
            invalid_inputs={"values": [5.0, 5.0]},
        ),
        OperationVerificationCase(
            operation_id="data.array_difference",
            valid_inputs={"a": [12.0, 20.0], "b": [10.0, 25.0]},
            expected_outputs={"absolute_difference": [2.0, 5.0], "relative_difference": [0.2, 0.2]},
        ),
        OperationVerificationCase(
            operation_id="data.coordinate_align",
            valid_inputs={
                "x_a": [1.0, 2.0],
                "y_a": [10.0, 20.0],
                "x_b": [2.0, 3.0],
                "y_b": [200.0, 300.0],
            },
            expected_outputs={"x_common": [2.0], "y_a_aligned": [20.0], "y_b_aligned": [200.0]},
        ),
        OperationVerificationCase(
            operation_id="data.tabular_diagnostics",
            valid_inputs={"dataset": {"columns": {"x": [1.0, 2.0], "y": [3.0, None]}}},
            expected_outputs={"diagnostics": {"row_count": 2, "column_count": 2}},
        ),
        OperationVerificationCase(
            operation_id="data.tabular_column_extract",
            config={"column_name": "x"},
            valid_inputs={"dataset": {"columns": {"x": [1.0, 2.0], "y": [3.0, 4.0]}}},
            expected_outputs={"values": [1.0, 2.0]},
        ),
        # Verification & uncertainty
        OperationVerificationCase(
            operation_id="verify.scalar_error",
            valid_inputs={"computed": 10.5, "reference": 10.0},
            expected_outputs={"absolute_error": 0.5, "relative_error": 0.05},
        ),
        OperationVerificationCase(
            operation_id="verify.error_norms",
            valid_inputs={"computed": [4.0, 0.0], "reference": [1.0, 4.0]},
            expected_outputs={"l1_norm": 7.0, "l2_norm": 5.0, "linf_norm": 4.0},
        ),
        OperationVerificationCase(
            operation_id="verify.residual_norm",
            valid_inputs={"residual": [3.0, 4.0], "rhs": [10.0, 0.0]},
            expected_outputs={"l2_norm": 5.0, "linf_norm": 4.0, "relative_residual": 0.5},
        ),
        OperationVerificationCase(
            operation_id="verify.convergence_order",
            valid_inputs={
                "f_fine": 1.01,
                "f_medium": 1.04,
                "f_coarse": 1.16,
                "refinement_ratio": 2.0,
            },
            expected_outputs={"observed_order": 2.0, "richardson_extrapolated": 1.0},
        ),
        OperationVerificationCase(
            operation_id="uncertainty.independent_combine",
            valid_inputs={"standard_uncertainties": [3.0, 4.0]},
            expected_outputs={"combined_standard_uncertainty": 5.0},
        ),
        OperationVerificationCase(
            operation_id="uncertainty.relative_uncertainty",
            valid_inputs={"standard_uncertainty": 0.5, "value": 10.0},
            expected_outputs={"relative_uncertainty": 0.05},
        ),
        OperationVerificationCase(
            operation_id="uncertainty.expanded_uncertainty",
            valid_inputs={"combined_standard_uncertainty": 2.5, "coverage_factor": 2.0},
            expected_outputs={"expanded_uncertainty": 5.0},
        ),
        OperationVerificationCase(
            operation_id="uncertainty.linear_propagation",
            valid_inputs={
                "sensitivities": [1.0, 1.0],
                "covariance_matrix": {"rows": [[3.0, 0.0], [0.0, 4.0]]},
            },
            expected_outputs={
                "combined_variance": 7.0,
                "combined_standard_uncertainty": math.sqrt(7.0),
            },
        ),
        # Visualization
        OperationVerificationCase(
            operation_id="viz.series_descriptor",
            config={"series_kind": "line", "dataset_id": "ds1"},
            valid_inputs={"x": [1.0, 2.0], "y": [3.0, 4.0]},
            expected_outputs={"descriptor": {"descriptor_type": "line", "dataset_id": "ds1"}},
        ),
        OperationVerificationCase(
            operation_id="viz.histogram_descriptor",
            config={"dataset_id": "hist1"},
            valid_inputs={"counts": [1.0, 2.0], "bin_edges": [0.0, 1.0, 2.0]},
            expected_outputs={
                "descriptor": {"descriptor_type": "histogram", "dataset_id": "hist1"}
            },
        ),
        OperationVerificationCase(
            operation_id="viz.matrix_heatmap_descriptor",
            config={"dataset_id": "hm1"},
            valid_inputs={"matrix": {"rows": [[1.0, 2.0]]}},
            expected_outputs={
                "descriptor": {"descriptor_type": "matrix_heatmap", "dataset_id": "hm1"}
            },
        ),
        OperationVerificationCase(
            operation_id="viz.uncertainty_interval_descriptor",
            config={"dataset_id": "ui1"},
            valid_inputs={"x": [1.0], "y": [2.0], "lower": [1.8], "upper": [2.2]},
            expected_outputs={
                "descriptor": {"descriptor_type": "uncertainty_interval", "dataset_id": "ui1"}
            },
        ),
    ]
    return {c.operation_id: c for c in cases}


def run_verification_matrix(
    registry: OperationRegistry | None = None,
) -> VerificationMatrixReport:
    """Execute systematic verification across all operations in the registry."""
    reg = registry or create_default_registry()
    engine = WorkflowEngine(registry=reg)
    ref_cases = build_reference_cases()

    entries: list[OperationVerificationEntry] = []
    verified = 0
    skipped = 0
    failed = 0
    untested = 0

    for spec in reg.list_specs():
        missing_deps = [d for d in spec.optional_dependencies if not has_optional_dependency(d)]
        if missing_deps:
            skipped += 1
            entries.append(
                OperationVerificationEntry(
                    operation_id=spec.operation_id,
                    version=spec.version,
                    category=spec.category.value,
                    required_dependencies=spec.optional_dependencies,
                    determinism=spec.determinism.value,
                    backends_supported=("sequential", "thread", "process"),
                    tolerance="N/A",
                    verified_valid_case=False,
                    verified_invalid_case=None,
                    status="SKIPPED_MISSING_DEP",
                    notes=f"Missing optional dependencies: {', '.join(missing_deps)}",
                )
            )
            continue

        case = ref_cases.get(spec.operation_id)
        if case is None:
            untested += 1
            entries.append(
                OperationVerificationEntry(
                    operation_id=spec.operation_id,
                    version=spec.version,
                    category=spec.category.value,
                    required_dependencies=spec.optional_dependencies,
                    determinism=spec.determinism.value,
                    backends_supported=("sequential", "thread", "process"),
                    tolerance="N/A",
                    verified_valid_case=False,
                    verified_invalid_case=None,
                    status="UNTESTED",
                    notes="No reference case registered in matrix.",
                )
            )
            continue

        # Run valid case through WorkflowEngine
        b = WorkflowBuilder(f"verify_{spec.operation_id}", spec.operation_id)
        b.add_node("op", spec.operation_id, version=spec.version, config=case.config)
        for port_name, val in case.valid_inputs.items():
            b.bind_literal("op", port_name, val)
        for out_port in spec.outputs:
            b.declare_output(out_port.name, "op", out_port.name)
        res = engine.run(b.build())

        valid_ok = res.state == WorkflowState.SUCCEEDED and all(
            k in res.outputs and _approx_equal(res.outputs[k], expected, case.rel_tol, case.abs_tol)
            for k, expected in case.expected_outputs.items()
        )

        invalid_ok: bool | None = None
        if case.invalid_inputs is not None:
            b_inv = WorkflowBuilder(f"verify_inv_{spec.operation_id}", spec.operation_id)
            b_inv.add_node("op", spec.operation_id, version=spec.version, config=case.config)
            for port_name, val in case.invalid_inputs.items():
                b_inv.bind_literal("op", port_name, val)
            res_inv = engine.run(b_inv.build())
            invalid_ok = res_inv.state == WorkflowState.FAILED

        passed = valid_ok and (invalid_ok is None or invalid_ok)
        if passed:
            verified += 1
            status = "VERIFIED"
        else:
            failed += 1
            status = "FAILED"

        entries.append(
            OperationVerificationEntry(
                operation_id=spec.operation_id,
                version=spec.version,
                category=spec.category.value,
                required_dependencies=spec.optional_dependencies,
                determinism=spec.determinism.value,
                backends_supported=("sequential", "thread", "process"),
                tolerance=f"rel={case.rel_tol}, abs={case.abs_tol}",
                verified_valid_case=valid_ok,
                verified_invalid_case=invalid_ok,
                status=status,
                notes=case.reference_note if passed else "Reference check failed.",
            )
        )

    return VerificationMatrixReport(
        total_operations=len(entries),
        verified_count=verified,
        skipped_missing_dep_count=skipped,
        failed_count=failed,
        untested_count=untested,
        entries=tuple(entries),
    )
