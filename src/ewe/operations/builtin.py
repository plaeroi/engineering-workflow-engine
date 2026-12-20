"""Built-in Phase 1 input, mathematical, and scientific operations for EWE."""

from __future__ import annotations

import math
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ewe.contracts.limits import DEFAULT_RESOURCE_LIMITS, ResourceLimits
from ewe.contracts.ports import PortSpec, PortType
from ewe.diagnostics.models import Diagnostic, ErrorCode
from ewe.exceptions import ExecutionError
from ewe.registry.contracts import (
    DeterminismLevel,
    OperationCategory,
    OperationSpec,
    SideEffectClass,
)
from ewe.registry.registry import OperationRegistry


def _require_finite(value: float, name: str) -> float:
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


def _domain_error(message: str, port: str | None = None) -> ExecutionError:
    return ExecutionError(
        message,
        code=ErrorCode.INVALID_INPUT,
        diagnostic=Diagnostic(
            code=ErrorCode.INVALID_INPUT,
            message=message,
            port=port,
        ),
    )


# ---------------------------------------------------------------------------
# Config models
# ---------------------------------------------------------------------------


class ConstantScalarConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    value: float

    @field_validator("value", mode="before")
    @classmethod
    def _validate_finite(cls, raw: Any) -> float:
        if isinstance(raw, bool) or not isinstance(raw, int | float):
            raise ValueError("value must be a finite int or float.")
        val = float(raw)
        if not math.isfinite(val):
            raise ValueError("value must be finite.")
        return val


class ConstantArrayConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    values: list[float] = Field(min_length=1)

    @field_validator("values", mode="before")
    @classmethod
    def _validate_items(cls, raw: Any) -> list[float]:
        if not isinstance(raw, list | tuple):
            raise ValueError("values must be a list of finite numbers.")
        result: list[float] = []
        for idx, item in enumerate(raw):
            if isinstance(item, bool) or not isinstance(item, int | float):
                raise ValueError(f"values[{idx}] must be a finite int or float.")
            f_item = float(item)
            if not math.isfinite(f_item):
                raise ValueError(f"values[{idx}] must be finite.")
            result.append(f_item)
        return result


class LinearTransformConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    scale: float = 1.0
    offset: float = 0.0

    @field_validator("scale", "offset", mode="before")
    @classmethod
    def _validate_finite(cls, raw: Any) -> float:
        if isinstance(raw, bool) or not isinstance(raw, int | float):
            raise ValueError("LinearTransform parameter must be a finite int or float.")
        val = float(raw)
        if not math.isfinite(val):
            raise ValueError("LinearTransform parameter must be finite.")
        return val


# ---------------------------------------------------------------------------
# Handlers
# ---------------------------------------------------------------------------


