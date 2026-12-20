"""Scientific visualization data-contract preparation operations (no fabricated fields)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from ewe.contracts.ports import PortSpec, PortType
from ewe.operations._helpers import domain_error, validate_matrix_payload
from ewe.registry.contracts import OperationCategory, OperationSpec
from ewe.registry.registry import OperationRegistry


class SeriesDescriptorConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    series_kind: Literal["line", "scatter", "residual", "convergence", "atmospheric_profile"] = (
        "line"
    )
    dataset_id: str = Field(min_length=1)
    x_label: str = "x"
    y_label: str = "y"
    x_unit: str = "dimensionless"
    y_unit: str = "dimensionless"
    quantity_kind: str | None = None
    assumptions: tuple[str, ...] = ()


class HistogramDescriptorConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    dataset_id: str = Field(min_length=1)
    x_label: str = "value"
    x_unit: str = "dimensionless"


class HeatmapDescriptorConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    dataset_id: str = Field(min_length=1)
    value_unit: str = "dimensionless"
    row_labels: tuple[str, ...] = ()
    col_labels: tuple[str, ...] = ()


class UncertaintyIntervalConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    dataset_id: str = Field(min_length=1)
    x_label: str = "x"
    y_label: str = "y"
    unit: str = "dimensionless"
    coverage_factor: float = Field(default=2.0, gt=0.0)


def _handle_series_descriptor(inputs: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    x: list[float] = inputs["x"]
    y: list[float] = inputs["y"]
    if len(x) != len(y):
        raise domain_error("x and y must have equal length.", port="y")
    return {
        "descriptor": {
            "descriptor_type": cfg["series_kind"],
            "dataset_id": cfg["dataset_id"],
            "x": x,
            "y": y,
            "x_label": cfg["x_label"],
            "y_label": cfg["y_label"],
            "x_unit": cfg["x_unit"],
            "y_unit": cfg["y_unit"],
            "quantity_kind": cfg["quantity_kind"],
            "assumptions": list(cfg["assumptions"]),
        }
    }


def _handle_histogram_descriptor(inputs: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    counts: list[float] = inputs["counts"]
    edges: list[float] = inputs["bin_edges"]
    if len(edges) != len(counts) + 1:
        raise domain_error("bin_edges length must equal len(counts) + 1.", port="bin_edges")
    return {
        "descriptor": {
            "descriptor_type": "histogram",
            "dataset_id": cfg["dataset_id"],
            "counts": counts,
            "bin_edges": edges,
            "x_label": cfg["x_label"],
            "x_unit": cfg["x_unit"],
        }
    }


def _handle_heatmap_descriptor(inputs: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    rows = validate_matrix_payload(inputs["matrix"], port="matrix")
    return {
        "descriptor": {
            "descriptor_type": "matrix_heatmap",
            "dataset_id": cfg["dataset_id"],
            "rows": rows,
            "value_unit": cfg["value_unit"],
            "row_labels": list(cfg["row_labels"]),
            "col_labels": list(cfg["col_labels"]),
        }
    }


def _handle_uncertainty_interval_descriptor(
    inputs: dict[str, Any], cfg: dict[str, Any]
) -> dict[str, Any]:
    x: list[float] = inputs["x"]
    y: list[float] = inputs["y"]
    lower: list[float] = inputs["lower"]
    upper: list[float] = inputs["upper"]
    if not (len(x) == len(y) == len(lower) == len(upper)):
        raise domain_error("x, y, lower, and upper must have equal length.")
    return {
        "descriptor": {
            "descriptor_type": "uncertainty_interval",
            "dataset_id": cfg["dataset_id"],
            "x": x,
            "y": y,
            "lower": lower,
            "upper": upper,
            "x_label": cfg["x_label"],
            "y_label": cfg["y_label"],
            "unit": cfg["unit"],
            "coverage_factor": cfg["coverage_factor"],
        }
    }


def register_visualization_operations(registry: OperationRegistry) -> None:
    """Register scientific visualization data-contract preparation operations."""
    registry.register(
        OperationSpec(
            operation_id="viz.series_descriptor",
            version="1.0.0",
            name="Series Visualization Descriptor",
            description="Packages actual (x, y) series data with axis labels, units, and assumptions.",
            category=OperationCategory.VISUALIZATION_PREPARATION,
            inputs=(
                PortSpec(name="x", port_type=PortType.BOUNDED_ARRAY, min_length=1),
                PortSpec(name="y", port_type=PortType.BOUNDED_ARRAY, min_length=1),
            ),
            outputs=(PortSpec(name="descriptor", port_type=PortType.JSON_OBJECT),),
        ),
        _handle_series_descriptor,
        config_model=SeriesDescriptorConfig,
    )

    registry.register(
        OperationSpec(
            operation_id="viz.histogram_descriptor",
            version="1.0.0",
            name="Histogram Visualization Descriptor",
            description="Packages computed histogram counts and bin edges for visualization.",
            category=OperationCategory.VISUALIZATION_PREPARATION,
            inputs=(
                PortSpec(name="counts", port_type=PortType.BOUNDED_ARRAY, min_length=1),
                PortSpec(name="bin_edges", port_type=PortType.BOUNDED_ARRAY, min_length=2),
            ),
            outputs=(PortSpec(name="descriptor", port_type=PortType.JSON_OBJECT),),
        ),
        _handle_histogram_descriptor,
        config_model=HistogramDescriptorConfig,
    )

    registry.register(
        OperationSpec(
            operation_id="viz.matrix_heatmap_descriptor",
            version="1.0.0",
            name="Matrix Heatmap Descriptor",
            description="Packages a validated matrix with labels and units for heatmap visualization.",
            category=OperationCategory.VISUALIZATION_PREPARATION,
            inputs=(PortSpec(name="matrix", port_type=PortType.JSON_OBJECT, shape="matrix"),),
            outputs=(PortSpec(name="descriptor", port_type=PortType.JSON_OBJECT),),
        ),
        _handle_heatmap_descriptor,
        config_model=HeatmapDescriptorConfig,
    )

    registry.register(
        OperationSpec(
            operation_id="viz.uncertainty_interval_descriptor",
            version="1.0.0",
            name="Uncertainty Interval Descriptor",
            description="Packages central values and lower/upper uncertainty bounds for visualization.",
            category=OperationCategory.VISUALIZATION_PREPARATION,
            inputs=(
                PortSpec(name="x", port_type=PortType.BOUNDED_ARRAY, min_length=1),
                PortSpec(name="y", port_type=PortType.BOUNDED_ARRAY, min_length=1),
                PortSpec(name="lower", port_type=PortType.BOUNDED_ARRAY, min_length=1),
                PortSpec(name="upper", port_type=PortType.BOUNDED_ARRAY, min_length=1),
            ),
            outputs=(PortSpec(name="descriptor", port_type=PortType.JSON_OBJECT),),
        ),
        _handle_uncertainty_interval_descriptor,
        config_model=UncertaintyIntervalConfig,
    )
