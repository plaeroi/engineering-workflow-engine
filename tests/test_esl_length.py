import pytest

from ewe.contracts.esl_length import ESLLengthProvider
from ewe.contracts.ports import PortSpec, PortType, QuantityValue
from ewe.contracts.semantic import SemanticValidationProvider

pytest.importorskip("esl")


def test_length_contract() -> None:
    provider: SemanticValidationProvider = ESLLengthProvider()
    port = PortSpec(
        name="width", port_type=PortType.QUANTITY, quantity_kind="length", unit_hint="mm"
    )
    q = QuantityValue(value=1.25, unit="m", quantity_kind="length")
    assert provider.validate_quantity(q, port).outcome == "PASS"
    assert provider.convert_unit(q.value, q.unit, "mm")[1] == 1250
    for update in (
        {"quantity_kind": "time"},
        {"unit": "s"},
        {"reference_frame": "local"},
        {"quantity_kind": None},
    ):
        assert provider.validate_quantity(q.model_copy(update=update), port).outcome == "FAIL"
    assert (
        provider.validate_quantity(
            q, port.model_copy(update={"expected_dimensions": "time"})
        ).outcome
        == "INSUFFICIENT_CONTEXT"
    )


@pytest.mark.parametrize("unit", ["s", "bogus_unit", "kg"])
def test_invalid_length(unit: str) -> None:
    report, value = ESLLengthProvider().convert_unit(1.0, unit, "m")
    assert report.outcome == "FAIL" and value is None
