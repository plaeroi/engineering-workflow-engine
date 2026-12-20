"""Vector engineering mathematics operations."""

from __future__ import annotations

import math
from typing import Any

from ewe.contracts.ports import PortSpec, PortType
from ewe.operations._helpers import domain_error, require_finite
from ewe.registry.contracts import OperationCategory, OperationSpec
from ewe.registry.registry import OperationRegistry


def _require_same_length(a: list[float], b: list[float]) -> None:
    if len(a) != len(b):
        raise domain_error(
            f"Vector dimension mismatch: {len(a)} != {len(b)}.",
            port="b",
        )


def _norm(v: list[float]) -> float:
    return require_finite(math.hypot(*v), "magnitude")


def _handle_vector_add(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    a: list[float] = inputs["a"]
    b: list[float] = inputs["b"]
    _require_same_length(a, b)
    return {"result": [require_finite(x + y, "result") for x, y in zip(a, b, strict=True)]}


def _handle_vector_subtract(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    a: list[float] = inputs["a"]
    b: list[float] = inputs["b"]
    _require_same_length(a, b)
    return {"result": [require_finite(x - y, "result") for x, y in zip(a, b, strict=True)]}


def _handle_vector_dot(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    a: list[float] = inputs["a"]
    b: list[float] = inputs["b"]
    _require_same_length(a, b)
    return {"result": require_finite(math.fsum(x * y for x, y in zip(a, b, strict=True)), "result")}


def _handle_vector_cross(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    a: list[float] = inputs["a"]
    b: list[float] = inputs["b"]
    if len(a) != 3 or len(b) != 3:
        raise domain_error(
            f"Cross product requires 3D vectors, got lengths {len(a)} and {len(b)}.",
            port="a",
        )
    cx = require_finite(a[1] * b[2] - a[2] * b[1], "result")
    cy = require_finite(a[2] * b[0] - a[0] * b[2], "result")
    cz = require_finite(a[0] * b[1] - a[1] * b[0], "result")
    return {"result": [cx, cy, cz]}


def _handle_vector_magnitude(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    v: list[float] = inputs["v"]
    return {"magnitude": _norm(v)}


def _handle_vector_normalize(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    v: list[float] = inputs["v"]
    mag = _norm(v)
    if mag == 0.0:
        raise domain_error("Cannot normalize a zero-magnitude vector.", port="v")
    return {"unit_vector": [require_finite(x / mag, "unit_vector") for x in v]}


def _handle_vector_angle(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    a: list[float] = inputs["a"]
    b: list[float] = inputs["b"]
    _require_same_length(a, b)
    na = _norm(a)
    nb = _norm(b)
    if na == 0.0 or nb == 0.0:
        raise domain_error("Angle is undefined for zero-magnitude vectors.", port="a")
    cos_theta = math.fsum(x * y for x, y in zip(a, b, strict=True)) / (na * nb)
    cos_clamped = max(-1.0, min(1.0, cos_theta))
    rad = math.acos(cos_clamped)
    return {
        "angle_rad": require_finite(rad, "angle_rad"),
        "angle_deg": require_finite(math.degrees(rad), "angle_deg"),
    }


def _handle_vector_projection(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    a: list[float] = inputs["a"]
    b: list[float] = inputs["b"]
    _require_same_length(a, b)
    nb_sq = math.fsum(y * y for y in b)
    if nb_sq == 0.0:
        raise domain_error("Cannot project onto a zero-magnitude vector.", port="b")
    scale = math.fsum(x * y for x, y in zip(a, b, strict=True)) / nb_sq
    return {"projection": [require_finite(scale * y, "projection") for y in b]}


def _handle_point_distance(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    a: list[float] = inputs["a"]
    b: list[float] = inputs["b"]
    _require_same_length(a, b)
    dist = math.hypot(*(x - y for x, y in zip(a, b, strict=True)))
    return {"distance": require_finite(dist, "distance")}


def register_vector_math_operations(registry: OperationRegistry) -> None:
    """Register vector mathematics operations."""
    vec_in = PortSpec(name="v", port_type=PortType.BOUNDED_ARRAY, min_length=1, shape="vector")
    a_in = PortSpec(name="a", port_type=PortType.BOUNDED_ARRAY, min_length=1, shape="vector")
    b_in = PortSpec(name="b", port_type=PortType.BOUNDED_ARRAY, min_length=1, shape="vector")

    for op_id, name, desc, handler, formula in (
        ("math.vector_add", "Vector Addition", "Computes a + b.", _handle_vector_add, "a + b"),
        (
            "math.vector_subtract",
            "Vector Subtraction",
            "Computes a - b.",
            _handle_vector_subtract,
            "a - b",
        ),
    ):
        registry.register(
            OperationSpec(
                operation_id=op_id,
                version="1.0.0",
                name=name,
                description=desc,
                category=OperationCategory.MATHEMATICS,
                inputs=(a_in, b_in),
                outputs=(
                    PortSpec(name="result", port_type=PortType.BOUNDED_ARRAY, shape="vector"),
                ),
                formula=formula,
                domain_description="Non-empty vectors of equal length.",
            ),
            handler,
        )

    registry.register(
        OperationSpec(
            operation_id="math.vector_dot",
            version="1.0.0",
            name="Vector Dot Product",
            description="Computes Euclidean dot product a . b.",
            category=OperationCategory.MATHEMATICS,
            inputs=(a_in, b_in),
            outputs=(PortSpec(name="result", port_type=PortType.FLOAT, shape="scalar"),),
            formula="sum(a_i * b_i)",
            domain_description="Non-empty vectors of equal length.",
        ),
        _handle_vector_dot,
    )

    registry.register(
        OperationSpec(
            operation_id="math.vector_cross",
            version="1.0.0",
            name="Vector Cross Product (3D)",
            description="Computes 3D cross product a x b.",
            category=OperationCategory.MATHEMATICS,
            inputs=(
                PortSpec(
                    name="a",
                    port_type=PortType.BOUNDED_ARRAY,
                    min_length=3,
                    max_length=3,
                    shape="vector",
                ),
                PortSpec(
                    name="b",
                    port_type=PortType.BOUNDED_ARRAY,
                    min_length=3,
                    max_length=3,
                    shape="vector",
                ),
            ),
            outputs=(PortSpec(name="result", port_type=PortType.BOUNDED_ARRAY, shape="vector"),),
            formula="a x b",
            domain_description="3-element finite vectors.",
        ),
        _handle_vector_cross,
    )

    registry.register(
        OperationSpec(
            operation_id="math.vector_magnitude",
            version="1.0.0",
            name="Vector Magnitude",
            description="Computes Euclidean L2 norm ||v||_2 using math.hypot.",
            category=OperationCategory.MATHEMATICS,
            inputs=(vec_in,),
            outputs=(PortSpec(name="magnitude", port_type=PortType.FLOAT, shape="scalar"),),
            formula="sqrt(sum(v_i^2))",
            domain_description="Non-empty finite vector.",
        ),
        _handle_vector_magnitude,
    )

    registry.register(
        OperationSpec(
            operation_id="math.vector_normalize",
            version="1.0.0",
            name="Vector Normalization",
            description="Computes unit vector v / ||v||_2.",
            category=OperationCategory.MATHEMATICS,
            inputs=(vec_in,),
            outputs=(
                PortSpec(name="unit_vector", port_type=PortType.BOUNDED_ARRAY, shape="vector"),
            ),
            formula="v / ||v||_2",
            domain_description="Non-zero finite vector.",
        ),
        _handle_vector_normalize,
    )

    registry.register(
        OperationSpec(
            operation_id="math.vector_angle",
            version="1.0.0",
            name="Angle Between Vectors",
            description="Computes angle between non-zero vectors a and b in radians and degrees.",
            category=OperationCategory.MATHEMATICS,
            inputs=(a_in, b_in),
            outputs=(
                PortSpec(name="angle_rad", port_type=PortType.FLOAT, unit_hint="rad"),
                PortSpec(name="angle_deg", port_type=PortType.FLOAT, unit_hint="deg"),
            ),
            formula="arccos((a . b) / (||a|| ||b||))",
            domain_description="Non-zero vectors of equal length.",
        ),
        _handle_vector_angle,
    )

    registry.register(
        OperationSpec(
            operation_id="math.vector_projection",
            version="1.0.0",
            name="Vector Projection",
            description="Projects vector a onto non-zero vector b.",
            category=OperationCategory.MATHEMATICS,
            inputs=(a_in, b_in),
            outputs=(
                PortSpec(name="projection", port_type=PortType.BOUNDED_ARRAY, shape="vector"),
            ),
            formula="((a . b) / (b . b)) * b",
            domain_description="Equal-length vectors with ||b|| > 0.",
        ),
        _handle_vector_projection,
    )

    registry.register(
        OperationSpec(
            operation_id="math.point_distance",
            version="1.0.0",
            name="Euclidean Point Distance",
            description="Computes Euclidean distance ||a - b||_2 between two points.",
            category=OperationCategory.MATHEMATICS,
            inputs=(a_in, b_in),
            outputs=(PortSpec(name="distance", port_type=PortType.FLOAT, shape="scalar"),),
            formula="||a - b||_2",
            domain_description="Equal-length coordinate vectors.",
        ),
        _handle_point_distance,
    )
