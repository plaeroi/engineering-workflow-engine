"""Aerospace engineering operation package."""

from ewe.operations.aerospace.aerodynamics import register_aerodynamics_operations
from ewe.operations.aerospace.atmosphere import register_atmosphere_operations
from ewe.operations.aerospace.compressible import register_compressible_operations
from ewe.registry.registry import OperationRegistry


def register_aerospace_operations(registry: OperationRegistry) -> None:
    """Register all atmosphere, aerodynamics, and compressible flow operations."""
    register_atmosphere_operations(registry)
    register_aerodynamics_operations(registry)
    register_compressible_operations(registry)


__all__ = [
    "register_aerodynamics_operations",
    "register_aerospace_operations",
    "register_atmosphere_operations",
    "register_compressible_operations",
]
