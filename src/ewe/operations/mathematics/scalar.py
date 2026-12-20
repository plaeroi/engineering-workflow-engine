"""Scalar engineering mathematics operations."""

from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, model_validator

from ewe.contracts.ports import PortSpec, PortType
from ewe.operations._helpers import domain_error, require_finite
from ewe.registry.contracts import OperationCategory, OperationSpec
from ewe.registry.registry import OperationRegistry


class AngleUnitConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    angle_unit: Literal["rad", "deg"] = "rad"


class AngleConvertConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    from_unit: Literal["deg", "rad"] = "deg"
    to_unit: Literal["deg", "rad"] = "rad"


class BoundedNormalizeConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    min_value: float
    max_value: float
    clamp: bool = False

    @model_validator(mode="after")
    def _validate_bounds(self) -> BoundedNormalizeConfig:
        if not math.isfinite(self.min_value) or not math.isfinite(self.max_value):
            raise ValueError("min_value and max_value must be finite.")
        if self.max_value <= self.min_value:
            raise ValueError("max_value must be strictly greater than min_value.")
        return self


def _to_radians(angle: float, unit: str) -> float:
    return math.radians(angle) if unit == "deg" else angle


def _handle_abs(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    return {"result": require_finite(abs(float(inputs["x"])), "result")}


def _handle_power(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    base = float(inputs["base"])
    exp = float(inputs["exponent"])
    if base == 0.0 and exp < 0.0:
        raise domain_error("Zero raised to a negative exponent is undefined.", port="base")
    if base < 0.0 and not exp.is_integer():
        raise domain_error(
            "Negative base with non-integer exponent produces complex result.",
            port="exponent",
        )
    try:
        res = math.pow(base, exp)
    except (OverflowError, ValueError) as exc:
        raise domain_error(f"Power evaluation failed: {exc}") from exc
    return {"result": require_finite(res, "result")}


def _handle_sqrt(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    x = float(inputs["x"])
    if x < 0.0:
        raise domain_error("Square root requires x >= 0.", port="x")
    return {"result": require_finite(math.sqrt(x), "result")}


def _handle_exp(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    x = float(inputs["x"])
    if x > 709.782712893384:
        raise domain_error("Exponential overflow: x exceeds IEEE-754 float64 domain.", port="x")
    return {"result": require_finite(math.exp(x), "result")}


def _handle_ln(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    x = float(inputs["x"])
    if x <= 0.0:
        raise domain_error("Natural logarithm requires x > 0.", port="x")
    return {"result": require_finite(math.log(x), "result")}


def _handle_log10(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    x = float(inputs["x"])
    if x <= 0.0:
        raise domain_error("Base-10 logarithm requires x > 0.", port="x")
    return {"result": require_finite(math.log10(x), "result")}


def _handle_sin(inputs: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    rad = _to_radians(float(inputs["angle"]), cfg["angle_unit"])
    return {"result": require_finite(math.sin(rad), "result")}


def _handle_cos(inputs: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    rad = _to_radians(float(inputs["angle"]), cfg["angle_unit"])
    return {"result": require_finite(math.cos(rad), "result")}


def _handle_tan(inputs: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    rad = _to_radians(float(inputs["angle"]), cfg["angle_unit"])
    cos_val = math.cos(rad)
    if abs(cos_val) < 1e-15:
        raise domain_error("Tangent is undefined near odd multiples of pi/2.", port="angle")
    return {"result": require_finite(math.tan(rad), "result")}


def _handle_angle_convert(inputs: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    val = float(inputs["angle"])
    f_u, t_u = cfg["from_unit"], cfg["to_unit"]
    if f_u == t_u:
        res = val
    elif f_u == "deg" and t_u == "rad":
        res = math.radians(val)
    else:
        res = math.degrees(val)
    return {"result": require_finite(res, "result")}


def _handle_bounded_normalize(inputs: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    x = float(inputs["x"])
    lo = float(cfg["min_value"])
    hi = float(cfg["max_value"])
    norm = (x - lo) / (hi - lo)
    if cfg["clamp"]:
        norm = max(0.0, min(1.0, norm))
    return {"result": require_finite(norm, "result")}


def register_scalar_math_operations(registry: OperationRegistry) -> None:
    """Register scalar mathematics operations."""
    registry.register(
        OperationSpec(
            operation_id="math.abs",
            version="1.0.0",
            name="Absolute Value",
            description="Computes |x|.",
            category=OperationCategory.MATHEMATICS,
            inputs=(PortSpec(name="x", port_type=PortType.FLOAT, shape="scalar"),),
            outputs=(PortSpec(name="result", port_type=PortType.FLOAT, shape="scalar"),),
            formula="|x|",
            domain_description="All finite real numbers.",
        ),
        _handle_abs,
    )

    registry.register(
        OperationSpec(
            operation_id="math.power",
            version="1.0.0",
            name="Power",
            description="Computes base ** exponent with real-domain checks.",
            category=OperationCategory.MATHEMATICS,
            inputs=(
                PortSpec(name="base", port_type=PortType.FLOAT, shape="scalar"),
                PortSpec(name="exponent", port_type=PortType.FLOAT, shape="scalar"),
            ),
            outputs=(PortSpec(name="result", port_type=PortType.FLOAT, shape="scalar"),),
            formula="base ^ exponent",
            domain_description="Real-valued finite outputs; rejects 0^(negative) and negative^(non-integer).",
        ),
        _handle_power,
    )

    registry.register(
        OperationSpec(
            operation_id="math.sqrt",
            version="1.0.0",
            name="Square Root",
            description="Computes principal square root sqrt(x) for x >= 0.",
            category=OperationCategory.MATHEMATICS,
            inputs=(
                PortSpec(
                    name="x",
                    port_type=PortType.FLOAT,
                    shape="scalar",
                    domain_constraint=">= 0",
                ),
            ),
            outputs=(PortSpec(name="result", port_type=PortType.FLOAT, shape="scalar"),),
            formula="sqrt(x)",
            domain_description="x >= 0",
        ),
        _handle_sqrt,
    )

    registry.register(
        OperationSpec(
            operation_id="math.exp",
            version="1.0.0",
            name="Exponential",
            description="Computes e^x with overflow protection.",
            category=OperationCategory.MATHEMATICS,
            inputs=(PortSpec(name="x", port_type=PortType.FLOAT, shape="scalar"),),
            outputs=(PortSpec(name="result", port_type=PortType.FLOAT, shape="scalar"),),
            formula="exp(x)",
            domain_description="x <= 709.78 (IEEE-754 float64)",
        ),
        _handle_exp,
    )

    registry.register(
        OperationSpec(
            operation_id="math.ln",
            version="1.0.0",
            name="Natural Logarithm",
            description="Computes ln(x) for x > 0.",
            category=OperationCategory.MATHEMATICS,
            inputs=(
                PortSpec(
                    name="x",
                    port_type=PortType.FLOAT,
                    shape="scalar",
                    domain_constraint="> 0",
                ),
            ),
            outputs=(PortSpec(name="result", port_type=PortType.FLOAT, shape="scalar"),),
            formula="ln(x)",
            domain_description="x > 0",
        ),
        _handle_ln,
    )

    registry.register(
        OperationSpec(
            operation_id="math.log10",
            version="1.0.0",
            name="Base-10 Logarithm",
            description="Computes log10(x) for x > 0.",
            category=OperationCategory.MATHEMATICS,
            inputs=(
                PortSpec(
                    name="x",
                    port_type=PortType.FLOAT,
                    shape="scalar",
                    domain_constraint="> 0",
                ),
            ),
            outputs=(PortSpec(name="result", port_type=PortType.FLOAT, shape="scalar"),),
            formula="log10(x)",
            domain_description="x > 0",
        ),
        _handle_log10,
    )

    for op_id, op_name, handler, formula, dom in (
        ("math.sin", "Sine", _handle_sin, "sin(theta)", "All finite angles"),
        ("math.cos", "Cosine", _handle_cos, "cos(theta)", "All finite angles"),
        (
            "math.tan",
            "Tangent",
            _handle_tan,
            "tan(theta)",
            "Finite angles where |cos(theta)| >= 1e-15",
        ),
    ):
        registry.register(
            OperationSpec(
                operation_id=op_id,
                version="1.0.0",
                name=op_name,
                description=f"Computes {op_name.lower()} with explicit angle_unit convention ('rad' or 'deg').",
                category=OperationCategory.MATHEMATICS,
                inputs=(PortSpec(name="angle", port_type=PortType.FLOAT, shape="scalar"),),
                outputs=(PortSpec(name="result", port_type=PortType.FLOAT, shape="scalar"),),
                formula=formula,
                domain_description=dom,
                scientific_assumptions=("Explicit angle_unit config: 'rad' (default) or 'deg'",),
            ),
            handler,
            config_model=AngleUnitConfig,
        )

    registry.register(
        OperationSpec(
            operation_id="math.angle_convert",
            version="1.0.0",
            name="Angle Conversion",
            description="Converts an angle between degrees and radians.",
            category=OperationCategory.MATHEMATICS,
            inputs=(PortSpec(name="angle", port_type=PortType.FLOAT, shape="scalar"),),
            outputs=(PortSpec(name="result", port_type=PortType.FLOAT, shape="scalar"),),
            formula="rad = deg * pi / 180",
            domain_description="All finite angles.",
        ),
        _handle_angle_convert,
        config_model=AngleConvertConfig,
    )

    registry.register(
        OperationSpec(
            operation_id="math.bounded_normalize",
            version="1.0.0",
            name="Bounded Normalization",
            description="Computes (x - min_value) / (max_value - min_value) with optional clamping.",
            category=OperationCategory.MATHEMATICS,
            inputs=(PortSpec(name="x", port_type=PortType.FLOAT, shape="scalar"),),
            outputs=(PortSpec(name="result", port_type=PortType.FLOAT, shape="scalar"),),
            formula="(x - min) / (max - min)",
            domain_description="max_value > min_value",
        ),
        _handle_bounded_normalize,
        config_model=BoundedNormalizeConfig,
    )