def _handle_constant_scalar(_inputs: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    return {"value": _require_finite(float(config["value"]), "value")}


def _handle_constant_array(_inputs: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    return {"values": [float(v) for v in config["values"]]}


def _handle_workflow_parameter(inputs: dict[str, Any], _config: dict[str, Any]) -> dict[str, Any]:
    return {"value": _require_finite(float(inputs["value"]), "value")}


def _handle_add(inputs: dict[str, Any], _config: dict[str, Any]) -> dict[str, Any]:
    return {"result": _require_finite(float(inputs["a"]) + float(inputs["b"]), "result")}


def _handle_subtract(inputs: dict[str, Any], _config: dict[str, Any]) -> dict[str, Any]:
    return {"result": _require_finite(float(inputs["a"]) - float(inputs["b"]), "result")}


def _handle_multiply(inputs: dict[str, Any], _config: dict[str, Any]) -> dict[str, Any]:
    return {"result": _require_finite(float(inputs["a"]) * float(inputs["b"]), "result")}


def _handle_divide(inputs: dict[str, Any], _config: dict[str, Any]) -> dict[str, Any]:
    num = float(inputs["numerator"])
    den = float(inputs["denominator"])
    if den == 0.0:
        raise _domain_error("Division by zero is not permitted.", port="denominator")
    return {"result": _require_finite(num / den, "result")}


def _handle_mean(inputs: dict[str, Any], _config: dict[str, Any]) -> dict[str, Any]:
    values: list[float] = inputs["values"]
    if not values:
        raise _domain_error("Cannot compute mean of an empty array.", port="values")
    return {"mean": _require_finite(math.fsum(values) / len(values), "mean")}


def _handle_min_max(inputs: dict[str, Any], _config: dict[str, Any]) -> dict[str, Any]:
    values: list[float] = inputs["values"]
    if not values:
        raise _domain_error("Cannot compute min/max of an empty array.", port="values")
    return {
        "min": _require_finite(min(values), "min"),
        "max": _require_finite(max(values), "max"),
    }


def _handle_sum(inputs: dict[str, Any], _config: dict[str, Any]) -> dict[str, Any]:
    values: list[float] = inputs["values"]
    if not values:
        raise _domain_error("Cannot compute sum of an empty array.", port="values")
    return {"sum": _require_finite(math.fsum(values), "sum")}


def _handle_rms(inputs: dict[str, Any], _config: dict[str, Any]) -> dict[str, Any]:
    values: list[float] = inputs["values"]
    if not values:
        raise _domain_error("Cannot compute RMS of an empty array.", port="values")
    mean_sq = math.fsum(v * v for v in values) / len(values)
    return {"rms": _require_finite(math.sqrt(mean_sq), "rms")}


def _handle_linear_transform(inputs: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    x = float(inputs["x"])
    scale = float(config["scale"])
    offset = float(config["offset"])
    return {"y": _require_finite(scale * x + offset, "y")}


def _handle_dynamic_pressure(inputs: dict[str, Any], _config: dict[str, Any]) -> dict[str, Any]:
    rho = float(inputs["density"])
    vel = float(inputs["velocity"])
    if rho < 0.0:
        raise _domain_error("Fluid density must be non-negative (density >= 0).", port="density")
    q = 0.5 * rho * vel * vel
    return {"dynamic_pressure": _require_finite(q, "dynamic_pressure")}


def _handle_lift_force(inputs: dict[str, Any], _config: dict[str, Any]) -> dict[str, Any]:
    q = float(inputs["dynamic_pressure"])
    area = float(inputs["reference_area"])
    cl = float(inputs["lift_coefficient"])
    if q < 0.0:
        raise _domain_error(
            "Dynamic pressure must be non-negative (dynamic_pressure >= 0).",
            port="dynamic_pressure",
        )
    if area <= 0.0:
        raise _domain_error(
            "Reference area must be strictly positive (reference_area > 0).",
            port="reference_area",
        )
    return {"lift_force": _require_finite(q * area * cl, "lift_force")}


def _handle_drag_force(inputs: dict[str, Any], _config: dict[str, Any]) -> dict[str, Any]:
    q = float(inputs["dynamic_pressure"])
    area = float(inputs["reference_area"])
    cd = float(inputs["drag_coefficient"])
    if q < 0.0:
        raise _domain_error(
            "Dynamic pressure must be non-negative (dynamic_pressure >= 0).",
            port="dynamic_pressure",
        )
    if area <= 0.0:
        raise _domain_error(
            "Reference area must be strictly positive (reference_area > 0).",
            port="reference_area",
        )
    if cd < 0.0:
        raise _domain_error(
            "Drag coefficient must be non-negative (drag_coefficient >= 0).",
            port="drag_coefficient",
        )
    return {"drag_force": _require_finite(q * area * cd, "drag_force")}


def _handle_reynolds_number(inputs: dict[str, Any], _config: dict[str, Any]) -> dict[str, Any]:
    rho = float(inputs["density"])
    vel = float(inputs["velocity"])
    length = float(inputs["characteristic_length"])
    mu = float(inputs["dynamic_viscosity"])
    if rho < 0.0:
        raise _domain_error("Fluid density must be non-negative (density >= 0).", port="density")
    if length <= 0.0:
        raise _domain_error(
            "Characteristic length must be strictly positive (characteristic_length > 0).",
            port="characteristic_length",
        )
    if mu <= 0.0:
        raise _domain_error(
            "Dynamic viscosity must be strictly positive (dynamic_viscosity > 0).",
            port="dynamic_viscosity",
        )
    re = (rho * abs(vel) * length) / mu
    return {"reynolds_number": _require_finite(re, "reynolds_number")}


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------


def register_builtin_operations(registry: OperationRegistry) -> None:
    """Register all Phase 1 built-in operations into the given registry."""
    registry.register(
        OperationSpec(
            operation_id="core.constant_scalar",
            version="1.0.0",
            name="Constant Scalar",
            description="Emits a configured finite floating-point scalar value.",
            category=OperationCategory.INPUT,
            inputs=(),
            outputs=(PortSpec(name="value", port_type=PortType.FLOAT, description="Scalar value"),),
            determinism=DeterminismLevel.DECLARED_DETERMINISTIC,
            side_effect=SideEffectClass.PURE_COMPUTATION,
        ),
        _handle_constant_scalar,
        config_model=ConstantScalarConfig,
    )

    registry.register(
        OperationSpec(
            operation_id="core.constant_array",
            version="1.0.0",
            name="Constant Bounded Array",
            description="Emits a configured bounded array of finite numbers.",
            category=OperationCategory.INPUT,
            inputs=(),
            outputs=(
                PortSpec(
                    name="values",
                    port_type=PortType.BOUNDED_ARRAY,
                    description="Bounded numerical array",
                ),
            ),
            determinism=DeterminismLevel.DECLARED_DETERMINISTIC,
            side_effect=SideEffectClass.PURE_COMPUTATION,
        ),
        _handle_constant_array,
        config_model=ConstantArrayConfig,
    )

    registry.register(
        OperationSpec(
            operation_id="core.workflow_parameter",
            version="1.0.0",
            name="Workflow Parameter",
            description="Validates and forwards a finite scalar workflow input.",
            category=OperationCategory.INPUT,
            inputs=(PortSpec(name="value", port_type=PortType.FLOAT, required=True),),
            outputs=(PortSpec(name="value", port_type=PortType.FLOAT),),
            determinism=DeterminismLevel.DECLARED_DETERMINISTIC,
            side_effect=SideEffectClass.PURE_COMPUTATION,
        ),
        _handle_workflow_parameter,
    )

    registry.register(
        OperationSpec(
            operation_id="math.add",
            version="1.0.0",
            name="Add",
            description="Computes a + b.",
            category=OperationCategory.MATHEMATICS,
            inputs=(
                PortSpec(name="a", port_type=PortType.FLOAT),
                PortSpec(name="b", port_type=PortType.FLOAT),
            ),
            outputs=(PortSpec(name="result", port_type=PortType.FLOAT),),
        ),
        _handle_add,
    )

    registry.register(
        OperationSpec(
            operation_id="math.subtract",
            version="1.0.0",
            name="Subtract",
            description="Computes a - b.",
            category=OperationCategory.MATHEMATICS,
            inputs=(
                PortSpec(name="a", port_type=PortType.FLOAT),
                PortSpec(name="b", port_type=PortType.FLOAT),
            ),
            outputs=(PortSpec(name="result", port_type=PortType.FLOAT),),
        ),
        _handle_subtract,
    )

    registry.register(
        OperationSpec(
            operation_id="math.multiply",
            version="1.0.0",
            name="Multiply",
            description="Computes a * b.",
            category=OperationCategory.MATHEMATICS,
            inputs=(
                PortSpec(name="a", port_type=PortType.FLOAT),
                PortSpec(name="b", port_type=PortType.FLOAT),
            ),
            outputs=(PortSpec(name="result", port_type=PortType.FLOAT),),
        ),
        _handle_multiply,
    )

    registry.register(
        OperationSpec(
            operation_id="math.divide",
            version="1.0.0",
            name="Divide",
            description="Computes numerator / denominator with zero-denominator validation.",
            category=OperationCategory.MATHEMATICS,
            inputs=(
                PortSpec(name="numerator", port_type=PortType.FLOAT),
                PortSpec(name="denominator", port_type=PortType.FLOAT),
            ),
            outputs=(PortSpec(name="result", port_type=PortType.FLOAT),),
            scientific_assumptions=("denominator != 0.0",),
        ),
        _handle_divide,
    )

    registry.register(
        OperationSpec(
            operation_id="math.mean",
            version="1.0.0",
            name="Arithmetic Mean",
            description="Computes the arithmetic mean of a non-empty bounded numerical array.",
            category=OperationCategory.MATHEMATICS,
            inputs=(PortSpec(name="values", port_type=PortType.BOUNDED_ARRAY, min_length=1),),
            outputs=(PortSpec(name="mean", port_type=PortType.FLOAT),),
            scientific_assumptions=("Non-empty finite array",),
        ),
        _handle_mean,
    )

    registry.register(
        OperationSpec(
            operation_id="math.min_max",
            version="1.0.0",
            name="Minimum and Maximum",
            description="Computes minimum and maximum of a non-empty bounded numerical array.",
            category=OperationCategory.MATHEMATICS,
            inputs=(PortSpec(name="values", port_type=PortType.BOUNDED_ARRAY, min_length=1),),
            outputs=(
                PortSpec(name="min", port_type=PortType.FLOAT),
                PortSpec(name="max", port_type=PortType.FLOAT),
            ),
            scientific_assumptions=("Non-empty finite array",),
        ),
        _handle_min_max,
    )

    registry.register(
        OperationSpec(
            operation_id="math.sum",
            version="1.0.0",
            name="Sum",
            description="Computes compensated floating-point sum of a non-empty bounded array.",
            category=OperationCategory.MATHEMATICS,
            inputs=(PortSpec(name="values", port_type=PortType.BOUNDED_ARRAY, min_length=1),),
            outputs=(PortSpec(name="sum", port_type=PortType.FLOAT),),
            scientific_assumptions=("Non-empty finite array",),
        ),
        _handle_sum,
    )

    registry.register(
        OperationSpec(
            operation_id="math.rms",
            version="1.0.0",
            name="Root Mean Square",
            description="Computes root-mean-square of a non-empty bounded numerical array.",
            category=OperationCategory.MATHEMATICS,
            inputs=(PortSpec(name="values", port_type=PortType.BOUNDED_ARRAY, min_length=1),),
            outputs=(PortSpec(name="rms", port_type=PortType.FLOAT),),
            scientific_assumptions=("Non-empty finite array",),
        ),
        _handle_rms,
    )

    registry.register(
        OperationSpec(
            operation_id="math.linear_transform",
            version="1.0.0",
            name="Linear Transformation",
            description="Computes y = scale * x + offset.",
            category=OperationCategory.MATHEMATICS,
            inputs=(PortSpec(name="x", port_type=PortType.FLOAT),),
            outputs=(PortSpec(name="y", port_type=PortType.FLOAT),),
        ),
        _handle_linear_transform,
        config_model=LinearTransformConfig,
    )

    registry.register(
        OperationSpec(
            operation_id="aero.dynamic_pressure",
            version="1.0.0",
            name="Dynamic Pressure",
            description="Computes incompressible dynamic pressure q = 0.5 * rho * V^2 (SI).",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="density", port_type=PortType.FLOAT, unit_hint="kg/m^3"),
                PortSpec(name="velocity", port_type=PortType.FLOAT, unit_hint="m/s"),
            ),
            outputs=(PortSpec(name="dynamic_pressure", port_type=PortType.FLOAT, unit_hint="Pa"),),
            scientific_assumptions=(
                "q = 0.5 * rho * V^2 (incompressible, steady flow)",
                "SI units required: density [kg/m^3], velocity [m/s], output [Pa]",
                "density >= 0",
            ),
        ),
        _handle_dynamic_pressure,
    )

    registry.register(
        OperationSpec(
            operation_id="aero.lift_force",
            version="1.0.0",
            name="Aerodynamic Lift Force",
            description="Computes aerodynamic lift force L = q * S * C_L (SI).",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="dynamic_pressure", port_type=PortType.FLOAT, unit_hint="Pa"),
                PortSpec(name="reference_area", port_type=PortType.FLOAT, unit_hint="m^2"),
                PortSpec(
                    name="lift_coefficient",
                    port_type=PortType.FLOAT,
                    unit_hint="dimensionless",
                ),
            ),
            outputs=(PortSpec(name="lift_force", port_type=PortType.FLOAT, unit_hint="N"),),
            scientific_assumptions=(
                "L = q * S * C_L",
                "SI units required: dynamic_pressure [Pa], reference_area [m^2], output [N]",
                "dynamic_pressure >= 0, reference_area > 0; signed lift_coefficient permitted",
            ),
        ),
        _handle_lift_force,
    )

    registry.register(
        OperationSpec(
            operation_id="aero.drag_force",
            version="1.0.0",
            name="Aerodynamic Drag Force",
            description="Computes aerodynamic drag force D = q * S * C_D (SI).",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="dynamic_pressure", port_type=PortType.FLOAT, unit_hint="Pa"),
                PortSpec(name="reference_area", port_type=PortType.FLOAT, unit_hint="m^2"),
                PortSpec(
                    name="drag_coefficient",
                    port_type=PortType.FLOAT,
                    unit_hint="dimensionless",
                ),
            ),
            outputs=(PortSpec(name="drag_force", port_type=PortType.FLOAT, unit_hint="N"),),
            scientific_assumptions=(
                "D = q * S * C_D",
                "SI units required: dynamic_pressure [Pa], reference_area [m^2], output [N]",
                "dynamic_pressure >= 0, reference_area > 0, drag_coefficient >= 0",
            ),
        ),
        _handle_drag_force,
    )

    registry.register(
        OperationSpec(
            operation_id="fluid.reynolds_number",
            version="1.0.0",
            name="Reynolds Number",
            description="Computes Reynolds number Re = (rho * |V| * L) / mu (SI).",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="density", port_type=PortType.FLOAT, unit_hint="kg/m^3"),
                PortSpec(name="velocity", port_type=PortType.FLOAT, unit_hint="m/s"),
                PortSpec(name="characteristic_length", port_type=PortType.FLOAT, unit_hint="m"),
                PortSpec(name="dynamic_viscosity", port_type=PortType.FLOAT, unit_hint="Pa*s"),
            ),
            outputs=(
                PortSpec(
                    name="reynolds_number",
                    port_type=PortType.FLOAT,
                    unit_hint="dimensionless",
                ),
            ),
            scientific_assumptions=(
                "Re = (rho * |V| * L) / mu",
                (
                    "SI units required: density [kg/m^3], velocity [m/s], "
                    "characteristic_length [m], dynamic_viscosity [Pa*s], output [-]"
                ),
                "density >= 0, characteristic_length > 0, dynamic_viscosity > 0",
            ),
        ),
        _handle_reynolds_number,
    )

    from ewe.operations.aerospace import register_aerospace_operations
    from ewe.operations.data_processing import register_data_processing_operations
    from ewe.operations.fluid_mechanics import register_fluid_operations
    from ewe.operations.mathematics import register_mathematics_operations
    from ewe.operations.numerical import register_numerical_operations
    from ewe.operations.statistics import register_statistics_operations
    from ewe.operations.thermodynamics import register_thermodynamics_operations
    from ewe.operations.verification import register_verification_operations
    from ewe.operations.visualization import register_visualization_operations

    register_mathematics_operations(registry)
    register_numerical_operations(registry)
    register_statistics_operations(registry)
    register_aerospace_operations(registry)
    register_fluid_operations(registry)
    register_thermodynamics_operations(registry)
    register_data_processing_operations(registry)
    register_verification_operations(registry)
    register_visualization_operations(registry)


def create_default_registry(
    *,
    limits: ResourceLimits = DEFAULT_RESOURCE_LIMITS,
) -> OperationRegistry:
    """Create a new OperationRegistry populated with all built-in operations."""
    registry = OperationRegistry(limits=limits)
    register_builtin_operations(registry)
    return registry
