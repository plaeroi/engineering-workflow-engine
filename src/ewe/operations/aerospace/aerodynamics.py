"""Aerodynamic performance and coefficient operations (SI)."""

from __future__ import annotations

import math
from typing import Any

from ewe.contracts.ports import PortSpec, PortType
from ewe.operations._helpers import domain_error, require_finite
from ewe.registry.contracts import OperationCategory, OperationSpec
from ewe.registry.registry import OperationRegistry


def _handle_mach_number(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    vel = float(inputs["velocity"])
    a = float(inputs["speed_of_sound"])
    if a <= 0.0:
        raise domain_error("Speed of sound must be strictly positive.", port="speed_of_sound")
    return {"mach": require_finite(abs(vel) / a, "mach")}


def _handle_lift_coefficient(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    lift = float(inputs["lift_force"])
    q = float(inputs["dynamic_pressure"])
    area = float(inputs["reference_area"])
    if q <= 0.0:
        raise domain_error("Dynamic pressure must be > 0.", port="dynamic_pressure")
    if area <= 0.0:
        raise domain_error("Reference area must be > 0.", port="reference_area")
    return {"lift_coefficient": require_finite(lift / (q * area), "lift_coefficient")}


def _handle_drag_coefficient(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    drag = float(inputs["drag_force"])
    q = float(inputs["dynamic_pressure"])
    area = float(inputs["reference_area"])
    if drag < 0.0:
        raise domain_error("Drag force must be >= 0.", port="drag_force")
    if q <= 0.0:
        raise domain_error("Dynamic pressure must be > 0.", port="dynamic_pressure")
    if area <= 0.0:
        raise domain_error("Reference area must be > 0.", port="reference_area")
    return {"drag_coefficient": require_finite(drag / (q * area), "drag_coefficient")}


def _handle_lift_to_drag(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    lift = float(inputs["lift"])
    drag = float(inputs["drag"])
    if drag <= 0.0:
        raise domain_error("Drag (or C_D) must be strictly positive.", port="drag")
    return {"lift_to_drag": require_finite(lift / drag, "lift_to_drag")}


def _handle_aspect_ratio(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    span = float(inputs["wingspan"])
    area = float(inputs["reference_area"])
    if span <= 0.0:
        raise domain_error("Wingspan must be > 0.", port="wingspan")
    if area <= 0.0:
        raise domain_error("Reference area must be > 0.", port="reference_area")
    return {"aspect_ratio": require_finite((span * span) / area, "aspect_ratio")}


def _handle_wing_loading(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    weight = float(inputs["weight"])
    area = float(inputs["reference_area"])
    if weight <= 0.0:
        raise domain_error("Weight must be > 0.", port="weight")
    if area <= 0.0:
        raise domain_error("Reference area must be > 0.", port="reference_area")
    return {"wing_loading": require_finite(weight / area, "wing_loading")}


def _handle_induced_drag(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    cl = float(inputs["lift_coefficient"])
    ar = float(inputs["aspect_ratio"])
    e = float(inputs["oswald_efficiency"])
    if ar <= 0.0:
        raise domain_error("Aspect ratio must be > 0.", port="aspect_ratio")
    if e <= 0.0 or e > 1.0:
        raise domain_error("Oswald efficiency must be in (0, 1].", port="oswald_efficiency")
    cdi = (cl * cl) / (math.pi * e * ar)
    return {"induced_drag_coefficient": require_finite(cdi, "induced_drag_coefficient")}


def _handle_parabolic_polar(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    cd0 = float(inputs["cd0"])
    k = float(inputs["k"])
    cl = float(inputs["lift_coefficient"])
    if cd0 < 0.0:
        raise domain_error("Zero-lift drag coefficient cd0 must be >= 0.", port="cd0")
    if k < 0.0:
        raise domain_error("Induced drag factor k must be >= 0.", port="k")
    cdi = k * cl * cl
    cd = cd0 + cdi
    return {
        "drag_coefficient": require_finite(cd, "drag_coefficient"),
        "induced_drag_coefficient": require_finite(cdi, "induced_drag_coefficient"),
    }


def _handle_max_ld(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    cd0 = float(inputs["cd0"])
    k = float(inputs["k"])
    if cd0 <= 0.0:
        raise domain_error("cd0 must be > 0 for maximum L/D.", port="cd0")
    if k <= 0.0:
        raise domain_error("k must be > 0 for maximum L/D.", port="k")
    cl_opt = math.sqrt(cd0 / k)
    cd_opt = 2.0 * cd0
    ld_max = 1.0 / (2.0 * math.sqrt(cd0 * k))
    return {
        "cl_optimal": require_finite(cl_opt, "cl_optimal"),
        "cd_optimal": require_finite(cd_opt, "cd_optimal"),
        "max_lift_to_drag": require_finite(ld_max, "max_lift_to_drag"),
    }


def _handle_stall_speed(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    weight = float(inputs["weight"])
    rho = float(inputs["density"])
    area = float(inputs["reference_area"])
    cl_max = float(inputs["cl_max"])
    if weight <= 0.0:
        raise domain_error("Weight must be > 0.", port="weight")
    if rho <= 0.0:
        raise domain_error("Density must be > 0.", port="density")
    if area <= 0.0:
        raise domain_error("Reference area must be > 0.", port="reference_area")
    if cl_max <= 0.0:
        raise domain_error("Maximum lift coefficient cl_max must be > 0.", port="cl_max")
    v_stall = math.sqrt((2.0 * weight) / (rho * area * cl_max))
    return {"stall_speed": require_finite(v_stall, "stall_speed")}


def _handle_power_required(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    drag = float(inputs["drag_force"])
    vel = float(inputs["velocity"])
    if drag < 0.0:
        raise domain_error("Drag force must be >= 0.", port="drag_force")
    if vel < 0.0:
        raise domain_error("Velocity must be >= 0.", port="velocity")
    return {"power_required": require_finite(drag * vel, "power_required")}


def register_aerodynamics_operations(registry: OperationRegistry) -> None:
    """Register expanded aerodynamic operations (preserving Phase 1 ops in builtin.py)."""
    registry.register(
        OperationSpec(
            operation_id="aero.mach_number",
            version="1.0.0",
            name="Mach Number",
            description="Computes Mach number M = |V| / a.",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="velocity", port_type=PortType.FLOAT, unit_hint="m/s"),
                PortSpec(name="speed_of_sound", port_type=PortType.FLOAT, unit_hint="m/s"),
            ),
            outputs=(PortSpec(name="mach", port_type=PortType.FLOAT, unit_hint="dimensionless"),),
            formula="M = |V| / a",
        ),
        _handle_mach_number,
    )

    registry.register(
        OperationSpec(
            operation_id="aero.lift_coefficient",
            version="1.0.0",
            name="Lift Coefficient",
            description="Computes C_L = L / (q * S).",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="lift_force", port_type=PortType.FLOAT, unit_hint="N"),
                PortSpec(name="dynamic_pressure", port_type=PortType.FLOAT, unit_hint="Pa"),
                PortSpec(name="reference_area", port_type=PortType.FLOAT, unit_hint="m^2"),
            ),
            outputs=(
                PortSpec(
                    name="lift_coefficient", port_type=PortType.FLOAT, unit_hint="dimensionless"
                ),
            ),
            formula="C_L = L / (q * S)",
        ),
        _handle_lift_coefficient,
    )

    registry.register(
        OperationSpec(
            operation_id="aero.drag_coefficient",
            version="1.0.0",
            name="Drag Coefficient",
            description="Computes C_D = D / (q * S).",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="drag_force", port_type=PortType.FLOAT, unit_hint="N"),
                PortSpec(name="dynamic_pressure", port_type=PortType.FLOAT, unit_hint="Pa"),
                PortSpec(name="reference_area", port_type=PortType.FLOAT, unit_hint="m^2"),
            ),
            outputs=(
                PortSpec(
                    name="drag_coefficient", port_type=PortType.FLOAT, unit_hint="dimensionless"
                ),
            ),
            formula="C_D = D / (q * S)",
        ),
        _handle_drag_coefficient,
    )

    registry.register(
        OperationSpec(
            operation_id="aero.lift_to_drag_ratio",
            version="1.0.0",
            name="Lift-to-Drag Ratio",
            description="Computes aerodynamic efficiency L / D (or C_L / C_D).",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="lift", port_type=PortType.FLOAT),
                PortSpec(name="drag", port_type=PortType.FLOAT),
            ),
            outputs=(
                PortSpec(name="lift_to_drag", port_type=PortType.FLOAT, unit_hint="dimensionless"),
            ),
            formula="L / D",
        ),
        _handle_lift_to_drag,
    )

    registry.register(
        OperationSpec(
            operation_id="aero.wing_aspect_ratio",
            version="1.0.0",
            name="Wing Aspect Ratio",
            description="Computes AR = b^2 / S.",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="wingspan", port_type=PortType.FLOAT, unit_hint="m"),
                PortSpec(name="reference_area", port_type=PortType.FLOAT, unit_hint="m^2"),
            ),
            outputs=(
                PortSpec(name="aspect_ratio", port_type=PortType.FLOAT, unit_hint="dimensionless"),
            ),
            formula="AR = b^2 / S",
        ),
        _handle_aspect_ratio,
    )

    registry.register(
        OperationSpec(
            operation_id="aero.wing_loading",
            version="1.0.0",
            name="Wing Loading",
            description="Computes wing loading W / S.",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="weight", port_type=PortType.FLOAT, unit_hint="N"),
                PortSpec(name="reference_area", port_type=PortType.FLOAT, unit_hint="m^2"),
            ),
            outputs=(PortSpec(name="wing_loading", port_type=PortType.FLOAT, unit_hint="N/m^2"),),
            formula="W / S",
        ),
        _handle_wing_loading,
    )

    registry.register(
        OperationSpec(
            operation_id="aero.induced_drag_coefficient",
            version="1.0.0",
            name="Induced Drag Coefficient",
            description="Computes C_Di = C_L^2 / (pi * e * AR).",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(
                    name="lift_coefficient", port_type=PortType.FLOAT, unit_hint="dimensionless"
                ),
                PortSpec(name="aspect_ratio", port_type=PortType.FLOAT, unit_hint="dimensionless"),
                PortSpec(
                    name="oswald_efficiency", port_type=PortType.FLOAT, unit_hint="dimensionless"
                ),
            ),
            outputs=(
                PortSpec(
                    name="induced_drag_coefficient",
                    port_type=PortType.FLOAT,
                    unit_hint="dimensionless",
                ),
            ),
            formula="C_Di = C_L^2 / (pi * e * AR)",
        ),
        _handle_induced_drag,
    )

    registry.register(
        OperationSpec(
            operation_id="aero.parabolic_drag_polar",
            version="1.0.0",
            name="Parabolic Drag Polar",
            description="Computes C_D = C_D0 + k * C_L^2.",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="cd0", port_type=PortType.FLOAT, unit_hint="dimensionless"),
                PortSpec(name="k", port_type=PortType.FLOAT, unit_hint="dimensionless"),
                PortSpec(
                    name="lift_coefficient", port_type=PortType.FLOAT, unit_hint="dimensionless"
                ),
            ),
            outputs=(
                PortSpec(
                    name="drag_coefficient", port_type=PortType.FLOAT, unit_hint="dimensionless"
                ),
                PortSpec(
                    name="induced_drag_coefficient",
                    port_type=PortType.FLOAT,
                    unit_hint="dimensionless",
                ),
            ),
            formula="C_D = C_D0 + k * C_L^2",
        ),
        _handle_parabolic_polar,
    )

    registry.register(
        OperationSpec(
            operation_id="aero.max_lift_to_drag",
            version="1.0.0",
            name="Maximum Lift-to-Drag Condition",
            description="Computes optimal C_L, C_D, and (L/D)_max for a parabolic drag polar.",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="cd0", port_type=PortType.FLOAT, unit_hint="dimensionless"),
                PortSpec(name="k", port_type=PortType.FLOAT, unit_hint="dimensionless"),
            ),
            outputs=(
                PortSpec(name="cl_optimal", port_type=PortType.FLOAT, unit_hint="dimensionless"),
                PortSpec(name="cd_optimal", port_type=PortType.FLOAT, unit_hint="dimensionless"),
                PortSpec(
                    name="max_lift_to_drag", port_type=PortType.FLOAT, unit_hint="dimensionless"
                ),
            ),
            formula="C_L* = sqrt(C_D0/k), (L/D)_max = 1/(2*sqrt(C_D0*k))",
        ),
        _handle_max_ld,
    )

    registry.register(
        OperationSpec(
            operation_id="aero.stall_speed",
            version="1.0.0",
            name="Stall Speed Estimation",
            description="Computes steady level-flight stall speed V_stall = sqrt(2*W / (rho * S * C_Lmax)).",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="weight", port_type=PortType.FLOAT, unit_hint="N"),
                PortSpec(name="density", port_type=PortType.FLOAT, unit_hint="kg/m^3"),
                PortSpec(name="reference_area", port_type=PortType.FLOAT, unit_hint="m^2"),
                PortSpec(name="cl_max", port_type=PortType.FLOAT, unit_hint="dimensionless"),
            ),
            outputs=(PortSpec(name="stall_speed", port_type=PortType.FLOAT, unit_hint="m/s"),),
            formula="V_stall = sqrt(2*W / (rho * S * C_Lmax))",
        ),
        _handle_stall_speed,
    )

    registry.register(
        OperationSpec(
            operation_id="aero.power_required",
            version="1.0.0",
            name="Aerodynamic Power Required",
            description="Computes steady level-flight power required P_req = D * V.",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="drag_force", port_type=PortType.FLOAT, unit_hint="N"),
                PortSpec(name="velocity", port_type=PortType.FLOAT, unit_hint="m/s"),
            ),
            outputs=(PortSpec(name="power_required", port_type=PortType.FLOAT, unit_hint="W"),),
            formula="P_req = D * V",
        ),
        _handle_power_required,
    )
