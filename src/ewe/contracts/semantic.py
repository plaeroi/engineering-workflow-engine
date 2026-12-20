"""Transport-neutral semantic validation provider interface (future ESL boundary)."""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field

from ewe.contracts.ports import PortSpec, QuantityValue


class SemanticValidationOutcome(StrEnum):
    """Explicit outcome of a semantic/physical validation check."""

    PASS = "PASS"
    FAIL = "FAIL"
    INSUFFICIENT_CONTEXT = "INSUFFICIENT_CONTEXT"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class SemanticValidationReport(BaseModel):
    """Structured result from a semantic validation provider."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    outcome: SemanticValidationOutcome
    provider_name: str
    provider_version: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class SemanticValidationProvider(Protocol):
    """Transport-neutral interface for optional physical/dimensional semantic providers (e.g. ESL)."""

    @property
    def provider_name(self) -> str: ...

    @property
    def provider_version(self) -> str: ...

    def capabilities(self) -> tuple[str, ...]: ...

    def validate_port_connection(
        self,
        source: PortSpec,
        destination: PortSpec,
    ) -> SemanticValidationReport: ...

    def validate_quantity(
        self,
        quantity: QuantityValue,
        expected: PortSpec,
    ) -> SemanticValidationReport: ...

    def convert_unit(
        self,
        value: float,
        from_unit: str,
        to_unit: str,
    ) -> tuple[SemanticValidationReport, float | None]: ...


class StandaloneStructuralSemanticProvider:
    """Default standalone provider when no Engineering Semantic Layer (ESL) is connected.

    Explicitly distinguishes structural checks from verified physical/dimensional proof:
    returns INSUFFICIENT_CONTEXT rather than PASS when unit strings require external ESL resolution.
    """

    @property
    def provider_name(self) -> str:
        return "ewe.standalone_structural"

    @property
    def provider_version(self) -> str:
        return "0.2.0"

    def capabilities(self) -> tuple[str, ...]:
        return ("structural_quantity_kind_check", "structural_reference_frame_check")

    def validate_port_connection(
        self,
        source: PortSpec,
        destination: PortSpec,
    ) -> SemanticValidationReport:
        if (
            source.quantity_kind is not None
            and destination.quantity_kind is not None
            and source.quantity_kind != destination.quantity_kind
        ):
            return SemanticValidationReport(
                outcome=SemanticValidationOutcome.FAIL,
                provider_name=self.provider_name,
                provider_version=self.provider_version,
                message=(
                    f"Quantity kind mismatch: '{source.quantity_kind}' != "
                    f"'{destination.quantity_kind}'."
                ),
            )
        if (
            source.reference_frame is not None
            and destination.reference_frame is not None
            and source.reference_frame != destination.reference_frame
        ):
            return SemanticValidationReport(
                outcome=SemanticValidationOutcome.FAIL,
                provider_name=self.provider_name,
                provider_version=self.provider_version,
                message=(
                    f"Reference frame mismatch: '{source.reference_frame}' != "
                    f"'{destination.reference_frame}'."
                ),
            )
        has_physical_hints = any(
            v is not None
            for v in (
                source.unit_hint,
                destination.unit_hint,
                source.expected_dimensions,
                destination.expected_dimensions,
            )
        )
        if not has_physical_hints:
            return SemanticValidationReport(
                outcome=SemanticValidationOutcome.NOT_APPLICABLE,
                provider_name=self.provider_name,
                provider_version=self.provider_version,
                message="No physical unit or dimensional metadata declared on connected ports.",
            )
        return SemanticValidationReport(
            outcome=SemanticValidationOutcome.INSUFFICIENT_CONTEXT,
            provider_name=self.provider_name,
            provider_version=self.provider_version,
            message=(
                "Standalone structural check only; dimensional/unit compatibility requires "
                "an Engineering Semantic Layer (ESL) provider."
            ),
        )

    def validate_quantity(
        self,
        quantity: QuantityValue,
        expected: PortSpec,
    ) -> SemanticValidationReport:
        if (
            expected.quantity_kind is not None
            and quantity.quantity_kind is not None
            and quantity.quantity_kind != expected.quantity_kind
        ):
            return SemanticValidationReport(
                outcome=SemanticValidationOutcome.FAIL,
                provider_name=self.provider_name,
                provider_version=self.provider_version,
                message=(
                    f"Quantity kind mismatch: '{quantity.quantity_kind}' != "
                    f"'{expected.quantity_kind}'."
                ),
            )
        if (
            expected.reference_frame is not None
            and quantity.reference_frame is not None
            and quantity.reference_frame != expected.reference_frame
        ):
            return SemanticValidationReport(
                outcome=SemanticValidationOutcome.FAIL,
                provider_name=self.provider_name,
                provider_version=self.provider_version,
                message=(
                    f"Reference frame mismatch: '{quantity.reference_frame}' != "
                    f"'{expected.reference_frame}'."
                ),
            )
        return SemanticValidationReport(
            outcome=SemanticValidationOutcome.INSUFFICIENT_CONTEXT,
            provider_name=self.provider_name,
            provider_version=self.provider_version,
            message=(
                f"Unit '{quantity.unit}' is structurally valid; physical dimensional proof "
                "requires an ESL provider."
            ),
        )

    def convert_unit(
        self,
        value: float,
        from_unit: str,
        to_unit: str,
    ) -> tuple[SemanticValidationReport, float | None]:
        return (
            SemanticValidationReport(
                outcome=SemanticValidationOutcome.INSUFFICIENT_CONTEXT,
                provider_name=self.provider_name,
                provider_version=self.provider_version,
                message=(
                    f"Unit conversion ({from_unit} -> {to_unit}) is not available without "
                    "an ESL provider."
                ),
            ),
            None,
        )
