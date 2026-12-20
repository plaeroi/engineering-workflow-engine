"""Isentropic compressible flow operations (calorically perfect ideal gas)."""

from __future__ import annotations

import math
from typing import Any

from ewe.contracts.ports import PortSpec, PortType
from ewe.operations._helpers import domain_error, require_finite
from ewe.registry.contracts import OperationCategory, OperationSpec
from ewe.registry.registry import OperationRegistry


def _validate_mach_gamma(mach: float, gamma: float) -> None:
    if mach < 0.0:
        raise domain_error("Mach number must be non-negative.", port="mach")
    if gamma <= 1.0:
        raise domain_error("Specific heat ratio gamma must be > 1.0.", port="gamma")


def _handle_isentropic_ratios(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    mach = float(inputs["mach"])
    gamma = float(inputs["gamma"])
    _validate_mach_gamma(mach, gamma)

    t0_t = 1.0 + 0.5 * (gamma - 1.0) * mach * mach
    p0_p = math.pow(t0_t, gamma / (gamma - 1.0))
    rho0_rho = math.pow(t0_t, 1.0 / (gamma - 1.0))
    return {
        "t0_over_t": require_finite(t0_t, "t0_over_t"),
        "p0_over_p": require_finite(p0_p, "p0_over_p"),
        "rho0_over_rho": require_finite(rho0_rho, "rho0_over_rho"),
        "t_over_t0": require_finite(1.0 / t0_t, "t_over_t0"),
        "p_over_p0": require_finite(1.0 / p0_p, "p_over_p0"),
        "rho_over_rho0": require_finite(1.0 / rho0_rho, "rho_over_rho0"),
    }


def _handle_isentropic_stagnation(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    mach = float(inputs["mach"])
    gamma = float(inputs["gamma"])
    _validate_mach_gamma(mach, gamma)
    t_s = float(inputs["static_temperature_k"])
    p_s = float(inputs["static_pressure_pa"])
    rho_s = float(inputs["static_density_kg_m3"])
    if t_s <= 0.0:
        raise domain_error("Static temperature must be > 0 K.", port="static_temperature_k")
    if p_s <= 0.0:
        raise domain_error("Static pressure must be > 0 Pa.", port="static_pressure_pa")
    if rho_s <= 0.0:
        raise domain_error("Static density must be > 0 kg/m^3.", port="static_density_kg_m3")

    t0_t = 1.0 + 0.5 * (gamma - 1.0) * mach * mach
    p0_p = math.pow(t0_t, gamma / (gamma - 1.0))
    rho0_rho = math.pow(t0_t, 1.0 / (gamma - 1.0))
    return {
        "stagnation_temperature_k": require_finite(t_s * t0_t, "stagnation_temperature_k"),
        "stagnation_pressure_pa": require_finite(p_s * p0_p, "stagnation_pressure_pa"),
        "stagnation_density_kg_m3": require_finite(rho_s * rho0_rho, "stagnation_density_kg_m3"),
    }


def _handle_isentropic_area_ratio(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    mach = float(inputs["mach"])
    gamma = float(inputs["gamma"])
    _validate_mach_gamma(mach, gamma)
    if mach <= 0.0:
        raise domain_error("Isentropic area ratio A/A* requires Mach > 0.", port="mach")
    gp1 = gamma + 1.0
    gm1 = gamma - 1.0
    term = (2.0 / gp1) * (1.0 + 0.5 * gm1 * mach * mach)
    exponent = gp1 / (2.0 * gm1)
    area_ratio = (1.0 / mach) * math.pow(term, exponent)
    return {"area_ratio": require_finite(area_ratio, "area_ratio")}


def register_compressible_operations(registry: OperationRegistry) -> None:
    """Register isentropic compressible flow operations."""
    gamma_port = PortSpec(
        name="gamma",
        port_type=PortType.FLOAT,
        required=False,
        has_default=True,
        default_value=1.4,
        unit_hint="dimensionless",
        domain_constraint="> 1.0",
    )
    mach_port = PortSpec(
        name="mach",
        port_type=PortType.FLOAT,
        unit_hint="dimensionless",
        domain_constraint=">= 0.0",
    )
    assumptions = (
        "Steady, adiabatic, frictionless (isentropic) calorically perfect ideal gas flow",
        "Not valid across shock waves or viscous boundary layers",
    )

    registry.register(
        OperationSpec(
            operation_id="aero.isentropic_ratios",
            version="1.0.0",
            name="Isentropic Flow Ratios",
            description="Computes T0/T, P0/P, rho0/rho and their inverses for a given Mach number.",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(mach_port, gamma_port),
            outputs=(
                PortSpec(name="t0_over_t", port_type=PortType.FLOAT),
                PortSpec(name="p0_over_p", port_type=PortType.FLOAT),
                PortSpec(name="rho0_over_rho", port_type=PortType.FLOAT),
                PortSpec(name="t_over_t0", port_type=PortType.FLOAT),
                PortSpec(name="p_over_p0", port_type=PortType.FLOAT),
                PortSpec(name="rho_over_rho0", port_type=PortType.FLOAT),
            ),
            scientific_assumptions=assumptions,
        ),
        _handle_isentropic_ratios,
    )

    registry.register(
        OperationSpec(
            operation_id="aero.isentropic_stagnation",
            version="1.0.0",
            name="Isentropic Stagnation Properties",
            description="Computes stagnation T0, P0, and rho0 from static conditions and Mach number.",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                mach_port,
                PortSpec(name="static_temperature_k", port_type=PortType.FLOAT, unit_hint="K"),
                PortSpec(name="static_pressure_pa", port_type=PortType.FLOAT, unit_hint="Pa"),
                PortSpec(name="static_density_kg_m3", port_type=PortType.FLOAT, unit_hint="kg/m^3"),
                gamma_port,
            ),
            outputs=(
                PortSpec(name="stagnation_temperature_k", port_type=PortType.FLOAT, unit_hint="K"),
                PortSpec(name="stagnation_pressure_pa", port_type=PortType.FLOAT, unit_hint="Pa"),
                PortSpec(
                    name="stagnation_density_kg_m3", port_type=PortType.FLOAT, unit_hint="kg/m^3"
                ),
            ),
            scientific_assumptions=assumptions,
        ),
        _handle_isentropic_stagnation,
    )

    registry.register(
        OperationSpec(
            operation_id="aero.isentropic_area_ratio",
            version="1.0.0",
            name="Isentropic Area Ratio (A/A*)",
            description="Computes quasi-1D isentropic area ratio A/A* for Mach > 0.",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(
                    name="mach",
                    port_type=PortType.FLOAT,
                    unit_hint="dimensionless",
                    domain_constraint="> 0.0",
                ),
                gamma_port,
            ),
            outputs=(PortSpec(name="area_ratio", port_type=PortType.FLOAT),),
            scientific_assumptions=assumptions,
        ),
        _handle_isentropic_area_ratio,
    )
