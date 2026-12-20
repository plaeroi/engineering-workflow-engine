"""Numerical verification and standalone uncertainty propagation operations."""

from __future__ import annotations

import math
from typing import Any

from ewe.contracts.ports import PortSpec, PortType
from ewe.operations._helpers import (
    domain_error,
    require_finite,
    require_numpy,
    validate_matrix_payload,
)
from ewe.registry.contracts import OperationCategory, OperationSpec
from ewe.registry.registry import OperationRegistry


def _handle_scalar_error(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    comp = float(inputs["computed"])
    ref = float(inputs["reference"])
    abs_err = abs(comp - ref)
    if ref == 0.0:
        raise domain_error("Relative error undefined when reference == 0.", port="reference")
    rel_err = abs_err / abs(ref)
    return {
        "absolute_error": require_finite(abs_err, "absolute_error"),
        "relative_error": require_finite(rel_err, "relative_error"),
    }


def _handle_error_norms(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    comp: list[float] = inputs["computed"]
    ref: list[float] = inputs["reference"]
    if len(comp) != len(ref):
        raise domain_error("computed and reference must have equal length.", port="reference")
    diffs = [abs(c - r) for c, r in zip(comp, ref, strict=True)]
    l1 = math.fsum(diffs)
    l2 = math.hypot(*diffs)
    linf = max(diffs)
    ref_l2 = math.hypot(*ref)
    if ref_l2 == 0.0:
        raise domain_error(
            "Relative L2 norm undefined when ||reference||_2 == 0.", port="reference"
        )
    rel_l2 = l2 / ref_l2
    return {
        "l1_norm": require_finite(l1, "l1_norm"),
        "l2_norm": require_finite(l2, "l2_norm"),
        "linf_norm": require_finite(linf, "linf_norm"),
        "relative_l2_norm": require_finite(rel_l2, "relative_l2_norm"),
    }


def _handle_residual_norm(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    res: list[float] = inputs["residual"]
    rhs: list[float] = inputs["rhs"]
    if len(res) != len(rhs):
        raise domain_error("residual and rhs must have equal length.", port="rhs")
    l2 = math.hypot(*res)
    linf = max(abs(v) for v in res)
    rhs_l2 = math.hypot(*rhs)
    if rhs_l2 == 0.0:
        raise domain_error("Relative residual undefined when ||rhs||_2 == 0.", port="rhs")
    return {
        "l2_norm": require_finite(l2, "l2_norm"),
        "linf_norm": require_finite(linf, "linf_norm"),
        "relative_residual": require_finite(l2 / rhs_l2, "relative_residual"),
    }


def _handle_convergence_order(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    f1 = float(inputs["f_fine"])
    f2 = float(inputs["f_medium"])
    f3 = float(inputs["f_coarse"])
    r = float(inputs["refinement_ratio"])
    if r <= 1.0:
        raise domain_error("Refinement ratio must be strictly > 1.0.", port="refinement_ratio")

    eps_21 = f2 - f1
    eps_32 = f3 - f2
    if eps_21 == 0.0 or eps_32 == 0.0:
        raise domain_error(
            "Observed convergence order undefined when consecutive grid differences are zero.",
            port="f_fine",
        )
    ratio = eps_32 / eps_21
    if ratio < 0.0:
        behavior = "oscillatory"
    elif ratio > 1.0:
        behavior = "monotonic_convergent"
    else:
        behavior = "divergent"

    if behavior != "monotonic_convergent":
        raise domain_error(
            f"Cannot compute monotonic Richardson/GCI order for '{behavior}' sequence (ratio={ratio:.6g}).",
            port="f_fine",
        )

    p = math.log(abs(ratio)) / math.log(r)
    denom = math.pow(r, p) - 1.0
    if denom <= 0.0:
        raise domain_error("Invalid refinement exponent denominator r^p - 1 <= 0.")
    extrap = f1 + (f1 - f2) / denom
    if f1 == 0.0:
        raise domain_error("GCI undefined when f_fine == 0.", port="f_fine")
    gci_12 = 1.25 * abs((f1 - f2) / f1) / denom
    return {
        "observed_order": require_finite(p, "observed_order"),
        "richardson_extrapolated": require_finite(extrap, "richardson_extrapolated"),
        "gci_fine": require_finite(gci_12, "gci_fine"),
        "behavior": behavior,
    }


def _handle_independent_combine(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    u_vals: list[float] = inputs["standard_uncertainties"]
    if any(u < 0.0 for u in u_vals):
        raise domain_error("Standard uncertainties must be >= 0.", port="standard_uncertainties")
    return {"combined_standard_uncertainty": require_finite(math.hypot(*u_vals), "combined")}


def _handle_relative_uncertainty(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    u = float(inputs["standard_uncertainty"])
    val = float(inputs["value"])
    if u < 0.0:
        raise domain_error("Standard uncertainty must be >= 0.", port="standard_uncertainty")
    if val == 0.0:
        raise domain_error("Relative uncertainty undefined when value == 0.", port="value")
    return {"relative_uncertainty": require_finite(u / abs(val), "relative_uncertainty")}


def _handle_expanded_uncertainty(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    uc = float(inputs["combined_standard_uncertainty"])
    k = float(inputs["coverage_factor"])
    if uc < 0.0:
        raise domain_error("Combined standard uncertainty must be >= 0.")
    if k <= 0.0:
        raise domain_error("Coverage factor k must be > 0.", port="coverage_factor")
    return {"expanded_uncertainty": require_finite(k * uc, "expanded_uncertainty")}


def _handle_linear_propagation(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    np = require_numpy()
    sens = np.asarray(inputs["sensitivities"], dtype=float)
    cov_raw = validate_matrix_payload(
        inputs["covariance_matrix"],
        port="covariance_matrix",
        require_square=True,
    )
    cov = np.asarray(cov_raw, dtype=float)
    if cov.shape[0] != sens.size:
        raise domain_error(
            f"Sensitivity length {sens.size} does not match covariance shape {cov.shape}.",
            port="sensitivities",
        )
    scale = max(1.0, float(np.max(np.abs(cov))))
    tol = 1e-10 * scale
    if not np.allclose(cov, cov.T, atol=tol, rtol=0.0):
        raise domain_error("Covariance matrix must be symmetric.", port="covariance_matrix")
    eigvals = np.linalg.eigvalsh(0.5 * (cov + cov.T))
    if float(np.min(eigvals)) < -tol:
        raise domain_error(
            "Covariance matrix must be positive semidefinite.",
            port="covariance_matrix",
        )
    var = float(sens @ cov @ sens)
    if var < 0.0 and abs(var) <= tol:
        var = 0.0
    if var < 0.0:
        raise domain_error("Propagated variance is negative.", port="covariance_matrix")
    return {
        "combined_variance": require_finite(var, "combined_variance"),
        "combined_standard_uncertainty": require_finite(
            math.sqrt(var), "combined_standard_uncertainty"
        ),
    }


def register_verification_operations(registry: OperationRegistry) -> None:
    """Register numerical verification and standalone uncertainty operations."""
    registry.register(
        OperationSpec(
            operation_id="verify.scalar_error",
            version="1.0.0",
            name="Scalar Absolute & Relative Error",
            description="Computes |computed - reference| and |computed - reference| / |reference|.",
            category=OperationCategory.VALIDATION,
            inputs=(
                PortSpec(name="computed", port_type=PortType.FLOAT, shape="scalar"),
                PortSpec(name="reference", port_type=PortType.FLOAT, shape="scalar"),
            ),
            outputs=(
                PortSpec(name="absolute_error", port_type=PortType.FLOAT, shape="scalar"),
                PortSpec(name="relative_error", port_type=PortType.FLOAT, shape="scalar"),
            ),
        ),
        _handle_scalar_error,
    )

    registry.register(
        OperationSpec(
            operation_id="verify.error_norms",
            version="1.0.0",
            name="Vector Error Norms",
            description="Computes L1, L2, L-infinity, and relative L2 error norms.",
            category=OperationCategory.VALIDATION,
            inputs=(
                PortSpec(name="computed", port_type=PortType.BOUNDED_ARRAY, min_length=1),
                PortSpec(name="reference", port_type=PortType.BOUNDED_ARRAY, min_length=1),
            ),
            outputs=(
                PortSpec(name="l1_norm", port_type=PortType.FLOAT, shape="scalar"),
                PortSpec(name="l2_norm", port_type=PortType.FLOAT, shape="scalar"),
                PortSpec(name="linf_norm", port_type=PortType.FLOAT, shape="scalar"),
                PortSpec(name="relative_l2_norm", port_type=PortType.FLOAT, shape="scalar"),
            ),
        ),
        _handle_error_norms,
    )

    registry.register(
        OperationSpec(
            operation_id="verify.residual_norm",
            version="1.0.0",
            name="Residual Norms",
            description="Computes L2, L-infinity, and relative residual norm ||r||_2 / ||rhs||_2.",
            category=OperationCategory.VALIDATION,
            inputs=(
                PortSpec(name="residual", port_type=PortType.BOUNDED_ARRAY, min_length=1),
                PortSpec(name="rhs", port_type=PortType.BOUNDED_ARRAY, min_length=1),
            ),
            outputs=(
                PortSpec(name="l2_norm", port_type=PortType.FLOAT, shape="scalar"),
                PortSpec(name="linf_norm", port_type=PortType.FLOAT, shape="scalar"),
                PortSpec(name="relative_residual", port_type=PortType.FLOAT, shape="scalar"),
            ),
        ),
        _handle_residual_norm,
    )

    registry.register(
        OperationSpec(
            operation_id="verify.convergence_order",
            version="1.0.0",
            name="Observed Convergence Order & GCI",
            description="Computes observed convergence order, Richardson extrapolation, and Roache GCI_12 (F_s=1.25).",
            category=OperationCategory.VALIDATION,
            inputs=(
                PortSpec(name="f_fine", port_type=PortType.FLOAT, shape="scalar"),
                PortSpec(name="f_medium", port_type=PortType.FLOAT, shape="scalar"),
                PortSpec(name="f_coarse", port_type=PortType.FLOAT, shape="scalar"),
                PortSpec(
                    name="refinement_ratio",
                    port_type=PortType.FLOAT,
                    shape="scalar",
                    domain_constraint="> 1.0",
                ),
            ),
            outputs=(
                PortSpec(name="observed_order", port_type=PortType.FLOAT, shape="scalar"),
                PortSpec(name="richardson_extrapolated", port_type=PortType.FLOAT, shape="scalar"),
                PortSpec(name="gci_fine", port_type=PortType.FLOAT, shape="scalar"),
                PortSpec(name="behavior", port_type=PortType.STRING, shape="scalar"),
            ),
            scientific_assumptions=(
                "Constant grid refinement ratio r > 1 in the asymptotic monotonic regime",
                "Numerical convergence does not prove physical model validity",
            ),
        ),
        _handle_convergence_order,
    )

    registry.register(
        OperationSpec(
            operation_id="uncertainty.independent_combine",
            version="1.0.0",
            name="Independent Uncertainty Combination",
            description="Computes combined standard uncertainty u_c = sqrt(sum(u_i^2)).",
            category=OperationCategory.ENGINEERING_ANALYSIS,
            inputs=(
                PortSpec(
                    name="standard_uncertainties", port_type=PortType.BOUNDED_ARRAY, min_length=1
                ),
            ),
            outputs=(
                PortSpec(
                    name="combined_standard_uncertainty", port_type=PortType.FLOAT, shape="scalar"
                ),
            ),
        ),
        _handle_independent_combine,
    )

    registry.register(
        OperationSpec(
            operation_id="uncertainty.relative_uncertainty",
            version="1.0.0",
            name="Relative Standard Uncertainty",
            description="Computes u_r = u / |x|.",
            category=OperationCategory.ENGINEERING_ANALYSIS,
            inputs=(
                PortSpec(name="standard_uncertainty", port_type=PortType.FLOAT, shape="scalar"),
                PortSpec(name="value", port_type=PortType.FLOAT, shape="scalar"),
            ),
            outputs=(
                PortSpec(name="relative_uncertainty", port_type=PortType.FLOAT, shape="scalar"),
            ),
        ),
        _handle_relative_uncertainty,
    )

    registry.register(
        OperationSpec(
            operation_id="uncertainty.expanded_uncertainty",
            version="1.0.0",
            name="Expanded Uncertainty",
            description="Computes U = k * u_c with explicit coverage factor k.",
            category=OperationCategory.ENGINEERING_ANALYSIS,
            inputs=(
                PortSpec(
                    name="combined_standard_uncertainty", port_type=PortType.FLOAT, shape="scalar"
                ),
                PortSpec(
                    name="coverage_factor",
                    port_type=PortType.FLOAT,
                    required=False,
                    has_default=True,
                    default_value=2.0,
                    shape="scalar",
                ),
            ),
            outputs=(
                PortSpec(name="expanded_uncertainty", port_type=PortType.FLOAT, shape="scalar"),
            ),
            scientific_assumptions=(
                "Distinguishes expanded uncertainty U = k * u_c from standard uncertainty u_c",
            ),
        ),
        _handle_expanded_uncertainty,
    )

    registry.register(
        OperationSpec(
            operation_id="uncertainty.linear_propagation",
            version="1.0.0",
            name="Covariance-Aware Linear Uncertainty Propagation",
            description="Computes u_c = sqrt(c^T Sigma c) for first-order linear sensitivity vector c and covariance Sigma.",
            category=OperationCategory.ENGINEERING_ANALYSIS,
            inputs=(
                PortSpec(
                    name="sensitivities",
                    port_type=PortType.BOUNDED_ARRAY,
                    min_length=1,
                    shape="vector",
                ),
                PortSpec(name="covariance_matrix", port_type=PortType.JSON_OBJECT, shape="matrix"),
            ),
            outputs=(
                PortSpec(name="combined_variance", port_type=PortType.FLOAT, shape="scalar"),
                PortSpec(
                    name="combined_standard_uncertainty", port_type=PortType.FLOAT, shape="scalar"
                ),
            ),
            scientific_assumptions=(
                "First-order linear propagation only; nonlinear propagation delegates to future ESL integration",
            ),
            optional_dependencies=("numpy",),
        ),
        _handle_linear_propagation,
    )
