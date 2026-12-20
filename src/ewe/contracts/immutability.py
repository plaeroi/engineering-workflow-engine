"""Recursive immutability helpers for EWE domain models, plans, and results."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Annotated, Any

from pydantic import AfterValidator, PlainSerializer


def freeze_value(value: Any) -> Any:
    """Recursively convert dicts to MappingProxyType and lists/tuples to immutable tuples."""
    if isinstance(value, MappingProxyType):
        return MappingProxyType({k: freeze_value(v) for k, v in value.items()})
    if isinstance(value, Mapping):
        return MappingProxyType({k: freeze_value(v) for k, v in value.items()})
    if isinstance(value, list | tuple):
        return tuple(freeze_value(item) for item in value)
    return value


def freeze_mapping(value: Mapping[str, Any]) -> Mapping[str, Any]:
    """Recursively freeze a mapping into nested MappingProxyType and tuple structures."""
    frozen = freeze_value(value)
    assert isinstance(frozen, MappingProxyType)
    return frozen


def thaw_value(value: Any) -> Any:
    """Recursively convert MappingProxyType to dict and tuples to lists for mutable/JSON use."""
    if isinstance(value, Mapping):
        return {k: thaw_value(v) for k, v in value.items()}
    if isinstance(value, tuple):
        return [thaw_value(item) for item in value]
    if isinstance(value, list):
        return [thaw_value(item) for item in value]
    return value


FrozenDict = Annotated[
    Mapping[str, Any],
    AfterValidator(freeze_mapping),
    PlainSerializer(thaw_value, return_type=dict[str, Any]),
]

FrozenAny = Annotated[
    Any,
    AfterValidator(freeze_value),
    PlainSerializer(thaw_value),
]
