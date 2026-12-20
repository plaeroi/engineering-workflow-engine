"""Numerical methods operations (differentiation, integration, interpolation, root finding)."""

from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from ewe.contracts.limits import DEFAULT_RESOURCE_LIMITS
from ewe.contracts.ports import PortSpec, PortType
from ewe.exceptions import ResourceLimitError
from ewe.operations._helpers import (
    domain_error,
    require_finite,
    require_numpy,
    require_scipy_interpolate,
)
from ewe.registry.contracts import OperationCategory, OperationSpec
from ewe.registry.registry import OperationRegistry


class InterpConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    allow_extrapolation: bool = False


class RootConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    tolerance: float = Field(default=1e-9, gt=0.0, le=1e-1)
    max_iterations: int = Field(default=100, ge=1, le=DEFAULT_RESOURCE_LIMITS.max_root_iterations)


class SensitivityConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    scheme: Literal["central", "forward"] = "central"


def _validate_xy(
    x: list[float],
    y: list[float],
    *,
    min_points: int = 2,
    max_points: int = DEFAULT_RESOURCE_LIMITS.max_interpolation_samples,
) -> None:
    if len(x) != len(y):
        raise domain_error(f"x and y must have equal length ({len(x)} != {len(y)}).", port="y")
    if len(x) < min_points:
        raise domain_error(
            f"At least {min_points} sample points required, got {len(x)}.",
            port="x",
        )
    if len(x) > max_points:
        raise ResourceLimitError(f"Sample count {len(x)} exceeds limit {max_points}.")
    for idx in range(1, len(x)):
        if x[idx] <= x[idx - 1]:
            raise domain_error(
                "Coordinate array x must be strictly increasing (duplicates or unsorted points rejected).",
                port="x",
            )


