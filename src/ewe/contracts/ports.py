"""Typed port contracts and scientific value descriptors."""

from __future__ import annotations

import copy
import json
import math
from collections.abc import Mapping
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ewe.contracts.limits import DEFAULT_RESOURCE_LIMITS, ResourceLimits
from ewe.diagnostics.models import Diagnostic, ErrorCode
from ewe.exceptions import ContractError, ResourceLimitError


class _MissingSentinel:
    """Sentinel distinguishing an omitted value from explicit None."""

    __slots__ = ()

    def __repr__(self) -> str:
        return "<MISSING>"


MISSING = _MissingSentinel()


class PortType(StrEnum):
    """Supported port data contract types in Phase 1."""

    BOOLEAN = "boolean"
    INTEGER = "integer"
    FLOAT = "float"
    STRING = "string"
    JSON_OBJECT = "json_object"
    BOUNDED_ARRAY = "bounded_array"
    QUANTITY = "quantity"
    DATASET = "dataset"
    ARTIFACT_REF = "artifact_ref"


def _ensure_finite_json_structure(
    value: Any,
    path: str = "$",
    *,
    max_depth: int = DEFAULT_RESOURCE_LIMITS.max_json_depth,
) -> None:
    """Iteratively reject nonfinite floats and excessive nesting in JSON-compatible structures."""
    stack: list[tuple[Any, str, int]] = [(value, path, 0)]
    while stack:
        current, cur_path, depth = stack.pop()
        if isinstance(current, bool | int | str) or current is None:
            continue
        if isinstance(current, float):
            if not math.isfinite(current):
                raise ContractError(
                    f"Nonfinite float value at {cur_path} is not allowed.",
                    code=ErrorCode.INVALID_INPUT,
                    diagnostic=Diagnostic(
                        code=ErrorCode.INVALID_INPUT,
                        message=f"Nonfinite float value at {cur_path} is not allowed.",
                        field=cur_path,
                    ),
                )
            continue
        if depth >= max_depth:
            raise ResourceLimitError(
                f"JSON nesting depth at {cur_path} exceeds max_json_depth={max_depth}.",
                diagnostic=Diagnostic(
                    code=ErrorCode.RESOURCE_LIMIT_EXCEEDED,
                    message=f"JSON nesting depth at {cur_path} exceeds max_json_depth={max_depth}.",
                    field=cur_path,
                ),
            )
        if isinstance(current, list | tuple):
            for idx, item in enumerate(current):
                stack.append((item, f"{cur_path}[{idx}]", depth + 1))
            continue
        if isinstance(current, Mapping):
            for key, item in current.items():
                if not isinstance(key, str):
                    raise ContractError(
                        f"JSON object keys must be strings (got {type(key).__name__} at {cur_path}).",
                        code=ErrorCode.INVALID_INPUT,
                    )
                stack.append((item, f"{cur_path}.{key}", depth + 1))
            continue
        raise ContractError(
            f"Unsupported non-JSON value type {type(current).__name__} at {cur_path}.",
            code=ErrorCode.INVALID_INPUT,
        )


class QuantityValue(BaseModel):
    """Scientific scalar quantity descriptor.

    Note: Phase 1 performs structural validation only. Unit strings are not
    physically or dimensionally validated until Engineering Semantic Layer (ESL)
    integration is connected.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    value: float
    unit: str = Field(min_length=1, max_length=64)
    quantity_kind: str | None = Field(default=None, min_length=1, max_length=128)
    reference_frame: str | None = Field(default=None, min_length=1, max_length=128)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("value", mode="before")
    @classmethod
    def _validate_finite_number(cls, raw: Any) -> float:
        if isinstance(raw, bool) or not isinstance(raw, int | float):
            raise ValueError("Quantity value must be a finite int or float (not bool or str).")
        val = float(raw)
        if not math.isfinite(val):
            raise ValueError("Quantity value must be finite (NaN/Infinity rejected).")
        return val

    @field_validator("unit")
    @classmethod
    def _validate_unit_nonblank(cls, raw: str) -> str:
        stripped = raw.strip()
        if not stripped:
            raise ValueError("Unit string must not be blank.")
        return stripped

    @field_validator("metadata")
    @classmethod
    def _validate_metadata(cls, raw: dict[str, Any]) -> dict[str, Any]:
        _ensure_finite_json_structure(raw, "metadata")
        return copy.deepcopy(raw)


class DatasetDescriptor(BaseModel):
    """Structural descriptor for tabular or structured engineering datasets."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    dataset_id: str = Field(min_length=1, max_length=256)
    schema_name: str | None = Field(default=None, min_length=1, max_length=128)
    record_count: int = Field(ge=0)
    columns: tuple[str, ...] = ()
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("metadata")
    @classmethod
    def _validate_metadata(cls, raw: dict[str, Any]) -> dict[str, Any]:
        _ensure_finite_json_structure(raw, "metadata")
        return copy.deepcopy(raw)


