"""Contracts package for EWE."""

from ewe.contracts.limits import DEFAULT_RESOURCE_LIMITS, ResourceLimits
from ewe.contracts.ports import (
    MISSING,
    ArtifactReference,
    DatasetDescriptor,
    PortSpec,
    PortType,
    QuantityValue,
    are_ports_compatible,
    validate_port_value,
)
from ewe.contracts.semantic import (
    SemanticValidationOutcome,
    SemanticValidationProvider,
    SemanticValidationReport,
    StandaloneStructuralSemanticProvider,
)

__all__ = [
    "DEFAULT_RESOURCE_LIMITS",
    "MISSING",
    "ArtifactReference",
    "DatasetDescriptor",
    "PortSpec",
    "PortType",
    "QuantityValue",
    "ResourceLimits",
    "SemanticValidationOutcome",
    "SemanticValidationProvider",
    "SemanticValidationReport",
    "StandaloneStructuralSemanticProvider",
    "are_ports_compatible",
    "validate_port_value",
]
