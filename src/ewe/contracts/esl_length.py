"""Opt-in ESL length preflight. Call explicitly before passing converted values to EWE."""

from math import isfinite
from typing import Any

from ewe.contracts.ports import PortSpec, PortType, QuantityValue
from ewe.contracts.semantic import SemanticValidationOutcome as Outcome
from ewe.contracts.semantic import SemanticValidationReport as Report


class ESLLengthProvider:
    """Validate scalar lengths only. No implicit conversion during execution."""

    provider_name = "ewe.esl_length"
    provider_version = "1.0.0"

    def __init__(self) -> None:
        from importlib import import_module

        self._esl: Any = import_module("esl")

    def capabilities(self) -> tuple[str, ...]:
        return ("scalar_length_conversion",)

    def _report(self, outcome: Outcome, message: str) -> Report:
        return Report(
            provider_name=self.provider_name,
            provider_version=self.provider_version,
            outcome=outcome,
            message=message,
        )

    def convert_unit(
        self, value: float, from_unit: str, to_unit: str
    ) -> tuple[Report, float | None]:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return self._report(Outcome.FAIL, "Expected a finite scalar."), None
        try:
            converted = float(self._esl.Quantity(value, from_unit, kind="length").to(to_unit).value)
            if not isfinite(converted):
                raise ValueError
        except (self._esl.ESLError, ValueError, TypeError, ArithmeticError):
            return self._report(Outcome.FAIL, "ESL rejected the length conversion."), None
        return self._report(Outcome.PASS, "ESL converted a scalar length."), converted

    def validate_port_connection(self, source: PortSpec, destination: PortSpec) -> Report:
        if any(
            p.port_type != PortType.QUANTITY or p.quantity_kind != "length"
            for p in (source, destination)
        ):
            return self._report(Outcome.FAIL, "Both ports must explicitly declare scalar length.")
        if source.reference_frame != destination.reference_frame:
            return self._report(Outcome.FAIL, "Reference frames differ.")
        if (
            not source.unit_hint
            or not destination.unit_hint
            or any(p.expected_dimensions is not None for p in (source, destination))
        ):
            return self._report(
                Outcome.INSUFFICIENT_CONTEXT,
                "Explicit units required. Dimension expressions are unsupported.",
            )
        return self.convert_unit(1.0, source.unit_hint, destination.unit_hint)[0]

    def validate_quantity(self, quantity: QuantityValue, expected: PortSpec) -> Report:
        source = PortSpec(
            name="source",
            port_type=PortType.QUANTITY,
            quantity_kind=quantity.quantity_kind,
            unit_hint=quantity.unit,
            reference_frame=quantity.reference_frame,
        )
        report = self.validate_port_connection(source, expected)
        if report.outcome != Outcome.PASS or not expected.unit_hint:
            return report
        return self.convert_unit(quantity.value, quantity.unit, expected.unit_hint)[0]