class ArtifactReference(BaseModel):
    """Descriptor referencing an external or stored engineering artifact."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    artifact_id: str = Field(min_length=1, max_length=256)
    media_type: str = Field(min_length=1, max_length=128)
    digest: str | None = Field(default=None, min_length=1, max_length=256)
    size_bytes: int | None = Field(default=None, ge=0)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("metadata")
    @classmethod
    def _validate_metadata(cls, raw: dict[str, Any]) -> dict[str, Any]:
        _ensure_finite_json_structure(raw, "metadata")
        return copy.deepcopy(raw)


class PortSpec(BaseModel):
    """Formal input or output port specification for an operation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(min_length=1, max_length=128, pattern=r"^[a-zA-Z][a-zA-Z0-9_]*$")
    port_type: PortType
    required: bool = True
    allow_null: bool = False
    has_default: bool = False
    default_value: Any = None
    description: str = ""
    unit_hint: str | None = Field(
        default=None,
        description=(
            "Informational SI/engineering unit expectation. Structural check only in Phase 1; "
            "not a verified dimensional proof."
        ),
    )
    quantity_kind: str | None = None
    expected_dimensions: str | None = None
    reference_frame: str | None = None
    shape: str | None = None
    domain_constraint: str | None = None
    tolerance: float | None = Field(default=None, gt=0.0)
    min_length: int | None = Field(default=None, ge=0)
    max_length: int | None = Field(default=None, ge=1)

    @field_validator("default_value")
    @classmethod
    def _validate_default_if_present(cls, raw: Any) -> Any:
        if raw is not None:
            _ensure_finite_json_structure(raw, "default_value")
            return copy.deepcopy(raw)
        return raw

    def validate_default_contract(self, limits: ResourceLimits = DEFAULT_RESOURCE_LIMITS) -> None:
        """Validate that any declared default value satisfies this port's contract."""
        if not self.has_default:
            return
        validate_port_value(
            self,
            self.default_value,
            limits=limits,
            context_label=f"default for port '{self.name}'",
        )


def are_ports_compatible(source: PortSpec, destination: PortSpec) -> tuple[bool, str | None]:
    """Check structural compatibility between a source output port and destination input port."""
    if source.port_type != destination.port_type:
        return (
            False,
            f"Port type mismatch: '{source.name}' ({source.port_type.value}) -> "
            f"'{destination.name}' ({destination.port_type.value}).",
        )
    if source.allow_null and not destination.allow_null:
        return (
            False,
            f"Nullability mismatch: nullable output '{source.name}' cannot connect to "
            f"non-nullable input '{destination.name}'.",
        )
    if (
        source.quantity_kind is not None
        and destination.quantity_kind is not None
        and source.quantity_kind != destination.quantity_kind
    ):
        return (
            False,
            f"Quantity kind mismatch: '{source.quantity_kind}' != '{destination.quantity_kind}'.",
        )
    return True, None


