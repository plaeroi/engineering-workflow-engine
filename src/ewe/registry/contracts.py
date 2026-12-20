"""Operation contract models and handler protocols for EWE."""

from __future__ import annotations

import copy
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ewe.contracts.immutability import FrozenDict, freeze_mapping
from ewe.contracts.limits import DEFAULT_RESOURCE_LIMITS, ResourceLimits
from ewe.contracts.ports import PortSpec
from ewe.diagnostics.models import Diagnostic, ErrorCode
from ewe.exceptions import ContractError


class OperationCategory(StrEnum):
    """Supported operation categories."""

    INPUT = "input"
    OUTPUT = "output"
    MATHEMATICS = "mathematics"
    SCIENTIFIC_COMPUTATION = "scientific_computation"
    VALIDATION = "validation"
    DATASET_PROCESSING = "dataset_processing"
    ENGINEERING_ANALYSIS = "engineering_analysis"
    TRANSFORMATION = "transformation"
    VISUALIZATION_PREPARATION = "visualization_preparation"
    EXTERNAL_INTEGRATION = "external_integration"


class SideEffectClass(StrEnum):
    """Side-effect classification for operations.

    Ordinary workflow documents permit pure computation only. A trusted host
    can bind an isolated external task through BoundExternalRegistry.
    """

    PURE_COMPUTATION = "pure_computation"
    LOCAL_READ = "local_read"
    LOCAL_WRITE = "local_write"
    EXTERNAL_INTERACTION = "external_interaction"


class DeterminismLevel(StrEnum):
    """Author-declared determinism classification (not a formal proof)."""

    DECLARED_DETERMINISTIC = "declared_deterministic"
    NON_DETERMINISTIC = "non_deterministic"


class OperationSpec(BaseModel):
    """Immutable, versioned contract specification for a registered operation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    operation_id: str = Field(
        min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.\-]*$"
    )
    version: str = Field(pattern=r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
    name: str = Field(min_length=1, max_length=256)
    description: str = ""
    category: OperationCategory
    inputs: tuple[PortSpec, ...] = ()
    outputs: tuple[PortSpec, ...] = ()
    config_schema: FrozenDict = Field(default_factory=dict)
    determinism: DeterminismLevel = DeterminismLevel.DECLARED_DETERMINISTIC
    side_effect: SideEffectClass = SideEffectClass.PURE_COMPUTATION
    resource_hints: FrozenDict = Field(default_factory=dict)
    scientific_assumptions: tuple[str, ...] = ()
    formula: str = ""
    domain_description: str = ""
    numerical_limitations: tuple[str, ...] = ()
    references: tuple[str, ...] = ()
    optional_dependencies: tuple[str, ...] = ()
    documentation: str = ""

    @field_validator("config_schema", "resource_hints")
    @classmethod
    def _copy_dicts(cls, raw: Mapping[str, Any]) -> Mapping[str, Any]:
        return freeze_mapping(raw)

    @model_validator(mode="after")
    def _validate_unique_ports(self) -> OperationSpec:
        in_names = [p.name for p in self.inputs]
        if len(in_names) != len(set(in_names)):
            raise ValueError(f"Duplicate input port names in operation '{self.operation_id}'.")
        out_names = [p.name for p in self.outputs]
        if len(out_names) != len(set(out_names)):
            raise ValueError(f"Duplicate output port names in operation '{self.operation_id}'.")
        return self

    def validate_defaults(self, limits: ResourceLimits = DEFAULT_RESOURCE_LIMITS) -> None:
        """Validate all declared default values on input ports."""
        for port in self.inputs:
            port.validate_default_contract(limits=limits)

    def get_input_port(self, name: str) -> PortSpec | None:
        """Look up an input port specification by name."""
        for port in self.inputs:
            if port.name == name:
                return port
        return None

    def get_output_port(self, name: str) -> PortSpec | None:
        """Look up an output port specification by name."""
        for port in self.outputs:
            if port.name == name:
                return port
        return None


class OperationHandler(Protocol):
    """Protocol for trusted Python operation handlers."""

    def __call__(
        self,
        inputs: dict[str, Any],
        config: dict[str, Any],
        /,
    ) -> dict[str, Any]: ...


@dataclass(frozen=True, slots=True)
class RegisteredOperation:
    """Immutable binding of an OperationSpec, its handler, and optional config model."""

    spec: OperationSpec
    handler: OperationHandler
    config_model: type[BaseModel] | None = None
    instance_identity: str = field(
        default_factory=lambda: uuid4().hex, init=False, repr=False, compare=False
    )

    def validate_config(self, raw_config: dict[str, Any]) -> dict[str, Any]:
        """Validate node configuration against the operation's config_model if present."""
        if self.config_model is None:
            if raw_config:
                raise ContractError(
                    f"Operation '{self.spec.operation_id}@{self.spec.version}' "
                    "does not accept configuration keys.",
                    code=ErrorCode.INVALID_CONFIGURATION,
                    diagnostic=Diagnostic(
                        code=ErrorCode.INVALID_CONFIGURATION,
                        message=(
                            f"Operation '{self.spec.operation_id}@{self.spec.version}' "
                            "does not accept configuration keys."
                        ),
                        field="config",
                    ),
                )
            return {}
        try:
            validated = self.config_model.model_validate(raw_config)
        except Exception as exc:
            raise ContractError(
                f"Invalid configuration for '{self.spec.operation_id}@{self.spec.version}': {exc}",
                code=ErrorCode.INVALID_CONFIGURATION,
                diagnostic=Diagnostic(
                    code=ErrorCode.INVALID_CONFIGURATION,
                    message=(
                        f"Invalid configuration for '{self.spec.operation_id}@{self.spec.version}'."
                    ),
                    field="config",
                ),
            ) from exc
        return copy.deepcopy(validated.model_dump())
