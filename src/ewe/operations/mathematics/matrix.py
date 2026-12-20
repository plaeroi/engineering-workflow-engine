"""Matrix engineering mathematics operations (optional NumPy backend)."""

from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from ewe.contracts.ports import PortSpec, PortType
from ewe.operations._helpers import (
    domain_error,
    require_finite,
    require_numpy,
    validate_matrix_payload,
)
from ewe.registry.contracts import OperationCategory, OperationSpec
from ewe.registry.registry import OperationRegistry


class MatrixNormConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    ord: Literal["fro", "1", "2", "inf"] = "fro"


class ConditionNumberConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    p: Literal["2", "1", "inf", "fro"] = "2"


class EigenConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    allow_complex: bool = True
    imag_tolerance: float = Field(default=1e-12, ge=0.0)


def _to_matrix_dict(arr: Any) -> dict[str, Any]:
    rows = [[float(x) for x in row] for row in arr.tolist()]
    for r in rows:
        for v in r:
            require_finite(v, "matrix")
    return {"rows": rows}


def _handle_matrix_add(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    np = require_numpy()
    a = np.asarray(validate_matrix_payload(inputs["a"], port="a"), dtype=float)
    b = np.asarray(validate_matrix_payload(inputs["b"], port="b"), dtype=float)
    if a.shape != b.shape:
        raise domain_error(f"Matrix shape mismatch: {a.shape} != {b.shape}.", port="b")
    return {"result": _to_matrix_dict(a + b)}


def _handle_matrix_multiply(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    np = require_numpy()
    a = np.asarray(validate_matrix_payload(inputs["a"], port="a"), dtype=float)
    b = np.asarray(validate_matrix_payload(inputs["b"], port="b"), dtype=float)
    if a.shape[1] != b.shape[0]:
        raise domain_error(
            f"Incompatible matrix shapes for multiplication: {a.shape} @ {b.shape}.",
            port="b",
        )
    return {"result": _to_matrix_dict(a @ b)}


def _handle_matrix_transpose(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    np = require_numpy()
    a = np.asarray(validate_matrix_payload(inputs["matrix"], port="matrix"), dtype=float)
    return {"result": _to_matrix_dict(a.T)}


def _handle_matrix_determinant(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    np = require_numpy()
    a = np.asarray(
        validate_matrix_payload(inputs["matrix"], port="matrix", require_square=True),
        dtype=float,
    )
    return {"determinant": require_finite(float(np.linalg.det(a)), "determinant")}


def _handle_matrix_rank(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    np = require_numpy()
    a = np.asarray(validate_matrix_payload(inputs["matrix"], port="matrix"), dtype=float)
    return {"rank": int(np.linalg.matrix_rank(a))}


def _handle_matrix_norm(inputs: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    np = require_numpy()
    a = np.asarray(validate_matrix_payload(inputs["matrix"], port="matrix"), dtype=float)
    ord_map: dict[str, Any] = {"fro": "fro", "1": 1, "2": 2, "inf": np.inf}
    val = float(np.linalg.norm(a, ord=ord_map[cfg["ord"]]))
    return {"norm": require_finite(val, "norm")}


def _handle_linear_solve(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    np = require_numpy()
    a = np.asarray(
        validate_matrix_payload(inputs["a"], port="a", require_square=True),
        dtype=float,
    )
    b = np.asarray(inputs["b"], dtype=float)
    if b.shape != (a.shape[0],):
        raise domain_error(
            f"RHS vector length {b.shape[0]} does not match matrix rows {a.shape[0]}.",
            port="b",
        )
    if np.linalg.matrix_rank(a) < a.shape[0]:
        raise domain_error("Coefficient matrix is singular or rank-deficient.", port="a")
    try:
        x = np.linalg.solve(a, b)
    except np.linalg.LinAlgError as exc:
        raise domain_error(f"Linear system solution failed: {exc}", port="a") from exc
    return {"x": [require_finite(float(v), "x") for v in x.tolist()]}


def _handle_least_squares(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    np = require_numpy()
    a = np.asarray(validate_matrix_payload(inputs["a"], port="a"), dtype=float)
    b = np.asarray(inputs["b"], dtype=float)
    if b.shape != (a.shape[0],):
        raise domain_error(
            f"RHS vector length {b.shape[0]} does not match matrix rows {a.shape[0]}.",
            port="b",
        )
    x, _residuals, rank, singular_vals = np.linalg.lstsq(a, b, rcond=None)
    return {
        "x": [require_finite(float(v), "x") for v in x.tolist()],
        "rank": int(rank),
        "singular_values": [
            require_finite(float(s), "singular_values") for s in singular_vals.tolist()
        ],
    }


def _handle_svd(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    np = require_numpy()
    a = np.asarray(validate_matrix_payload(inputs["matrix"], port="matrix"), dtype=float)
    u, s, vt = np.linalg.svd(a, full_matrices=False)
    return {
        "u": _to_matrix_dict(u),
        "singular_values": [require_finite(float(v), "singular_values") for v in s.tolist()],
        "vt": _to_matrix_dict(vt),
    }


def _handle_qr(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    np = require_numpy()
    a = np.asarray(validate_matrix_payload(inputs["matrix"], port="matrix"), dtype=float)
    q, r = np.linalg.qr(a, mode="reduced")
    return {"q": _to_matrix_dict(q), "r": _to_matrix_dict(r)}


def _handle_eigenvalues(inputs: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    np = require_numpy()
    a = np.asarray(
        validate_matrix_payload(inputs["matrix"], port="matrix", require_square=True),
        dtype=float,
    )
    vals = np.linalg.eigvals(a)
    tol = float(cfg["imag_tolerance"])
    has_complex = any(abs(complex(v).imag) > tol for v in vals)
    if has_complex and not cfg["allow_complex"]:
        raise domain_error(
            "Matrix has complex eigenvalues exceeding imag_tolerance and allow_complex=False.",
            port="matrix",
        )
    real_parts = [require_finite(float(complex(v).real), "real") for v in vals]
    imag_parts = [
        0.0 if abs(complex(v).imag) <= tol else require_finite(float(complex(v).imag), "imag")
        for v in vals
    ]
    return {
        "eigenvalues": {
            "real": real_parts,
            "imag": imag_parts,
            "is_real": not has_complex,
        }
    }


def _handle_condition_number(inputs: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    np = require_numpy()
    a = np.asarray(validate_matrix_payload(inputs["matrix"], port="matrix"), dtype=float)
    p_map: dict[str, Any] = {"2": 2, "1": 1, "inf": np.inf, "fro": "fro"}
    cond = float(np.linalg.cond(a, p=p_map[cfg["p"]]))
    if not math.isfinite(cond):
        raise domain_error(
            "Matrix is singular (infinite condition number).",
            port="matrix",
        )
    return {"condition_number": cond}


def register_matrix_math_operations(registry: OperationRegistry) -> None:
    """Register matrix mathematics operations (optional NumPy backend)."""
    mat_in = PortSpec(name="matrix", port_type=PortType.JSON_OBJECT, shape="matrix")
    a_mat = PortSpec(name="a", port_type=PortType.JSON_OBJECT, shape="matrix")
    b_mat = PortSpec(name="b", port_type=PortType.JSON_OBJECT, shape="matrix")
    deps = ("numpy",)

    registry.register(
        OperationSpec(
            operation_id="math.matrix_add",
            version="1.0.0",
            name="Matrix Addition",
            description="Computes A + B for matrices of identical shape.",
            category=OperationCategory.MATHEMATICS,
            inputs=(a_mat, b_mat),
            outputs=(PortSpec(name="result", port_type=PortType.JSON_OBJECT, shape="matrix"),),
            formula="A + B",
            optional_dependencies=deps,
        ),
        _handle_matrix_add,
    )

    registry.register(
        OperationSpec(
            operation_id="math.matrix_multiply",
            version="1.0.0",
            name="Matrix Multiplication",
            description="Computes A @ B.",
            category=OperationCategory.MATHEMATICS,
            inputs=(a_mat, b_mat),
            outputs=(PortSpec(name="result", port_type=PortType.JSON_OBJECT, shape="matrix"),),
            formula="A @ B",
            optional_dependencies=deps,
        ),
        _handle_matrix_multiply,
    )

    registry.register(
        OperationSpec(
            operation_id="math.matrix_transpose",
            version="1.0.0",
            name="Matrix Transpose",
            description="Computes A^T.",
            category=OperationCategory.MATHEMATICS,
            inputs=(mat_in,),
            outputs=(PortSpec(name="result", port_type=PortType.JSON_OBJECT, shape="matrix"),),
            formula="A^T",
            optional_dependencies=deps,
        ),
        _handle_matrix_transpose,
    )

    registry.register(
        OperationSpec(
            operation_id="math.matrix_determinant",
            version="1.0.0",
            name="Matrix Determinant",
            description="Computes det(A) for a square matrix.",
            category=OperationCategory.MATHEMATICS,
            inputs=(mat_in,),
            outputs=(PortSpec(name="determinant", port_type=PortType.FLOAT, shape="scalar"),),
            formula="det(A)",
            optional_dependencies=deps,
        ),
        _handle_matrix_determinant,
    )

    registry.register(
        OperationSpec(
            operation_id="math.matrix_rank",
            version="1.0.0",
            name="Matrix Rank",
            description="Computes numerical rank(A) via SVD.",
            category=OperationCategory.MATHEMATICS,
            inputs=(mat_in,),
            outputs=(PortSpec(name="rank", port_type=PortType.INTEGER, shape="scalar"),),
            formula="rank(A)",
            optional_dependencies=deps,
        ),
        _handle_matrix_rank,
    )

    registry.register(
        OperationSpec(
            operation_id="math.matrix_norm",
            version="1.0.0",
            name="Matrix Norm",
            description="Computes Frobenius, 1-, 2-, or infinity matrix norm.",
            category=OperationCategory.MATHEMATICS,
            inputs=(mat_in,),
            outputs=(PortSpec(name="norm", port_type=PortType.FLOAT, shape="scalar"),),
            formula="||A||_p",
            optional_dependencies=deps,
        ),
        _handle_matrix_norm,
        config_model=MatrixNormConfig,
    )

    registry.register(
        OperationSpec(
            operation_id="math.linear_solve",
            version="1.0.0",
            name="Linear System Solve",
            description="Solves A x = b directly using LU factorization (without matrix inversion).",
            category=OperationCategory.MATHEMATICS,
            inputs=(
                a_mat,
                PortSpec(name="b", port_type=PortType.BOUNDED_ARRAY, min_length=1, shape="vector"),
            ),
            outputs=(PortSpec(name="x", port_type=PortType.BOUNDED_ARRAY, shape="vector"),),
            formula="A x = b",
            domain_description="Square, full-rank matrix A and matching vector b.",
            optional_dependencies=deps,
        ),
        _handle_linear_solve,
    )

    registry.register(
        OperationSpec(
            operation_id="math.least_squares",
            version="1.0.0",
            name="Linear Least Squares",
            description="Computes minimum-norm least-squares solution to A x ~ b.",
            category=OperationCategory.MATHEMATICS,
            inputs=(
                a_mat,
                PortSpec(name="b", port_type=PortType.BOUNDED_ARRAY, min_length=1, shape="vector"),
            ),
            outputs=(
                PortSpec(name="x", port_type=PortType.BOUNDED_ARRAY, shape="vector"),
                PortSpec(name="rank", port_type=PortType.INTEGER, shape="scalar"),
                PortSpec(name="singular_values", port_type=PortType.BOUNDED_ARRAY, shape="vector"),
            ),
            formula="argmin_x ||A x - b||_2",
            optional_dependencies=deps,
        ),
        _handle_least_squares,
    )

    registry.register(
        OperationSpec(
            operation_id="math.svd",
            version="1.0.0",
            name="Singular Value Decomposition",
            description="Computes reduced SVD A = U diag(S) V^T.",
            category=OperationCategory.MATHEMATICS,
            inputs=(mat_in,),
            outputs=(
                PortSpec(name="u", port_type=PortType.JSON_OBJECT, shape="matrix"),
                PortSpec(name="singular_values", port_type=PortType.BOUNDED_ARRAY, shape="vector"),
                PortSpec(name="vt", port_type=PortType.JSON_OBJECT, shape="matrix"),
            ),
            formula="A = U S V^T",
            optional_dependencies=deps,
        ),
        _handle_svd,
    )

    registry.register(
        OperationSpec(
            operation_id="math.qr",
            version="1.0.0",
            name="QR Decomposition",
            description="Computes reduced QR factorization A = Q R.",
            category=OperationCategory.MATHEMATICS,
            inputs=(mat_in,),
            outputs=(
                PortSpec(name="q", port_type=PortType.JSON_OBJECT, shape="matrix"),
                PortSpec(name="r", port_type=PortType.JSON_OBJECT, shape="matrix"),
            ),
            formula="A = Q R",
            optional_dependencies=deps,
        ),
        _handle_qr,
    )

    registry.register(
        OperationSpec(
            operation_id="math.eigenvalues",
            version="1.0.0",
            name="Eigenvalue Analysis",
            description="Computes eigenvalues of a square matrix with explicit complex representation.",
            category=OperationCategory.MATHEMATICS,
            inputs=(mat_in,),
            outputs=(PortSpec(name="eigenvalues", port_type=PortType.JSON_OBJECT),),
            formula="A v = lambda v",
            domain_description="Square matrix A.",
            scientific_assumptions=(
                "Returns {'real': [...], 'imag': [...], 'is_real': bool}; never silently discards imaginary parts.",
            ),
            optional_dependencies=deps,
        ),
        _handle_eigenvalues,
        config_model=EigenConfig,
    )

    registry.register(
        OperationSpec(
            operation_id="math.condition_number",
            version="1.0.0",
            name="Matrix Condition Number",
            description="Computes matrix condition number cond(A).",
            category=OperationCategory.MATHEMATICS,
            inputs=(mat_in,),
            outputs=(PortSpec(name="condition_number", port_type=PortType.FLOAT, shape="scalar"),),
            formula="||A|| ||A^-1||",
            domain_description="Non-singular matrix A.",
            optional_dependencies=deps,
        ),
        _handle_condition_number,
        config_model=ConditionNumberConfig,
    )
