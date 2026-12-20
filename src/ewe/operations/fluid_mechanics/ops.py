"""Fluid mechanics operations (SI units, explicit assumptions and validity ranges)."""

from __future__ import annotations

import math
from typing import Any

from ewe.contracts.ports import PortSpec, PortType
from ewe.operations._helpers import domain_error, require_finite
from ewe.registry.contracts import OperationCategory, OperationSpec
from ewe.registry.registry import OperationRegistry


def _handle_volumetric_flow(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    area = float(inputs["area"])
    vel = float(inputs["velocity"])
    if area <= 0.0:
        raise domain_error("Cross-sectional area must be > 0.", port="area")
    if vel < 0.0:
        raise domain_error("Mean velocity must be >= 0.", port="velocity")
    return {"volumetric_flow_rate": require_finite(area * vel, "volumetric_flow_rate")}


def _handle_mass_flow(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    rho = float(inputs["density"])
    q = float(inputs["volumetric_flow_rate"])
    if rho < 0.0:
        raise domain_error("Density must be >= 0.", port="density")
    if q < 0.0:
        raise domain_error("Volumetric flow rate must be >= 0.", port="volumetric_flow_rate")
    return {"mass_flow_rate": require_finite(rho * q, "mass_flow_rate")}


def _handle_continuity(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    rho1 = float(inputs["density_1"])
    a1 = float(inputs["area_1"])
    v1 = float(inputs["velocity_1"])
    rho2 = float(inputs["density_2"])
    a2 = float(inputs["area_2"])
    for name, val in (
        ("density_1", rho1),
        ("area_1", a1),
        ("density_2", rho2),
        ("area_2", a2),
    ):
        if val <= 0.0:
            raise domain_error(f"{name} must be > 0.", port=name)
    v2 = (rho1 * a1 * v1) / (rho2 * a2)
    return {"velocity_2": require_finite(v2, "velocity_2")}


def _handle_hydraulic_diameter(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    area = float(inputs["area"])
    pw = float(inputs["wetted_perimeter"])
    if area <= 0.0:
        raise domain_error("Area must be > 0.", port="area")
    if pw <= 0.0:
        raise domain_error("Wetted perimeter must be > 0.", port="wetted_perimeter")
    return {"hydraulic_diameter": require_finite(4.0 * area / pw, "hydraulic_diameter")}


def _handle_kinematic_viscosity(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    mu = float(inputs["dynamic_viscosity"])
    rho = float(inputs["density"])
    if mu < 0.0:
        raise domain_error("Dynamic viscosity must be >= 0.", port="dynamic_viscosity")
    if rho <= 0.0:
        raise domain_error("Density must be > 0.", port="density")
    return {"kinematic_viscosity": require_finite(mu / rho, "kinematic_viscosity")}


def _handle_froude(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    vel = float(inputs["velocity"])
    g = float(inputs["gravity"])
    length = float(inputs["characteristic_length"])
    if g <= 0.0:
        raise domain_error("Gravity must be > 0.", port="gravity")
    if length <= 0.0:
        raise domain_error("Characteristic length must be > 0.", port="characteristic_length")
    return {"froude_number": require_finite(abs(vel) / math.sqrt(g * length), "froude_number")}


def _handle_weber(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    rho = float(inputs["density"])
    vel = float(inputs["velocity"])
    length = float(inputs["characteristic_length"])
    sigma = float(inputs["surface_tension"])
    if rho < 0.0:
        raise domain_error("Density must be >= 0.", port="density")
    if length <= 0.0:
        raise domain_error("Characteristic length must be > 0.", port="characteristic_length")
    if sigma <= 0.0:
        raise domain_error("Surface tension must be > 0.", port="surface_tension")
    return {"weber_number": require_finite((rho * vel * vel * length) / sigma, "weber_number")}


def _handle_strouhal(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    freq = float(inputs["frequency"])
    length = float(inputs["characteristic_length"])
    vel = float(inputs["velocity"])
    if freq < 0.0:
        raise domain_error("Frequency must be >= 0.", port="frequency")
    if length <= 0.0:
        raise domain_error("Characteristic length must be > 0.", port="characteristic_length")
    if vel == 0.0:
        raise domain_error("Velocity must be non-zero.", port="velocity")
    return {"strouhal_number": require_finite((freq * length) / abs(vel), "strouhal_number")}


def _handle_prandtl(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    cp = float(inputs["specific_heat_cp"])
    mu = float(inputs["dynamic_viscosity"])
    k = float(inputs["thermal_conductivity"])
    if cp <= 0.0:
        raise domain_error("Specific heat cp must be > 0.", port="specific_heat_cp")
    if mu < 0.0:
        raise domain_error("Dynamic viscosity must be >= 0.", port="dynamic_viscosity")
    if k <= 0.0:
        raise domain_error("Thermal conductivity must be > 0.", port="thermal_conductivity")
    return {"prandtl_number": require_finite((cp * mu) / k, "prandtl_number")}


def _handle_nusselt(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    h = float(inputs["heat_transfer_coeff"])
    length = float(inputs["characteristic_length"])
    k = float(inputs["thermal_conductivity"])
    if h < 0.0:
        raise domain_error("Heat transfer coefficient must be >= 0.", port="heat_transfer_coeff")
    if length <= 0.0:
        raise domain_error("Characteristic length must be > 0.", port="characteristic_length")
    if k <= 0.0:
        raise domain_error("Thermal conductivity must be > 0.", port="thermal_conductivity")
    return {"nusselt_number": require_finite((h * length) / k, "nusselt_number")}


def _handle_peclet(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    re = float(inputs["reynolds_number"])
    pr = float(inputs["prandtl_number"])
    if re < 0.0:
        raise domain_error("Reynolds number must be >= 0.", port="reynolds_number")
    if pr < 0.0:
        raise domain_error("Prandtl number must be >= 0.", port="prandtl_number")
    return {"peclet_number": require_finite(re * pr, "peclet_number")}


def _handle_bernoulli(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    p1 = float(inputs["pressure_1"])
    v1 = float(inputs["velocity_1"])
    z1 = float(inputs["elevation_1"])
    v2 = float(inputs["velocity_2"])
    z2 = float(inputs["elevation_2"])
    rho = float(inputs["density"])
    g = float(inputs["gravity"])
    if rho <= 0.0:
        raise domain_error("Density must be > 0.", port="density")
    if g < 0.0:
        raise domain_error("Gravity must be >= 0.", port="gravity")
    p2 = p1 + 0.5 * rho * (v1 * v1 - v2 * v2) + rho * g * (z1 - z2)
    return {"pressure_2": require_finite(p2, "pressure_2")}


def _handle_laminar_friction(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    re = float(inputs["reynolds_number"])
    if re <= 0.0 or re > 2300.0:
        raise domain_error(
            f"Laminar circular-pipe friction model requires 0 < Re <= 2300 (got {re}).",
            port="reynolds_number",
        )
    darcy = 64.0 / re
    fanning = 16.0 / re
    return {
        "darcy_friction_factor": require_finite(darcy, "darcy_friction_factor"),
        "fanning_friction_factor": require_finite(fanning, "fanning_friction_factor"),
    }


def _handle_darcy_weisbach(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    fd = float(inputs["darcy_friction_factor"])
    length = float(inputs["length"])
    diam = float(inputs["diameter"])
    rho = float(inputs["density"])
    vel = float(inputs["velocity"])
    if fd < 0.0:
        raise domain_error("Darcy friction factor must be >= 0.", port="darcy_friction_factor")
    if length < 0.0:
        raise domain_error("Pipe length must be >= 0.", port="length")
    if diam <= 0.0:
        raise domain_error("Pipe diameter must be > 0.", port="diameter")
    if rho < 0.0:
        raise domain_error("Density must be >= 0.", port="density")
    dp = fd * (length / diam) * 0.5 * rho * vel * vel
    return {"pressure_loss_pa": require_finite(dp, "pressure_loss_pa")}


def register_fluid_operations(registry: OperationRegistry) -> None:
    """Register fluid mechanics operations."""
    g_default = PortSpec(
        name="gravity",
        port_type=PortType.FLOAT,
        required=False,
        has_default=True,
        default_value=9.80665,
        unit_hint="m/s^2",
    )

    registry.register(
        OperationSpec(
            operation_id="fluid.volumetric_flow_rate",
            version="1.0.0",
            name="Volumetric Flow Rate",
            description="Computes Q = A * V.",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="area", port_type=PortType.FLOAT, unit_hint="m^2"),
                PortSpec(name="velocity", port_type=PortType.FLOAT, unit_hint="m/s"),
            ),
            outputs=(
                PortSpec(name="volumetric_flow_rate", port_type=PortType.FLOAT, unit_hint="m^3/s"),
            ),
            formula="Q = A * V",
        ),
        _handle_volumetric_flow,
    )

    registry.register(
        OperationSpec(
            operation_id="fluid.mass_flow_rate",
            version="1.0.0",
            name="Mass Flow Rate",
            description="Computes m_dot = rho * Q.",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="density", port_type=PortType.FLOAT, unit_hint="kg/m^3"),
                PortSpec(name="volumetric_flow_rate", port_type=PortType.FLOAT, unit_hint="m^3/s"),
            ),
            outputs=(PortSpec(name="mass_flow_rate", port_type=PortType.FLOAT, unit_hint="kg/s"),),
            formula="m_dot = rho * Q",
        ),
        _handle_mass_flow,
    )

    registry.register(
        OperationSpec(
            operation_id="fluid.continuity_velocity",
            version="1.0.0",
            name="1D Continuity Velocity",
            description="Computes V_2 = (rho_1 * A_1 * V_1) / (rho_2 * A_2).",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="density_1", port_type=PortType.FLOAT, unit_hint="kg/m^3"),
                PortSpec(name="area_1", port_type=PortType.FLOAT, unit_hint="m^2"),
                PortSpec(name="velocity_1", port_type=PortType.FLOAT, unit_hint="m/s"),
                PortSpec(name="density_2", port_type=PortType.FLOAT, unit_hint="kg/m^3"),
                PortSpec(name="area_2", port_type=PortType.FLOAT, unit_hint="m^2"),
            ),
            outputs=(PortSpec(name="velocity_2", port_type=PortType.FLOAT, unit_hint="m/s"),),
            formula="rho_1 A_1 V_1 = rho_2 A_2 V_2",
        ),
        _handle_continuity,
    )

    registry.register(
        OperationSpec(
            operation_id="fluid.hydraulic_diameter",
            version="1.0.0",
            name="Hydraulic Diameter",
            description="Computes D_h = 4 * A / P_w.",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="area", port_type=PortType.FLOAT, unit_hint="m^2"),
                PortSpec(name="wetted_perimeter", port_type=PortType.FLOAT, unit_hint="m"),
            ),
            outputs=(PortSpec(name="hydraulic_diameter", port_type=PortType.FLOAT, unit_hint="m"),),
            formula="D_h = 4 A / P_w",
        ),
        _handle_hydraulic_diameter,
    )

    registry.register(
        OperationSpec(
            operation_id="fluid.kinematic_viscosity",
            version="1.0.0",
            name="Kinematic Viscosity",
            description="Computes nu = mu / rho.",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="dynamic_viscosity", port_type=PortType.FLOAT, unit_hint="Pa*s"),
                PortSpec(name="density", port_type=PortType.FLOAT, unit_hint="kg/m^3"),
            ),
            outputs=(
                PortSpec(name="kinematic_viscosity", port_type=PortType.FLOAT, unit_hint="m^2/s"),
            ),
            formula="nu = mu / rho",
        ),
        _handle_kinematic_viscosity,
    )

    registry.register(
        OperationSpec(
            operation_id="fluid.froude_number",
            version="1.0.0",
            name="Froude Number",
            description="Computes Fr = |V| / sqrt(g * L).",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="velocity", port_type=PortType.FLOAT, unit_hint="m/s"),
                PortSpec(name="characteristic_length", port_type=PortType.FLOAT, unit_hint="m"),
                g_default,
            ),
            outputs=(PortSpec(name="froude_number", port_type=PortType.FLOAT),),
            formula="Fr = |V| / sqrt(g * L)",
        ),
        _handle_froude,
    )

    registry.register(
        OperationSpec(
            operation_id="fluid.weber_number",
            version="1.0.0",
            name="Weber Number",
            description="Computes We = rho * V^2 * L / sigma.",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="density", port_type=PortType.FLOAT, unit_hint="kg/m^3"),
                PortSpec(name="velocity", port_type=PortType.FLOAT, unit_hint="m/s"),
                PortSpec(name="characteristic_length", port_type=PortType.FLOAT, unit_hint="m"),
                PortSpec(name="surface_tension", port_type=PortType.FLOAT, unit_hint="N/m"),
            ),
            outputs=(PortSpec(name="weber_number", port_type=PortType.FLOAT),),
            formula="We = rho * V^2 * L / sigma",
        ),
        _handle_weber,
    )

    registry.register(
        OperationSpec(
            operation_id="fluid.strouhal_number",
            version="1.0.0",
            name="Strouhal Number",
            description="Computes St = f * L / |V|.",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="frequency", port_type=PortType.FLOAT, unit_hint="Hz"),
                PortSpec(name="characteristic_length", port_type=PortType.FLOAT, unit_hint="m"),
                PortSpec(name="velocity", port_type=PortType.FLOAT, unit_hint="m/s"),
            ),
            outputs=(PortSpec(name="strouhal_number", port_type=PortType.FLOAT),),
            formula="St = f * L / |V|",
        ),
        _handle_strouhal,
    )

    registry.register(
        OperationSpec(
            operation_id="fluid.prandtl_number",
            version="1.0.0",
            name="Prandtl Number",
            description="Computes Pr = cp * mu / k.",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="specific_heat_cp", port_type=PortType.FLOAT, unit_hint="J/(kg*K)"),
                PortSpec(name="dynamic_viscosity", port_type=PortType.FLOAT, unit_hint="Pa*s"),
                PortSpec(
                    name="thermal_conductivity", port_type=PortType.FLOAT, unit_hint="W/(m*K)"
                ),
            ),
            outputs=(PortSpec(name="prandtl_number", port_type=PortType.FLOAT),),
            formula="Pr = cp * mu / k",
        ),
        _handle_prandtl,
    )

    registry.register(
        OperationSpec(
            operation_id="fluid.nusselt_number",
            version="1.0.0",
            name="Nusselt Number",
            description="Computes Nu = h * L / k.",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(
                    name="heat_transfer_coeff", port_type=PortType.FLOAT, unit_hint="W/(m^2*K)"
                ),
                PortSpec(name="characteristic_length", port_type=PortType.FLOAT, unit_hint="m"),
                PortSpec(
                    name="thermal_conductivity", port_type=PortType.FLOAT, unit_hint="W/(m*K)"
                ),
            ),
            outputs=(PortSpec(name="nusselt_number", port_type=PortType.FLOAT),),
            formula="Nu = h * L / k",
        ),
        _handle_nusselt,
    )

    registry.register(
        OperationSpec(
            operation_id="fluid.peclet_number",
            version="1.0.0",
            name="Peclet Number",
            description="Computes Pe = Re * Pr.",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="reynolds_number", port_type=PortType.FLOAT),
                PortSpec(name="prandtl_number", port_type=PortType.FLOAT),
            ),
            outputs=(PortSpec(name="peclet_number", port_type=PortType.FLOAT),),
            formula="Pe = Re * Pr",
        ),
        _handle_peclet,
    )

    registry.register(
        OperationSpec(
            operation_id="fluid.bernoulli_pressure",
            version="1.0.0",
            name="Bernoulli Downstream Pressure",
            description="Computes P_2 along a steady, incompressible, inviscid streamline.",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="pressure_1", port_type=PortType.FLOAT, unit_hint="Pa"),
                PortSpec(name="velocity_1", port_type=PortType.FLOAT, unit_hint="m/s"),
                PortSpec(name="elevation_1", port_type=PortType.FLOAT, unit_hint="m"),
                PortSpec(name="velocity_2", port_type=PortType.FLOAT, unit_hint="m/s"),
                PortSpec(name="elevation_2", port_type=PortType.FLOAT, unit_hint="m"),
                PortSpec(name="density", port_type=PortType.FLOAT, unit_hint="kg/m^3"),
                g_default,
            ),
            outputs=(PortSpec(name="pressure_2", port_type=PortType.FLOAT, unit_hint="Pa"),),
            formula="P_2 = P_1 + 0.5*rho*(V_1^2 - V_2^2) + rho*g*(z_1 - z_2)",
            scientific_assumptions=("Steady, incompressible, inviscid flow along a streamline",),
        ),
        _handle_bernoulli,
    )

    registry.register(
        OperationSpec(
            operation_id="fluid.laminar_friction_factor",
            version="1.0.0",
            name="Laminar Circular-Pipe Friction Factor",
            description="Computes Darcy (64/Re) and Fanning (16/Re) friction factors for 0 < Re <= 2300.",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(
                    name="reynolds_number",
                    port_type=PortType.FLOAT,
                    domain_constraint="0 < Re <= 2300",
                ),
            ),
            outputs=(
                PortSpec(name="darcy_friction_factor", port_type=PortType.FLOAT),
                PortSpec(name="fanning_friction_factor", port_type=PortType.FLOAT),
            ),
            formula="f_D = 64 / Re, f_F = 16 / Re",
            domain_description="Fully developed laminar circular-pipe flow (0 < Re <= 2300).",
        ),
        _handle_laminar_friction,
    )

    registry.register(
        OperationSpec(
            operation_id="fluid.darcy_weisbach_loss",
            version="1.0.0",
            name="Darcy-Weisbach Pressure Loss",
            description="Computes pipe friction pressure loss dP = f_D * (L/D) * 0.5 * rho * V^2.",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="darcy_friction_factor", port_type=PortType.FLOAT),
                PortSpec(name="length", port_type=PortType.FLOAT, unit_hint="m"),
                PortSpec(name="diameter", port_type=PortType.FLOAT, unit_hint="m"),
                PortSpec(name="density", port_type=PortType.FLOAT, unit_hint="kg/m^3"),
                PortSpec(name="velocity", port_type=PortType.FLOAT, unit_hint="m/s"),
            ),
            outputs=(PortSpec(name="pressure_loss_pa", port_type=PortType.FLOAT, unit_hint="Pa"),),
            formula="dP = f_D * (L / D) * (0.5 * rho * V^2)",
            scientific_assumptions=(
                "Uses Darcy friction factor f_D (4 * Fanning f_F), not Fanning friction factor",
            ),
        ),
        _handle_darcy_weisbach,
    )
