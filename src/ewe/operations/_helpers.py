"""Shared validation and lazy optional-dependency helpers for EWE operations."""

from __future__ import annotations

import importlib.util
import math
from typing import Any

from ewe.contracts.limits import DEFAULT_RESOURCE_LIMITS, ResourceLimits
from ewe.diagnostics.models import Diagnostic, ErrorCode
from ewe.exceptions import ExecutionError, ResourceLimitError


def has_optional_dependency(package_name: str) -> bool:
    """Check whether an optional package (e.g. 'numpy', 'scipy') is installed."""
    return importlib.util.find_spec(package_name) is not None


def require_numpy() -> Any:
    """Lazily import numpy or raise a structured ExecutionError if unavailable."""
    try:
        import numpy as np
    except ImportError as exc:
        raise ExecutionError(
            "This operation requires the optional 'numpy' dependency "
            "(install with `pip install engineering-workflow-engine[scientific]`).",
            code=ErrorCode.OPERATION_FAILED,
        ) from exc
    return np


def require_scipy_interpolate() -> Any:
    """Lazily import scipy.interpolate or raise a structured ExecutionError."""
    try:
        from scipy import interpolate
    except ImportError as exc:
        raise ExecutionError(
            "This operation requires the optional 'scipy' dependency "
            "(install with `pip install engineering-workflow-engine[scientific]`).",
            code=ErrorCode.OPERATION_FAILED,
        ) from exc
    return interpolate


def require_finite(value: float, name: str) -> float:
    """Ensure a scalar float result is finite."""
    if not math.isfinite(value):
        raise ExecutionError(
            f"Nonfinite result for '{name}'.",
            code=ErrorCode.OPERATION_FAILED,
            diagnostic=Diagnostic(
                code=ErrorCode.OPERATION_FAILED,
                message=f"Nonfinite result for '{name}'.",
                port=name,
            ),
        )
    return value


def domain_error(message: str, port: str | None = None) -> ExecutionError:
    """Construct a structured INVALID_INPUT domain validation error."""
    return ExecutionError(
        message,
        code=ErrorCode.INVALID_INPUT,
        diagnostic=Diagnostic(
            code=ErrorCode.INVALID_INPUT,
            message=message,
            port=port,
        ),
    )


def validate_matrix_payload(
    payload: dict[str, Any],
    *,
    port: str = "matrix",
    require_square: bool = False,
    limits: ResourceLimits = DEFAULT_RESOURCE_LIMITS,
) -> list[list[float]]:
    """Validate a {'rows': [[...], ...]} matrix payload against shape and resource bounds."""
    if "rows" not in payload:
        raise domain_error("Matrix object must contain a 'rows' key.", port=port)
    raw_rows = payload["rows"]
    if not isinstance(raw_rows, list) or not raw_rows:
        raise domain_error("Matrix 'rows' must be a non-empty list of rows.", port=port)

    n_rows = len(raw_rows)
    if n_rows > limits.max_matrix_rows:
        raise ResourceLimitError(
            f"Matrix row count {n_rows} exceeds max_matrix_rows={limits.max_matrix_rows}."
        )

    first_row = raw_rows[0]
    if not isinstance(first_row, list) or not first_row:
        raise domain_error("Matrix rows must be non-empty lists of numbers.", port=port)
    n_cols = len(first_row)
    if n_cols > limits.max_matrix_cols:
        raise ResourceLimitError(
            f"Matrix column count {n_cols} exceeds max_matrix_cols={limits.max_matrix_cols}."
        )
    if n_rows * n_cols > limits.max_matrix_elements:
        raise ResourceLimitError(
            f"Matrix element count {n_rows * n_cols} exceeds "
            f"max_matrix_elements={limits.max_matrix_elements}."
        )
    if require_square and n_rows != n_cols:
        raise domain_error(
            f"Square matrix required, got shape ({n_rows}, {n_cols}).",
            port=port,
        )

    validated: list[list[float]] = []
    for r_idx, row in enumerate(raw_rows):
        if not isinstance(row, list) or len(row) != n_cols:
            raise domain_error(
                f"Inconsistent row length at row {r_idx}; expected {n_cols}.",
                port=port,
            )
        clean_row: list[float] = []
        for c_idx, val in enumerate(row):
            if isinstance(val, bool) or not isinstance(val, int | float):
                raise domain_error(
                    f"Matrix entry [{r_idx}][{c_idx}] must be a finite number.",
                    port=port,
                )
            fval = float(val)
            if not math.isfinite(fval):
                raise domain_error(
                    f"Matrix entry [{r_idx}][{c_idx}] must be finite.",
                    port=port,
                )
            clean_row.append(fval)
        validated.append(clean_row)
    return validated


def validate_tabular_payload(
    payload: dict[str, Any],
    *,
    port: str = "dataset",
    limits: ResourceLimits = DEFAULT_RESOURCE_LIMITS,
) -> dict[str, list[Any]]:
    """Validate a {'columns': {'col': [...], ...}} tabular dataset payload."""
    cols = payload.get("columns")
    if not isinstance(cols, dict) or not cols:
        raise domain_error("Tabular dataset must contain a non-empty 'columns' mapping.", port=port)
    if len(cols) > limits.max_dataset_columns:
        raise ResourceLimitError(
            f"Column count {len(cols)} exceeds max_dataset_columns={limits.max_dataset_columns}."
        )

    row_len: int | None = None
    validated: dict[str, list[Any]] = {}
    for col_name, col_values in cols.items():
        if not isinstance(col_name, str) or not col_name:
            raise domain_error("Column names must be non-empty strings.", port=port)
        if not isinstance(col_values, list):
            raise domain_error(f"Column '{col_name}' must be a list.", port=port)
        if len(col_values) > limits.max_dataset_rows:
            raise ResourceLimitError(
                f"Row count {len(col_values)} exceeds max_dataset_rows={limits.max_dataset_rows}."
            )
        if row_len is None:
            row_len = len(col_values)
        elif len(col_values) != row_len:
            raise domain_error(
                f"Column '{col_name}' length {len(col_values)} does not match expected {row_len}.",
                port=port,
            )
        validated[col_name] = list(col_values)
    return validated
