"""Scientific data-processing operations (explicit schemas, no silent replacement)."""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from ewe.contracts.ports import PortSpec, PortType
from ewe.operations._helpers import (
    domain_error,
    require_finite,
    validate_tabular_payload,
)
from ewe.registry.contracts import OperationCategory, OperationSpec
from ewe.registry.registry import OperationRegistry


class SliceConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    start: int = 0
    stop: int | None = None
    step: int = Field(default=1, ge=1)


class FilterConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    operator: Literal["gt", "ge", "lt", "le", "eq", "ne"] = "gt"
    threshold: float = 0.0


class SortConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    descending: bool = False


class NormalizeConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    method: Literal["minmax", "zscore"] = "minmax"


class ColumnExtractConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    column_name: str = Field(min_length=1)


def _handle_array_slice(inputs: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    arr: list[float] = inputs["values"]
    sliced = arr[cfg["start"] : cfg["stop"] : cfg["step"]]
    return {"values": sliced}


def _handle_array_concat(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    return {"values": list(inputs["a"]) + list(inputs["b"])}


def _handle_array_filter(inputs: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    arr: list[float] = inputs["values"]
    op = cfg["operator"]
    t = float(cfg["threshold"])
    preds: dict[str, Callable[[float], bool]] = {
        "gt": lambda v: v > t,
        "ge": lambda v: v >= t,
        "lt": lambda v: v < t,
        "le": lambda v: v <= t,
        "eq": lambda v: v == t,
        "ne": lambda v: v != t,
    }
    fn = preds[op]
    out_vals: list[float] = []
    out_idx: list[int] = []
    for idx, val in enumerate(arr):
        if fn(val):
            out_vals.append(val)
            out_idx.append(idx)
    return {"values": out_vals, "indices": out_idx}


def _handle_array_sort(inputs: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    arr: list[float] = inputs["values"]
    indexed = sorted(enumerate(arr), key=lambda pair: pair[1], reverse=bool(cfg["descending"]))
    return {
        "values": [v for _, v in indexed],
        "permutation_indices": [i for i, _ in indexed],
    }


def _handle_array_normalize(inputs: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    arr: list[float] = inputs["values"]
    if cfg["method"] == "minmax":
        lo = min(arr)
        hi = max(arr)
        span = hi - lo
        if span == 0.0:
            raise domain_error("Cannot min-max normalize a constant array.", port="values")
        return {"values": [require_finite((v - lo) / span, "values") for v in arr]}

    mean_v = math.fsum(arr) / len(arr)
    var = math.fsum((v - mean_v) ** 2 for v in arr) / len(arr)
    std_v = math.sqrt(var)
    if std_v == 0.0:
        raise domain_error("Cannot z-score normalize a constant array.", port="values")
    return {"values": [require_finite((v - mean_v) / std_v, "values") for v in arr]}


def _handle_array_difference(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    a: list[float] = inputs["a"]
    b: list[float] = inputs["b"]
    if len(a) != len(b):
        raise domain_error("Arrays a and b must have equal length.", port="b")
    abs_diff: list[float] = []
    rel_diff: list[float] = []
    for x, y in zip(a, b, strict=True):
        d = abs(x - y)
        abs_diff.append(require_finite(d, "absolute_difference"))
        if y == 0.0:
            raise domain_error(
                "Relative difference undefined when reference array b contains zero.",
                port="b",
            )
        rel_diff.append(require_finite(d / abs(y), "relative_difference"))
    return {"absolute_difference": abs_diff, "relative_difference": rel_diff}


def _handle_coordinate_align(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    xa: list[float] = inputs["x_a"]
    ya: list[float] = inputs["y_a"]
    xb: list[float] = inputs["x_b"]
    yb: list[float] = inputs["y_b"]
    if len(xa) != len(ya) or len(xb) != len(yb):
        raise domain_error("Coordinate and value arrays must have matching lengths.")
    if len(set(xa)) != len(xa) or len(set(xb)) != len(xb):
        raise domain_error("Duplicate alignment coordinates are not permitted.")
    map_a = dict(zip(xa, ya, strict=True))
    map_b = dict(zip(xb, yb, strict=True))
    common = sorted(set(map_a).intersection(map_b))
    if not common:
        raise domain_error("No common coordinates found between x_a and x_b.")
    return {
        "x_common": common,
        "y_a_aligned": [map_a[k] for k in common],
        "y_b_aligned": [map_b[k] for k in common],
    }


def _handle_tabular_diagnostics(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    cols = validate_tabular_payload(inputs["dataset"], port="dataset")
    col_names = sorted(cols)
    n_rows = len(cols[col_names[0]])
    missing_counts = {name: sum(1 for v in cols[name] if v is None) for name in col_names}
    seen_rows: set[tuple[Any, ...]] = set()
    dup_count = 0
    for r_idx in range(n_rows):
        row_key = tuple(repr(cols[name][r_idx]) for name in col_names)
        if row_key in seen_rows:
            dup_count += 1
        else:
            seen_rows.add(row_key)
    return {
        "diagnostics": {
            "row_count": n_rows,
            "column_count": len(col_names),
            "columns": col_names,
            "missing_counts": missing_counts,
            "duplicate_row_count": dup_count,
        }
    }


def _handle_tabular_column_extract(inputs: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    cols = validate_tabular_payload(inputs["dataset"], port="dataset")
    col_name = str(cfg["column_name"])
    if col_name not in cols:
        raise domain_error(f"Column '{col_name}' not found in dataset.", port="dataset")
    raw_col = cols[col_name]
    out: list[float] = []
    for idx, val in enumerate(raw_col):
        if val is None or isinstance(val, bool) or not isinstance(val, int | float):
            raise domain_error(
                f"Column '{col_name}' row {idx} is missing or non-numeric (no silent replacement).",
                port="dataset",
            )
        out.append(require_finite(float(val), col_name))
    return {"values": out}


def register_data_processing_operations(registry: OperationRegistry) -> None:
    """Register scientific data-processing operations."""
    arr_in = PortSpec(name="values", port_type=PortType.BOUNDED_ARRAY, min_length=1)

    registry.register(
        OperationSpec(
            operation_id="data.array_slice",
            version="1.0.0",
            name="Array Slice",
            description="Slices a bounded array using [start:stop:step].",
            category=OperationCategory.DATASET_PROCESSING,
            inputs=(arr_in,),
            outputs=(PortSpec(name="values", port_type=PortType.BOUNDED_ARRAY),),
        ),
        _handle_array_slice,
        config_model=SliceConfig,
    )

    registry.register(
        OperationSpec(
            operation_id="data.array_concat",
            version="1.0.0",
            name="Array Concatenation",
            description="Concatenates arrays a and b.",
            category=OperationCategory.DATASET_PROCESSING,
            inputs=(
                PortSpec(name="a", port_type=PortType.BOUNDED_ARRAY),
                PortSpec(name="b", port_type=PortType.BOUNDED_ARRAY),
            ),
            outputs=(PortSpec(name="values", port_type=PortType.BOUNDED_ARRAY),),
        ),
        _handle_array_concat,
    )

    registry.register(
        OperationSpec(
            operation_id="data.array_filter",
            version="1.0.0",
            name="Explicit Array Filter",
            description="Filters array elements by comparison against threshold and returns matching indices.",
            category=OperationCategory.DATASET_PROCESSING,
            inputs=(arr_in,),
            outputs=(
                PortSpec(name="values", port_type=PortType.BOUNDED_ARRAY),
                PortSpec(name="indices", port_type=PortType.BOUNDED_ARRAY),
            ),
        ),
        _handle_array_filter,
        config_model=FilterConfig,
    )

    registry.register(
        OperationSpec(
            operation_id="data.array_sort",
            version="1.0.0",
            name="Array Sort",
            description="Sorts a bounded array and returns permutation indices.",
            category=OperationCategory.DATASET_PROCESSING,
            inputs=(arr_in,),
            outputs=(
                PortSpec(name="values", port_type=PortType.BOUNDED_ARRAY),
                PortSpec(name="permutation_indices", port_type=PortType.BOUNDED_ARRAY),
            ),
        ),
        _handle_array_sort,
        config_model=SortConfig,
    )

    registry.register(
        OperationSpec(
            operation_id="data.array_normalize",
            version="1.0.0",
            name="Array Normalization",
            description="Normalizes an array via min-max or z-score (rejects constant arrays).",
            category=OperationCategory.DATASET_PROCESSING,
            inputs=(arr_in,),
            outputs=(PortSpec(name="values", port_type=PortType.BOUNDED_ARRAY),),
        ),
        _handle_array_normalize,
        config_model=NormalizeConfig,
    )

    registry.register(
        OperationSpec(
            operation_id="data.array_difference",
            version="1.0.0",
            name="Array Absolute & Relative Difference",
            description="Computes |a - b| and |a - b| / |b| with explicit zero-denominator rejection.",
            category=OperationCategory.DATASET_PROCESSING,
            inputs=(
                PortSpec(name="a", port_type=PortType.BOUNDED_ARRAY, min_length=1),
                PortSpec(name="b", port_type=PortType.BOUNDED_ARRAY, min_length=1),
            ),
            outputs=(
                PortSpec(name="absolute_difference", port_type=PortType.BOUNDED_ARRAY),
                PortSpec(name="relative_difference", port_type=PortType.BOUNDED_ARRAY),
            ),
        ),
        _handle_array_difference,
    )

    registry.register(
        OperationSpec(
            operation_id="data.coordinate_align",
            version="1.0.0",
            name="Explicit Coordinate Alignment",
            description="Aligns two series on exact matching coordinate keys (never aligns unrelated observations).",
            category=OperationCategory.DATASET_PROCESSING,
            inputs=(
                PortSpec(name="x_a", port_type=PortType.BOUNDED_ARRAY, min_length=1),
                PortSpec(name="y_a", port_type=PortType.BOUNDED_ARRAY, min_length=1),
                PortSpec(name="x_b", port_type=PortType.BOUNDED_ARRAY, min_length=1),
                PortSpec(name="y_b", port_type=PortType.BOUNDED_ARRAY, min_length=1),
            ),
            outputs=(
                PortSpec(name="x_common", port_type=PortType.BOUNDED_ARRAY),
                PortSpec(name="y_a_aligned", port_type=PortType.BOUNDED_ARRAY),
                PortSpec(name="y_b_aligned", port_type=PortType.BOUNDED_ARRAY),
            ),
        ),
        _handle_coordinate_align,
    )

    registry.register(
        OperationSpec(
            operation_id="data.tabular_diagnostics",
            version="1.0.0",
            name="Tabular Dataset Diagnostics",
            description="Reports row/column counts, per-column missing value counts, and duplicate rows.",
            category=OperationCategory.DATASET_PROCESSING,
            inputs=(PortSpec(name="dataset", port_type=PortType.JSON_OBJECT, shape="dataset"),),
            outputs=(PortSpec(name="diagnostics", port_type=PortType.JSON_OBJECT),),
        ),
        _handle_tabular_diagnostics,
    )

    registry.register(
        OperationSpec(
            operation_id="data.tabular_column_extract",
            version="1.0.0",
            name="Tabular Numeric Column Extract",
            description="Extracts a numeric column from a tabular dataset without replacing missing values.",
            category=OperationCategory.DATASET_PROCESSING,
            inputs=(PortSpec(name="dataset", port_type=PortType.JSON_OBJECT, shape="dataset"),),
            outputs=(PortSpec(name="values", port_type=PortType.BOUNDED_ARRAY),),
        ),
        _handle_tabular_column_extract,
        config_model=ColumnExtractConfig,
    )
