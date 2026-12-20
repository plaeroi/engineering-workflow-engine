"""Unit tests for typed port contracts, defaults, and strict coercion rules."""

from __future__ import annotations

import math

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ewe import (
    ContractError,
    ErrorCode,
    OperationCategory,
    OperationRegistry,
    OperationSpec,
    PortSpec,
    PortType,
    QuantityValue,
)
from ewe.contracts import MISSING, validate_port_value


def test_missing_vs_explicit_null() -> None:
    req_port = PortSpec(name="x", port_type=PortType.FLOAT, required=True, allow_null=False)
    with pytest.raises(ContractError) as exc_missing:
        validate_port_value(req_port, MISSING)
    assert exc_missing.value.code == ErrorCode.MISSING_INPUT

    with pytest.raises(ContractError) as exc_null:
        validate_port_value(req_port, None)
    assert exc_null.value.code == ErrorCode.INVALID_INPUT

    nullable_opt = PortSpec(name="opt", port_type=PortType.FLOAT, required=False, allow_null=True)
    assert validate_port_value(nullable_opt, MISSING) is None
    assert validate_port_value(nullable_opt, None) is None


def test_reject_bool_and_string_coercion() -> None:
    int_port = PortSpec(name="n", port_type=PortType.INTEGER)
    float_port = PortSpec(name="x", port_type=PortType.FLOAT)

    for bad_bool in (True, False):
        with pytest.raises(ContractError):
            validate_port_value(int_port, bad_bool)
        with pytest.raises(ContractError):
            validate_port_value(float_port, bad_bool)

    with pytest.raises(ContractError):
        validate_port_value(int_port, "42")
    with pytest.raises(ContractError):
        validate_port_value(float_port, "3.14")


def test_reject_nonfinite_numbers() -> None:
    float_port = PortSpec(name="x", port_type=PortType.FLOAT)
    arr_port = PortSpec(name="arr", port_type=PortType.BOUNDED_ARRAY)

    for bad in (math.nan, math.inf, -math.inf):
        with pytest.raises(ContractError):
            validate_port_value(float_port, bad)
        with pytest.raises(ContractError):
            validate_port_value(arr_port, [1.0, bad])


def test_invalid_default_rejected_at_registration() -> None:
    registry = OperationRegistry()
    bad_spec = OperationSpec(
        operation_id="test.bad_default",
        version="1.0.0",
        name="Bad Default",
        category=OperationCategory.MATHEMATICS,
        inputs=(
            PortSpec(
                name="x",
                port_type=PortType.INTEGER,
                has_default=True,
                default_value=True,  # bool is invalid for INTEGER
            ),
        ),
        outputs=(PortSpec(name="y", port_type=PortType.INTEGER),),
    )
    with pytest.raises(ContractError):
        registry.register(bad_spec, lambda inp, cfg: {"y": inp["x"]})


def test_quantity_structural_validation() -> None:
    q = QuantityValue(value=101325.0, unit="Pa", quantity_kind="pressure")
    assert q.value == 101325.0
    assert q.unit == "Pa"

    with pytest.raises(ValueError):
        QuantityValue(value=math.nan, unit="Pa")
    with pytest.raises(ValueError):
        QuantityValue(value=10.0, unit="   ")


@given(st.floats(allow_nan=False, allow_infinity=False))
def test_hypothesis_finite_floats_accepted(val: float) -> None:
    port = PortSpec(name="x", port_type=PortType.FLOAT)
    assert validate_port_value(port, val) == val
