"""International Standard Atmosphere (ISA / US Standard Atmosphere 1976) model."""

from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from ewe.contracts.ports import PortSpec, PortType
from ewe.operations._helpers import domain_error, require_finite
from ewe.registry.contracts import OperationCategory, OperationSpec
from ewe.registry.registry import OperationRegistry

_R_EARTH_M = 6_356_766.0
_G0_M_S2 = 9.80665
_R_AIR_J_KG_K = 287.05287
_GAMMA_AIR = 1.4
_MU_REF = 1.716e-5
_T_REF_SUTHERLAND = 273.15
_S_SUTHERLAND = 110.4

# (base_geopotential_m, base_T_K, base_P_Pa, lapse_rate_K_per_m)
_ISA_LAYERS: tuple[tuple[float, float, float, float], ...] = (
    (0.0, 288.15, 101_325.0, -0.0065),
    (11_000.0, 216.65, 22_632.06, 0.0),
    (20_000.0, 216.65, 5_474.889, 0.001),
    (32_000.0, 228.65, 868.0187, 0.0028),
)
_MAX_GEOPOTENTIAL_M = 47_000.0


class AtmosphereConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    altitude_type: Literal["geometric", "geopotential"] = "geometric"


def _handle_standard_atmosphere(inputs: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    alt = float(inputs["altitude_m"])
    if cfg["altitude_type"] == "geometric":
        if alt <= -_R_EARTH_M:
            raise domain_error("Geometric altitude is physically invalid.", port="altitude_m")
        h_gp = (_R_EARTH_M * alt) / (_R_EARTH_M + alt)
    else:
        h_gp = alt

    if h_gp < 0.0 or h_gp > _MAX_GEOPOTENTIAL_M:
        raise domain_error(
            f"Geopotential altitude {h_gp:.2f} m is outside supported ISA range [0, 47000] m.",
            port="altitude_m",
        )

    # Select layer
    base_h, base_t, base_p, lapse = _ISA_LAYERS[0]
    for layer in _ISA_LAYERS:
        if h_gp >= layer[0]:
            base_h, base_t, base_p, lapse = layer

    dh = h_gp - base_h
    if lapse == 0.0:
        temp = base_t
        pressure = base_p * math.exp(-_G0_M_S2 * dh / (_R_AIR_J_KG_K * temp))
    else:
        temp = base_t + lapse * dh
        pressure = base_p * math.pow(temp / base_t, -_G0_M_S2 / (_R_AIR_J_KG_K * lapse))

    density = pressure / (_R_AIR_J_KG_K * temp)
    speed_of_sound = math.sqrt(_GAMMA_AIR * _R_AIR_J_KG_K * temp)
    mu = (
        _MU_REF
        * math.pow(temp / _T_REF_SUTHERLAND, 1.5)
        * (_T_REF_SUTHERLAND + _S_SUTHERLAND)
        / (temp + _S_SUTHERLAND)
    )
    nu = mu / density

    return {
        "geopotential_altitude_m": require_finite(h_gp, "geopotential_altitude_m"),
        "temperature_k": require_finite(temp, "temperature_k"),
        "pressure_pa": require_finite(pressure, "pressure_pa"),
        "density_kg_m3": require_finite(density, "density_kg_m3"),
        "speed_of_sound_m_s": require_finite(speed_of_sound, "speed_of_sound_m_s"),
        "dynamic_viscosity_pa_s": require_finite(mu, "dynamic_viscosity_pa_s"),
        "kinematic_viscosity_m2_s": require_finite(nu, "kinematic_viscosity_m2_s"),
    }


def register_atmosphere_operations(registry: OperationRegistry) -> None:
    """Register standard atmosphere operations."""
    registry.register(
        OperationSpec(
            operation_id="aero.standard_atmosphere",
            version="1.0.0",
            name="International Standard Atmosphere (ISA)",
            description=(
                "Computes ISA atmospheric properties (T, P, rho, a, mu, nu) for geopotential "
                "altitudes in [0, 47000] m."
            ),
            category=OperationCategory.SCIENTIFIC_COMPUTATION,
            inputs=(
                PortSpec(
                    name="altitude_m",
                    port_type=PortType.FLOAT,
                    unit_hint="m",
                    quantity_kind="length",
                    shape="scalar",
                ),
            ),
            outputs=(
                PortSpec(name="geopotential_altitude_m", port_type=PortType.FLOAT, unit_hint="m"),
                PortSpec(name="temperature_k", port_type=PortType.FLOAT, unit_hint="K"),
                PortSpec(name="pressure_pa", port_type=PortType.FLOAT, unit_hint="Pa"),
                PortSpec(name="density_kg_m3", port_type=PortType.FLOAT, unit_hint="kg/m^3"),
                PortSpec(name="speed_of_sound_m_s", port_type=PortType.FLOAT, unit_hint="m/s"),
                PortSpec(name="dynamic_viscosity_pa_s", port_type=PortType.FLOAT, unit_hint="Pa*s"),
                PortSpec(
                    name="kinematic_viscosity_m2_s", port_type=PortType.FLOAT, unit_hint="m^2/s"
                ),
            ),
            formula="US Standard Atmosphere 1976 / ISO 2533 hydrostatic + Sutherland viscosity",
            domain_description="Geopotential altitude 0 <= H <= 47,000 m (no extrapolation).",
            scientific_assumptions=(
                "g0 = 9.80665 m/s^2, R_air = 287.05287 J/(kg*K), gamma = 1.4",
                "Sutherland law: mu_ref = 1.716e-5 Pa*s at 273.15 K, S = 110.4 K",
            ),
            references=("U.S. Standard Atmosphere, 1976 (NASA-TM-X-74335)",),
        ),
        _handle_standard_atmosphere,
        config_model=AtmosphereConfig,
    )