def _handle_finite_diff(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    x: list[float] = inputs["x"]
    y: list[float] = inputs["y"]
    _validate_xy(x, y, min_points=2)
    n = len(x)
    dy: list[float] = []
    for i in range(n):
        if i == 0:
            val = (y[1] - y[0]) / (x[1] - x[0])
        elif i == n - 1:
            val = (y[-1] - y[-2]) / (x[-1] - x[-2])
        else:
            # Second-order Lagrange derivative on possibly nonuniform grid
            h0 = x[i] - x[i - 1]
            h1 = x[i + 1] - x[i]
            val = (
                -h1 / (h0 * (h0 + h1)) * y[i - 1]
                + (h1 - h0) / (h0 * h1) * y[i]
                + h0 / (h1 * (h0 + h1)) * y[i + 1]
            )
        dy.append(require_finite(val, "dy_dx"))
    return {"dy_dx": dy}


def _handle_gradient(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    np = require_numpy()
    x: list[float] = inputs["x"]
    y: list[float] = inputs["y"]
    _validate_xy(x, y, min_points=2)
    grad = np.gradient(np.asarray(y, dtype=float), np.asarray(x, dtype=float))
    return {"gradient": [require_finite(float(v), "gradient") for v in grad.tolist()]}


def _handle_trapezoidal(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    x: list[float] = inputs["x"]
    y: list[float] = inputs["y"]
    _validate_xy(x, y, min_points=2, max_points=DEFAULT_RESOURCE_LIMITS.max_integration_samples)
    total = math.fsum(0.5 * (y[i] + y[i + 1]) * (x[i + 1] - x[i]) for i in range(len(x) - 1))
    return {"integral": require_finite(total, "integral")}


def _handle_simpson(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    np = require_numpy()
    try:
        from scipy import integrate
    except ImportError as exc:
        raise domain_error("Simpson integration requires optional 'scipy' dependency.") from exc
    x: list[float] = inputs["x"]
    y: list[float] = inputs["y"]
    _validate_xy(x, y, min_points=3, max_points=DEFAULT_RESOURCE_LIMITS.max_integration_samples)
    val = float(integrate.simpson(np.asarray(y, dtype=float), x=np.asarray(x, dtype=float)))
    return {"integral": require_finite(val, "integral")}


def _check_query_bounds(
    x: list[float],
    x_query: list[float],
    allow_extrapolation: bool,
) -> None:
    if not x_query:
        raise domain_error("x_query must be non-empty.", port="x_query")
    if not allow_extrapolation:
        lo, hi = x[0], x[-1]
        for q in x_query:
            if q < lo or q > hi:
                raise domain_error(
                    f"Query point {q} is outside interpolation domain [{lo}, {hi}] "
                    "and extrapolation is disabled.",
                    port="x_query",
                )


def _handle_linear_interp(inputs: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    np = require_numpy()
    x: list[float] = inputs["x"]
    y: list[float] = inputs["y"]
    xq: list[float] = inputs["x_query"]
    _validate_xy(x, y, min_points=2)
    _check_query_bounds(x, xq, bool(cfg["allow_extrapolation"]))
    yq = np.interp(
        np.asarray(xq, dtype=float), np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    )
    return {"y_query": [require_finite(float(v), "y_query") for v in yq.tolist()]}


def _handle_cubic_spline(inputs: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    interp = require_scipy_interpolate()
    x: list[float] = inputs["x"]
    y: list[float] = inputs["y"]
    xq: list[float] = inputs["x_query"]
    _validate_xy(x, y, min_points=4)
    _check_query_bounds(x, xq, bool(cfg["allow_extrapolation"]))
    spline = interp.CubicSpline(x, y, extrapolate=bool(cfg["allow_extrapolation"]))
    yq = spline(xq)
    return {"y_query": [require_finite(float(v), "y_query") for v in yq.tolist()]}


def _handle_pchip(inputs: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    interp = require_scipy_interpolate()
    x: list[float] = inputs["x"]
    y: list[float] = inputs["y"]
    xq: list[float] = inputs["x_query"]
    _validate_xy(x, y, min_points=2)
    _check_query_bounds(x, xq, bool(cfg["allow_extrapolation"]))
    pchip = interp.PchipInterpolator(x, y, extrapolate=bool(cfg["allow_extrapolation"]))
    yq = pchip(xq)
    return {"y_query": [require_finite(float(v), "y_query") for v in yq.tolist()]}


def _handle_tabulated_root(inputs: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    interp = require_scipy_interpolate()
    x: list[float] = inputs["x"]
    y: list[float] = inputs["y"]
    _validate_xy(x, y, min_points=2)

    # Check exact zero at sample points first
    for xi, yi in zip(x, y, strict=True):
        if yi == 0.0:
            return {"root": xi, "iterations": 0, "residual": 0.0}

    # Find first sign-change bracket
    bracket: tuple[float, float] | None = None
    for i in range(len(x) - 1):
        if y[i] * y[i + 1] < 0.0:
            bracket = (x[i], x[i + 1])
            break
    if bracket is None:
        raise domain_error(
            "No sign change found in tabulated y values to bracket a root.", port="y"
        )

    pchip = interp.PchipInterpolator(x, y, extrapolate=False)
    a, b = bracket
    fa = float(pchip(a))
    tol = float(cfg["tolerance"])
    max_iter = int(cfg["max_iterations"])

    mid = 0.5 * (a + b)
    fmid = float(pchip(mid))
    iters = 0
    for step in range(1, max_iter + 1):
        iters = step
        mid = 0.5 * (a + b)
        fmid = float(pchip(mid))
        if abs(fmid) <= tol or 0.5 * (b - a) <= tol:
            break
        if fa * fmid < 0.0:
            b = mid
        else:
            a = mid
            fa = fmid

    return {
        "root": require_finite(mid, "root"),
        "iterations": iters,
        "residual": require_finite(fmid, "residual"),
    }


def _handle_residual_eval(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    yc: list[float] = inputs["computed"]
    yr: list[float] = inputs["reference"]
    if len(yc) != len(yr):
        raise domain_error(
            f"computed and reference lengths differ ({len(yc)} != {len(yr)}).",
            port="reference",
        )
    return {"residuals": [require_finite(c - r, "residuals") for c, r in zip(yc, yr, strict=True)]}


def _handle_sensitivity_fd(inputs: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    delta = float(inputs["delta"])
    if delta <= 0.0:
        raise domain_error("Perturbation step delta must be strictly positive.", port="delta")
    f_plus = float(inputs["f_plus"])
    f_other = float(inputs["f_other"])
    if cfg["scheme"] == "central":
        sens = (f_plus - f_other) / (2.0 * delta)
    else:
        sens = (f_plus - f_other) / delta
    return {"sensitivity": require_finite(sens, "sensitivity")}


def register_numerical_operations(registry: OperationRegistry) -> None:
    """Register numerical differentiation, integration, interpolation, and root operations."""
    x_in = PortSpec(name="x", port_type=PortType.BOUNDED_ARRAY, min_length=2, shape="vector")
    y_in = PortSpec(name="y", port_type=PortType.BOUNDED_ARRAY, min_length=2, shape="vector")
    xq_in = PortSpec(name="x_query", port_type=PortType.BOUNDED_ARRAY, min_length=1, shape="vector")

    registry.register(
        OperationSpec(
            operation_id="num.finite_difference_derivative",
            version="1.0.0",
            name="Finite-Difference Derivative",
            description="Computes dy/dx on strictly increasing (possibly nonuniform) x coordinates.",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(x_in, y_in),
            outputs=(PortSpec(name="dy_dx", port_type=PortType.BOUNDED_ARRAY, shape="vector"),),
            formula="dy/dx via 2nd-order interior Lagrange / 1st-order boundary differences",
            domain_description="Strictly increasing x, len(x) == len(y) >= 2.",
        ),
        _handle_finite_diff,
    )

    registry.register(
        OperationSpec(
            operation_id="num.gradient",
            version="1.0.0",
            name="Numerical Gradient",
            description="Computes numerical gradient via NumPy np.gradient(y, x).",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(x_in, y_in),
            outputs=(PortSpec(name="gradient", port_type=PortType.BOUNDED_ARRAY, shape="vector"),),
            formula="grad(y, x)",
            optional_dependencies=("numpy",),
        ),
        _handle_gradient,
    )

    registry.register(
        OperationSpec(
            operation_id="num.trapezoidal_integral",
            version="1.0.0",
            name="Trapezoidal Integration",
            description="Computes composite trapezoidal integral over explicit (x, y) coordinates.",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(x_in, y_in),
            outputs=(PortSpec(name="integral", port_type=PortType.FLOAT, shape="scalar"),),
            formula="sum 0.5 * (y_i + y_{i+1}) * (x_{i+1} - x_i)",
            domain_description="Strictly increasing x, len(x) == len(y) >= 2.",
        ),
        _handle_trapezoidal,
    )

    registry.register(
        OperationSpec(
            operation_id="num.simpson_integral",
            version="1.0.0",
            name="Simpson Integration",
            description="Computes composite Simpson integral over explicit (x, y) coordinates.",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="x", port_type=PortType.BOUNDED_ARRAY, min_length=3, shape="vector"),
                PortSpec(name="y", port_type=PortType.BOUNDED_ARRAY, min_length=3, shape="vector"),
            ),
            outputs=(PortSpec(name="integral", port_type=PortType.FLOAT, shape="scalar"),),
            formula="Composite Simpson's rule",
            domain_description="Strictly increasing x, len(x) == len(y) >= 3.",
            optional_dependencies=("numpy", "scipy"),
        ),
        _handle_simpson,
    )

    registry.register(
        OperationSpec(
            operation_id="num.linear_interp",
            version="1.0.0",
            name="Linear Interpolation",
            description="Piecewise linear interpolation with extrapolation disabled by default.",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(x_in, y_in, xq_in),
            outputs=(PortSpec(name="y_query", port_type=PortType.BOUNDED_ARRAY, shape="vector"),),
            optional_dependencies=("numpy",),
        ),
        _handle_linear_interp,
        config_model=InterpConfig,
    )

    registry.register(
        OperationSpec(
            operation_id="num.cubic_spline_interp",
            version="1.0.0",
            name="Cubic Spline Interpolation",
            description="Not-a-knot cubic spline interpolation with extrapolation disabled by default.",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="x", port_type=PortType.BOUNDED_ARRAY, min_length=4, shape="vector"),
                PortSpec(name="y", port_type=PortType.BOUNDED_ARRAY, min_length=4, shape="vector"),
                xq_in,
            ),
            outputs=(PortSpec(name="y_query", port_type=PortType.BOUNDED_ARRAY, shape="vector"),),
            optional_dependencies=("numpy", "scipy"),
        ),
        _handle_cubic_spline,
        config_model=InterpConfig,
    )

    registry.register(
        OperationSpec(
            operation_id="num.pchip_interp",
            version="1.0.0",
            name="PCHIP Interpolation",
            description="Monotone piecewise cubic Hermite interpolation (extrapolation disabled by default).",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(x_in, y_in, xq_in),
            outputs=(PortSpec(name="y_query", port_type=PortType.BOUNDED_ARRAY, shape="vector"),),
            optional_dependencies=("numpy", "scipy"),
        ),
        _handle_pchip,
        config_model=InterpConfig,
    )

    registry.register(
        OperationSpec(
            operation_id="num.tabulated_root",
            version="1.0.0",
            name="Bounded Tabulated Root Finding",
            description="Finds a bracketed root of a tabulated function (x, y) using bounded bisection on a PCHIP interpolant.",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(x_in, y_in),
            outputs=(
                PortSpec(name="root", port_type=PortType.FLOAT, shape="scalar"),
                PortSpec(name="iterations", port_type=PortType.INTEGER, shape="scalar"),
                PortSpec(name="residual", port_type=PortType.FLOAT, shape="scalar"),
            ),
            domain_description="Strictly increasing x with at least one sign change in y.",
            numerical_limitations=(
                "Operates on tabulated (x, y) samples rather than arbitrary expression strings for security.",
            ),
            optional_dependencies=("numpy", "scipy"),
        ),
        _handle_tabulated_root,
        config_model=RootConfig,
    )

    registry.register(
        OperationSpec(
            operation_id="num.residual_eval",
            version="1.0.0",
            name="Numerical Residual Evaluation",
            description="Computes element-wise residual vector r = computed - reference.",
            category=OperationCategory.VALIDATION,
            inputs=(
                PortSpec(name="computed", port_type=PortType.BOUNDED_ARRAY, min_length=1),
                PortSpec(name="reference", port_type=PortType.BOUNDED_ARRAY, min_length=1),
            ),
            outputs=(PortSpec(name="residuals", port_type=PortType.BOUNDED_ARRAY),),
            formula="r = computed - reference",
        ),
        _handle_residual_eval,
    )

    registry.register(
        OperationSpec(
            operation_id="num.sensitivity_fd",
            version="1.0.0",
            name="Finite-Difference Sensitivity",
            description="Computes central or forward finite-difference sensitivity df/dp.",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="f_plus", port_type=PortType.FLOAT, shape="scalar"),
                PortSpec(name="f_other", port_type=PortType.FLOAT, shape="scalar"),
                PortSpec(
                    name="delta",
                    port_type=PortType.FLOAT,
                    shape="scalar",
                    domain_constraint="> 0",
                ),
            ),
            outputs=(PortSpec(name="sensitivity", port_type=PortType.FLOAT, shape="scalar"),),
            formula="central: (f_plus - f_other)/(2*delta); forward: (f_plus - f_other)/delta",
        ),
        _handle_sensitivity_fd,
        config_model=SensitivityConfig,
    )
