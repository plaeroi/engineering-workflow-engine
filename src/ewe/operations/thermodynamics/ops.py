"""Thermodynamics and heat transfer operations (SI, absolute Kelvin temperatures)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from ewe.contracts.ports import PortSpec, PortType
from ewe.operations._helpers import domain_error, require_finite
from ewe.registry.contracts import OperationCategory, OperationSpec
from ewe.registry.registry import OperationRegistry

_R_UNIVERSAL_J_MOL_K = 8.31446261815324
_SIGMA_SB_W_M2_K4 = 5.670374419e-8


class ThermalResistanceConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    mode: Literal["conduction", "convection"] = "conduction"


def _handle_ideal_gas_pressure(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    rho = float(inputs["density"])
    r_spec = float(inputs["specific_gas_constant"])
    temp = float(inputs["temperature_k"])
    if rho < 0.0:
        raise domain_error("Density must be >= 0.", port="density")
    if r_spec <= 0.0:
        raise domain_error("Specific gas constant must be > 0.", port="specific_gas_constant")
    if temp <= 0.0:
        raise domain_error("Absolute temperature must be > 0 K.", port="temperature_k")
    return {"pressure_pa": require_finite(rho * r_spec * temp, "pressure_pa")}


def _handle_specific_gas_constant(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    molar_mass = float(inputs["molar_mass_kg_mol"])
    if molar_mass <= 0.0:
        raise domain_error("Molar mass must be > 0 kg/mol.", port="molar_mass_kg_mol")
    return {
        "specific_gas_constant": require_finite(
            _R_UNIVERSAL_J_MOL_K / molar_mass, "specific_gas_constant"
        )
    }


def _handle_sensible_heat(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    mass = float(inputs["mass_kg"])
    cp = float(inputs["specific_heat"])
    dt = float(inputs["delta_t_k"])
    if mass < 0.0:
        raise domain_error("Mass must be >= 0 kg.", port="mass_kg")
    if cp <= 0.0:
        raise domain_error("Specific heat must be > 0 J/(kg*K).", port="specific_heat")
    return {"heat_j": require_finite(mass * cp * dt, "heat_j")}


def _handle_heat_capacity(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    mass = float(inputs["mass_kg"])
    cp = float(inputs["specific_heat"])
    if mass < 0.0:
        raise domain_error("Mass must be >= 0 kg.", port="mass_kg")
    if cp <= 0.0:
        raise domain_error("Specific heat must be > 0 J/(kg*K).", port="specific_heat")
    return {"heat_capacity_j_k": require_finite(mass * cp, "heat_capacity_j_k")}


def _handle_first_law(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    q_in = float(inputs["heat_in_j"])
    w_out = float(inputs["work_out_j"])
    return {"delta_internal_energy_j": require_finite(q_in - w_out, "delta_internal_energy_j")}


def _handle_fourier_conduction(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    k = float(inputs["thermal_conductivity"])
    area = float(inputs["area"])
    thickness = float(inputs["thickness"])
    dt = float(inputs["delta_t_k"])
    if k <= 0.0:
        raise domain_error("Thermal conductivity must be > 0.", port="thermal_conductivity")
    if area <= 0.0:
        raise domain_error("Area must be > 0.", port="area")
    if thickness <= 0.0:
        raise domain_error("Thickness must be > 0.", port="thickness")
    q_dot = k * area * dt / thickness
    return {"heat_rate_w": require_finite(q_dot, "heat_rate_w")}


def _handle_newton_cooling(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    h = float(inputs["heat_transfer_coeff"])
    area = float(inputs["area"])
    ts = float(inputs["surface_temperature_k"])
    t_inf = float(inputs["fluid_temperature_k"])
    if h < 0.0:
        raise domain_error("Heat transfer coefficient must be >= 0.", port="heat_transfer_coeff")
    if area <= 0.0:
        raise domain_error("Area must be > 0.", port="area")
    if ts <= 0.0 or t_inf <= 0.0:
        raise domain_error("Absolute temperatures must be > 0 K.", port="surface_temperature_k")
    return {"heat_rate_w": require_finite(h * area * (ts - t_inf), "heat_rate_w")}


def _handle_stefan_boltzmann(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    eps = float(inputs["emissivity"])
    area = float(inputs["area"])
    ts = float(inputs["surface_temperature_k"])
    t_surr = float(inputs["surroundings_temperature_k"])
    if eps < 0.0 or eps > 1.0:
        raise domain_error("Emissivity must be in [0, 1].", port="emissivity")
    if area <= 0.0:
        raise domain_error("Area must be > 0.", port="area")
    if ts <= 0.0:
        raise domain_error("Surface temperature must be > 0 K.", port="surface_temperature_k")
    if t_surr < 0.0:
        raise domain_error(
            "Surroundings temperature must be >= 0 K.", port="surroundings_temperature_k"
        )
    q_dot = eps * _SIGMA_SB_W_M2_K4 * area * (ts**4 - t_surr**4)
    return {"heat_rate_w": require_finite(q_dot, "heat_rate_w")}


def _handle_thermal_resistance(inputs: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    area = float(inputs["area"])
    if area <= 0.0:
        raise domain_error("Area must be > 0.", port="area")
    if cfg["mode"] == "conduction":
        thickness = float(inputs["length_or_one"])
        k = float(inputs["k_or_h"])
        if thickness <= 0.0:
            raise domain_error("Thickness must be > 0.", port="length_or_one")
        if k <= 0.0:
            raise domain_error("Thermal conductivity must be > 0.", port="k_or_h")
        res = thickness / (k * area)
    else:
        h = float(inputs["k_or_h"])
        if h <= 0.0:
            raise domain_error("Convective coefficient must be > 0.", port="k_or_h")
        res = 1.0 / (h * area)
    return {"thermal_resistance_k_w": require_finite(res, "thermal_resistance_k_w")}


def _handle_thermal_diffusivity(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    k = float(inputs["thermal_conductivity"])
    rho = float(inputs["density"])
    cp = float(inputs["specific_heat"])
    if k <= 0.0:
        raise domain_error("Thermal conductivity must be > 0.", port="thermal_conductivity")
    if rho <= 0.0:
        raise domain_error("Density must be > 0.", port="density")
    if cp <= 0.0:
        raise domain_error("Specific heat must be > 0.", port="specific_heat")
    return {"thermal_diffusivity": require_finite(k / (rho * cp), "thermal_diffusivity")}


def _handle_biot_number(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    h = float(inputs["heat_transfer_coeff"])
    lc = float(inputs["characteristic_length"])
    k = float(inputs["thermal_conductivity"])
    if h < 0.0:
        raise domain_error("Heat transfer coefficient must be >= 0.", port="heat_transfer_coeff")
    if lc <= 0.0:
        raise domain_error("Characteristic length must be > 0.", port="characteristic_length")
    if k <= 0.0:
        raise domain_error("Thermal conductivity must be > 0.", port="thermal_conductivity")
    return {"biot_number": require_finite((h * lc) / k, "biot_number")}


def _handle_fourier_number(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    alpha = float(inputs["thermal_diffusivity"])
    time_s = float(inputs["time_s"])
    lc = float(inputs["characteristic_length"])
    if alpha < 0.0:
        raise domain_error("Thermal diffusivity must be >= 0.", port="thermal_diffusivity")
    if time_s < 0.0:
        raise domain_error("Time must be >= 0 s.", port="time_s")
    if lc <= 0.0:
        raise domain_error("Characteristic length must be > 0.", port="characteristic_length")
    return {"fourier_number": require_finite((alpha * time_s) / (lc * lc), "fourier_number")}


def register_thermodynamics_operations(registry: OperationRegistry) -> None:
    """Register thermodynamics and heat transfer operations."""
    registry.register(
        OperationSpec(
            operation_id="thermo.ideal_gas_pressure",
            version="1.0.0",
            name="Ideal Gas Pressure",
            description="Computes pressure P = rho * R * T for an ideal gas (absolute T in K).",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="density", port_type=PortType.FLOAT, unit_hint="kg/m^3"),
                PortSpec(
                    name="specific_gas_constant", port_type=PortType.FLOAT, unit_hint="J/(kg*K)"
                ),
                PortSpec(name="temperature_k", port_type=PortType.FLOAT, unit_hint="K"),
            ),
            outputs=(PortSpec(name="pressure_pa", port_type=PortType.FLOAT, unit_hint="Pa"),),
            formula="P = rho * R * T",
        ),
        _handle_ideal_gas_pressure,
    )

    registry.register(
        OperationSpec(
            operation_id="thermo.specific_gas_constant",
            version="1.0.0",
            name="Specific Gas Constant",
            description="Computes R = R_u / M (CODATA 2018 exact R_u = 8.31446261815324 J/(mol*K)).",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="molar_mass_kg_mol", port_type=PortType.FLOAT, unit_hint="kg/mol"),
            ),
            outputs=(
                PortSpec(
                    name="specific_gas_constant", port_type=PortType.FLOAT, unit_hint="J/(kg*K)"
                ),
            ),
            formula="R = R_u / M",
        ),
        _handle_specific_gas_constant,
    )

    registry.register(
        OperationSpec(
            operation_id="thermo.sensible_heat",
            version="1.0.0",
            name="Sensible Heat",
            description="Computes Q = m * c * dT (constant specific heat).",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="mass_kg", port_type=PortType.FLOAT, unit_hint="kg"),
                PortSpec(name="specific_heat", port_type=PortType.FLOAT, unit_hint="J/(kg*K)"),
                PortSpec(name="delta_t_k", port_type=PortType.FLOAT, unit_hint="K"),
            ),
            outputs=(PortSpec(name="heat_j", port_type=PortType.FLOAT, unit_hint="J"),),
            formula="Q = m * c * dT",
        ),
        _handle_sensible_heat,
    )

    registry.register(
        OperationSpec(
            operation_id="thermo.heat_capacity",
            version="1.0.0",
            name="Total Heat Capacity",
            description="Computes C = m * c.",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="mass_kg", port_type=PortType.FLOAT, unit_hint="kg"),
                PortSpec(name="specific_heat", port_type=PortType.FLOAT, unit_hint="J/(kg*K)"),
            ),
            outputs=(
                PortSpec(name="heat_capacity_j_k", port_type=PortType.FLOAT, unit_hint="J/K"),
            ),
            formula="C = m * c",
        ),
        _handle_heat_capacity,
    )

    registry.register(
        OperationSpec(
            operation_id="thermo.first_law_closed_system",
            version="1.0.0",
            name="First Law (Closed System)",
            description="Computes dU = Q_in - W_out (Q_in > 0 into system, W_out > 0 done by system).",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="heat_in_j", port_type=PortType.FLOAT, unit_hint="J"),
                PortSpec(name="work_out_j", port_type=PortType.FLOAT, unit_hint="J"),
            ),
            outputs=(
                PortSpec(name="delta_internal_energy_j", port_type=PortType.FLOAT, unit_hint="J"),
            ),
            formula="dU = Q_in - W_out",
            scientific_assumptions=(
                "Sign convention: Q_in > 0 into system, W_out > 0 out of system",
            ),
        ),
        _handle_first_law,
    )

    registry.register(
        OperationSpec(
            operation_id="thermo.fourier_conduction",
            version="1.0.0",
            name="Fourier Plane-Wall Conduction",
            description="Computes steady 1D heat transfer rate Q_dot = k * A * dT / L.",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(
                    name="thermal_conductivity", port_type=PortType.FLOAT, unit_hint="W/(m*K)"
                ),
                PortSpec(name="area", port_type=PortType.FLOAT, unit_hint="m^2"),
                PortSpec(name="thickness", port_type=PortType.FLOAT, unit_hint="m"),
                PortSpec(name="delta_t_k", port_type=PortType.FLOAT, unit_hint="K"),
            ),
            outputs=(PortSpec(name="heat_rate_w", port_type=PortType.FLOAT, unit_hint="W"),),
            formula="Q_dot = k * A * dT / L",
            scientific_assumptions=("Steady-state 1D conduction, constant thermal conductivity k",),
        ),
        _handle_fourier_conduction,
    )

    registry.register(
        OperationSpec(
            operation_id="thermo.newton_cooling",
            version="1.0.0",
            name="Newton's Law of Cooling",
            description="Computes convective heat transfer rate Q_dot = h * A * (T_s - T_inf).",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(
                    name="heat_transfer_coeff", port_type=PortType.FLOAT, unit_hint="W/(m^2*K)"
                ),
                PortSpec(name="area", port_type=PortType.FLOAT, unit_hint="m^2"),
                PortSpec(name="surface_temperature_k", port_type=PortType.FLOAT, unit_hint="K"),
                PortSpec(name="fluid_temperature_k", port_type=PortType.FLOAT, unit_hint="K"),
            ),
            outputs=(PortSpec(name="heat_rate_w", port_type=PortType.FLOAT, unit_hint="W"),),
            formula="Q_dot = h * A * (T_s - T_inf)",
        ),
        _handle_newton_cooling,
    )

    registry.register(
        OperationSpec(
            operation_id="thermo.stefan_boltzmann_radiation",
            version="1.0.0",
            name="Stefan-Boltzmann Radiation",
            description="Computes net radiative exchange Q_dot = eps * sigma * A * (T_s^4 - T_surr^4).",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="emissivity", port_type=PortType.FLOAT, domain_constraint="[0, 1]"),
                PortSpec(name="area", port_type=PortType.FLOAT, unit_hint="m^2"),
                PortSpec(name="surface_temperature_k", port_type=PortType.FLOAT, unit_hint="K"),
                PortSpec(
                    name="surroundings_temperature_k", port_type=PortType.FLOAT, unit_hint="K"
                ),
            ),
            outputs=(PortSpec(name="heat_rate_w", port_type=PortType.FLOAT, unit_hint="W"),),
            formula="Q_dot = eps * sigma * A * (T_s^4 - T_surr^4)",
            scientific_assumptions=(
                "Small gray diffuse surface completely enclosed by large isothermal surroundings",
            ),
        ),
        _handle_stefan_boltzmann,
    )

    registry.register(
        OperationSpec(
            operation_id="thermo.thermal_resistance",
            version="1.0.0",
            name="Thermal Resistance",
            description="Computes conductive (L/(k*A)) or convective (1/(h*A)) thermal resistance.",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="area", port_type=PortType.FLOAT, unit_hint="m^2"),
                PortSpec(name="k_or_h", port_type=PortType.FLOAT),
                PortSpec(
                    name="length_or_one",
                    port_type=PortType.FLOAT,
                    required=False,
                    has_default=True,
                    default_value=1.0,
                    unit_hint="m",
                ),
            ),
            outputs=(
                PortSpec(name="thermal_resistance_k_w", port_type=PortType.FLOAT, unit_hint="K/W"),
            ),
            formula="conduction: L/(k*A); convection: 1/(h*A)",
        ),
        _handle_thermal_resistance,
        config_model=ThermalResistanceConfig,
    )

    registry.register(
        OperationSpec(
            operation_id="thermo.thermal_diffusivity",
            version="1.0.0",
            name="Thermal Diffusivity",
            description="Computes alpha = k / (rho * c_p).",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(
                    name="thermal_conductivity", port_type=PortType.FLOAT, unit_hint="W/(m*K)"
                ),
                PortSpec(name="density", port_type=PortType.FLOAT, unit_hint="kg/m^3"),
                PortSpec(name="specific_heat", port_type=PortType.FLOAT, unit_hint="J/(kg*K)"),
            ),
            outputs=(
                PortSpec(name="thermal_diffusivity", port_type=PortType.FLOAT, unit_hint="m^2/s"),
            ),
            formula="alpha = k / (rho * c_p)",
        ),
        _handle_thermal_diffusivity,
    )

    registry.register(
        OperationSpec(
            operation_id="thermo.biot_number",
            version="1.0.0",
            name="Biot Number",
            description="Computes Bi = h * L_c / k.",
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
            outputs=(PortSpec(name="biot_number", port_type=PortType.FLOAT),),
            formula="Bi = h * L_c / k",
        ),
        _handle_biot_number,
    )

    registry.register(
        OperationSpec(
            operation_id="thermo.fourier_number",
            version="1.0.0",
            name="Fourier Number",
            description="Computes dimensionless transient conduction time Fo = alpha * t / L_c^2.",
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(name="thermal_diffusivity", port_type=PortType.FLOAT, unit_hint="m^2/s"),
                PortSpec(name="time_s", port_type=PortType.FLOAT, unit_hint="s"),
                PortSpec(name="characteristic_length", port_type=PortType.FLOAT, unit_hint="m"),
            ),
            outputs=(PortSpec(name="fourier_number", port_type=PortType.FLOAT),),
            formula="Fo = alpha * t / L_c^2",
        ),
        _handle_fourier_number,
    )