def _check_payload_size(value: Any, limits: ResourceLimits, port_name: str) -> None:
    """Bound serialized payload size of an input or output value."""
    try:
        serialized = json.dumps(
            value.model_dump(mode="json") if isinstance(value, BaseModel) else value,
            allow_nan=False,
            separators=(",", ":"),
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ContractError(
            f"Value for port '{port_name}' is not JSON-serializable: {exc}",
            code=ErrorCode.INVALID_INPUT,
            diagnostic=Diagnostic(
                code=ErrorCode.INVALID_INPUT,
                message=f"Value for port '{port_name}' is not JSON-serializable.",
                port=port_name,
            ),
        ) from exc

    if len(serialized) > limits.max_payload_bytes:
        raise ResourceLimitError(
            f"Payload for port '{port_name}' ({len(serialized)} bytes) exceeds limit "
            f"({limits.max_payload_bytes} bytes).",
            diagnostic=Diagnostic(
                code=ErrorCode.RESOURCE_LIMIT_EXCEEDED,
                message=(
                    f"Payload for port '{port_name}' exceeds max_payload_bytes "
                    f"({limits.max_payload_bytes})."
                ),
                port=port_name,
            ),
        )


def validate_port_value(
    spec: PortSpec,
    value: Any,
    *,
    limits: ResourceLimits = DEFAULT_RESOURCE_LIMITS,
    node_id: str | None = None,
    is_output: bool = False,
    context_label: str | None = None,
) -> Any:
    """Strictly validate and normalize a value against a PortSpec.

    - Distinguishes missing values (MISSING) from explicit None.
    - Rejects bool where int or float is expected.
    - Rejects str where int or float is expected.
    - Rejects NaN and Infinity.
    """
    error_code = ErrorCode.INVALID_OUTPUT if is_output else ErrorCode.INVALID_INPUT
    label = context_label or f"port '{spec.name}'"

    if isinstance(value, _MissingSentinel):
        if spec.has_default:
            value = spec.default_value
        elif spec.required:
            raise ContractError(
                f"Missing required input for {label}.",
                code=ErrorCode.MISSING_INPUT,
                diagnostic=Diagnostic(
                    code=ErrorCode.MISSING_INPUT,
                    message=f"Missing required input for {label}.",
                    node_id=node_id,
                    port=spec.name,
                ),
            )
        else:
            return None

    if value is None:
        if spec.allow_null:
            return None
        raise ContractError(
            f"Explicit null is not allowed for {label}.",
            code=error_code,
            diagnostic=Diagnostic(
                code=error_code,
                message=f"Explicit null is not allowed for {label}.",
                node_id=node_id,
                port=spec.name,
            ),
        )

    normalized: Any
    match spec.port_type:
        case PortType.BOOLEAN:
            if not isinstance(value, bool):
                raise ContractError(
                    f"Expected boolean for {label}, got {type(value).__name__}.",
                    code=error_code,
                    diagnostic=Diagnostic(
                        code=error_code,
                        message=f"Expected boolean for {label}, got {type(value).__name__}.",
                        node_id=node_id,
                        port=spec.name,
                    ),
                )
            normalized = value

        case PortType.INTEGER:
            if isinstance(value, bool) or not isinstance(value, int):
                raise ContractError(
                    f"Expected integer for {label}, got {type(value).__name__}.",
                    code=error_code,
                    diagnostic=Diagnostic(
                        code=error_code,
                        message=f"Expected integer for {label}, got {type(value).__name__}.",
                        node_id=node_id,
                        port=spec.name,
                    ),
                )
            normalized = value

        case PortType.FLOAT:
            if isinstance(value, bool) or not isinstance(value, int | float):
                raise ContractError(
                    f"Expected finite float for {label}, got {type(value).__name__}.",
                    code=error_code,
                    diagnostic=Diagnostic(
                        code=error_code,
                        message=f"Expected finite float for {label}, got {type(value).__name__}.",
                        node_id=node_id,
                        port=spec.name,
                    ),
                )
            fval = float(value)
            if not math.isfinite(fval):
                raise ContractError(
                    f"Nonfinite float is not allowed for {label}.",
                    code=error_code,
                    diagnostic=Diagnostic(
                        code=error_code,
                        message=f"Nonfinite float is not allowed for {label}.",
                        node_id=node_id,
                        port=spec.name,
                    ),
                )
            normalized = fval

        case PortType.STRING:
            if not isinstance(value, str):
                raise ContractError(
                    f"Expected string for {label}, got {type(value).__name__}.",
                    code=error_code,
                    diagnostic=Diagnostic(
                        code=error_code,
                        message=f"Expected string for {label}, got {type(value).__name__}.",
                        node_id=node_id,
                        port=spec.name,
                    ),
                )
            if spec.min_length is not None and len(value) < spec.min_length:
                raise ContractError(
                    f"String for {label} is shorter than min_length={spec.min_length}.",
                    code=error_code,
                )
            if spec.max_length is not None and len(value) > spec.max_length:
                raise ContractError(
                    f"String for {label} exceeds max_length={spec.max_length}.",
                    code=error_code,
                )
            normalized = value

        case PortType.JSON_OBJECT:
            if not isinstance(value, dict):
                raise ContractError(
                    f"Expected JSON object (dict) for {label}, got {type(value).__name__}.",
                    code=error_code,
                    diagnostic=Diagnostic(
                        code=error_code,
                        message=(
                            f"Expected JSON object (dict) for {label}, got {type(value).__name__}."
                        ),
                        node_id=node_id,
                        port=spec.name,
                    ),
                )
            _ensure_finite_json_structure(value, spec.name)
            normalized = value

        case PortType.BOUNDED_ARRAY:
            if not isinstance(value, list | tuple):
                raise ContractError(
                    f"Expected bounded array (list) for {label}, got {type(value).__name__}.",
                    code=error_code,
                    diagnostic=Diagnostic(
                        code=error_code,
                        message=(
                            f"Expected bounded array for {label}, got {type(value).__name__}."
                        ),
                        node_id=node_id,
                        port=spec.name,
                    ),
                )
            max_len = (
                min(spec.max_length, limits.max_array_length)
                if spec.max_length is not None
                else limits.max_array_length
            )
            if len(value) > max_len:
                raise ResourceLimitError(
                    f"Array length {len(value)} for {label} exceeds limit {max_len}.",
                    diagnostic=Diagnostic(
                        code=ErrorCode.RESOURCE_LIMIT_EXCEEDED,
                        message=f"Array length {len(value)} for {label} exceeds limit {max_len}.",
                        node_id=node_id,
                        port=spec.name,
                    ),
                )
            if spec.min_length is not None and len(value) < spec.min_length:
                raise ContractError(
                    f"Array length {len(value)} for {label} is below min_length={spec.min_length}.",
                    code=error_code,
                    diagnostic=Diagnostic(
                        code=error_code,
                        message=(
                            f"Array length {len(value)} for {label} is below "
                            f"min_length={spec.min_length}."
                        ),
                        node_id=node_id,
                        port=spec.name,
                    ),
                )
            items: list[float] = []
            for idx, item in enumerate(value):
                if isinstance(item, bool) or not isinstance(item, int | float):
                    raise ContractError(
                        f"Array element [{idx}] for {label} must be int or float, "
                        f"got {type(item).__name__}.",
                        code=error_code,
                        diagnostic=Diagnostic(
                            code=error_code,
                            message=(
                                f"Array element [{idx}] for {label} must be finite number, "
                                f"got {type(item).__name__}."
                            ),
                            node_id=node_id,
                            port=spec.name,
                        ),
                    )
                f_item = float(item)
                if not math.isfinite(f_item):
                    raise ContractError(
                        f"Array element [{idx}] for {label} is nonfinite.",
                        code=error_code,
                        diagnostic=Diagnostic(
                            code=error_code,
                            message=f"Array element [{idx}] for {label} is nonfinite.",
                            node_id=node_id,
                            port=spec.name,
                        ),
                    )
                items.append(f_item)
            normalized = items

        case PortType.QUANTITY:
            if isinstance(value, QuantityValue):
                normalized = value
            elif isinstance(value, dict):
                try:
                    normalized = QuantityValue.model_validate(value)
                except Exception as exc:
                    raise ContractError(
                        f"Invalid quantity descriptor for {label}: {exc}",
                        code=error_code,
                        diagnostic=Diagnostic(
                            code=error_code,
                            message=f"Invalid quantity descriptor for {label}.",
                            node_id=node_id,
                            port=spec.name,
                        ),
                    ) from exc
            else:
                raise ContractError(
                    f"Expected QuantityValue for {label}, got {type(value).__name__}.",
                    code=error_code,
                )

        case PortType.DATASET:
            if isinstance(value, DatasetDescriptor):
                normalized = value
            elif isinstance(value, dict):
                try:
                    normalized = DatasetDescriptor.model_validate(value)
                except Exception as exc:
                    raise ContractError(
                        f"Invalid dataset descriptor for {label}: {exc}",
                        code=error_code,
                    ) from exc
            else:
                raise ContractError(
                    f"Expected DatasetDescriptor for {label}, got {type(value).__name__}.",
                    code=error_code,
                )

        case PortType.ARTIFACT_REF:
            if isinstance(value, ArtifactReference):
                normalized = value
            elif isinstance(value, dict):
                try:
                    normalized = ArtifactReference.model_validate(value)
                except Exception as exc:
                    raise ContractError(
                        f"Invalid artifact reference for {label}: {exc}",
                        code=error_code,
                    ) from exc
            else:
                raise ContractError(
                    f"Expected ArtifactReference for {label}, got {type(value).__name__}.",
                    code=error_code,
                )

    _check_payload_size(normalized, limits, spec.name)
    return normalized
