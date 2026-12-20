"""Immutable workflow domain models for EWE."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer, field_validator

from ewe.contracts.immutability import FrozenAny, FrozenDict, freeze_value
from ewe.contracts.ports import PortType, _ensure_finite_json_structure
from ewe.version import WORKFLOW_SCHEMA_VERSION

_ID_PATTERN = r"^[a-zA-Z0-9][a-zA-Z0-9_.\-]*$"
_SEMVER_PATTERN = r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$"


class NodePosition(BaseModel):
    """Visual canvas coordinates for a node (non-semantic)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    x: float = 0.0
    y: float = 0.0


class WorkflowVisualMetadata(BaseModel):
    """Visual presentation metadata kept separate from execution semantics."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    node_positions: dict[str, NodePosition] = Field(default_factory=dict)
    viewport: dict[str, float] = Field(default_factory=dict)
    annotations: dict[str, Any] = Field(default_factory=dict)


class LiteralInputBinding(BaseModel):
    """Static literal value bound directly to a node input port."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["literal"] = "literal"
    value: FrozenAny = None

    @field_validator("value")
    @classmethod
    def _validate_finite(cls, raw: Any) -> Any:
        if raw is not None:
            _ensure_finite_json_structure(raw, "binding.value")
            return freeze_value(raw)
        return raw


class WorkflowInputBinding(BaseModel):
    """Binding from a declared workflow-level input to a node input port."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["workflow_input"] = "workflow_input"
    input_name: str = Field(min_length=1, max_length=128, pattern=_ID_PATTERN)


InputBinding = Annotated[
    LiteralInputBinding | WorkflowInputBinding,
    Field(discriminator="kind"),
]


class WorkflowNode(BaseModel):
    """A single operation instance within a workflow DAG."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    node_id: str = Field(min_length=1, max_length=128, pattern=_ID_PATTERN)
    operation_id: str = Field(min_length=1, max_length=128, pattern=_ID_PATTERN)
    operation_version: str = Field(pattern=_SEMVER_PATTERN)
    display_name: str = Field(min_length=1, max_length=256)
    config: FrozenDict = Field(default_factory=dict)
    input_bindings: Annotated[
        Mapping[str, InputBinding],
        PlainSerializer(dict, return_type=dict[str, InputBinding]),
    ] = Field(default_factory=dict)
    metadata: FrozenDict = Field(default_factory=dict)

    @field_validator("config", "metadata")
    @classmethod
    def _validate_json_fields(cls, raw: Mapping[str, Any]) -> Mapping[str, Any]:
        _ensure_finite_json_structure(raw, "node_field")
        return freeze_value(raw)  # type: ignore[no-any-return]

    @field_validator("input_bindings")
    @classmethod
    def _freeze_bindings(cls, raw: Mapping[str, InputBinding]) -> Mapping[str, InputBinding]:

        return MappingProxyType(dict(raw))


class WorkflowEdge(BaseModel):
    """Directed dataflow connection from a source output port to a target input port."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source_node: str = Field(min_length=1, max_length=128, pattern=_ID_PATTERN)
    source_port: str = Field(min_length=1, max_length=128, pattern=_ID_PATTERN)
    target_node: str = Field(min_length=1, max_length=128, pattern=_ID_PATTERN)
    target_port: str = Field(min_length=1, max_length=128, pattern=_ID_PATTERN)


class WorkflowInputDecl(BaseModel):
    """Declared workflow-level input parameter."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(min_length=1, max_length=128, pattern=_ID_PATTERN)
    port_type: PortType
    required: bool = True
    allow_null: bool = False
    has_default: bool = False
    default_value: FrozenAny = None
    description: str = ""
    unit_hint: str | None = None
    quantity_kind: str | None = None

    @field_validator("default_value")
    @classmethod
    def _validate_default(cls, raw: Any) -> Any:
        if raw is not None:
            _ensure_finite_json_structure(raw, "default_value")
            return freeze_value(raw)
        return raw


class WorkflowOutputDecl(BaseModel):
    """Declared workflow-level output mapping from a node output port."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(min_length=1, max_length=128, pattern=_ID_PATTERN)
    source_node: str = Field(min_length=1, max_length=128, pattern=_ID_PATTERN)
    source_port: str = Field(min_length=1, max_length=128, pattern=_ID_PATTERN)
    description: str = ""


class WorkflowDefinition(BaseModel):
    """Authoritative, immutable representation of an EWE workflow."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    workflow_id: str = Field(min_length=1, max_length=128, pattern=_ID_PATTERN)
    name: str = Field(min_length=1, max_length=256)
    description: str = ""
    schema_version: str = Field(default=WORKFLOW_SCHEMA_VERSION, pattern=_SEMVER_PATTERN)
    revision: int = Field(default=1, ge=1)
    nodes: tuple[WorkflowNode, ...] = ()
    edges: tuple[WorkflowEdge, ...] = ()
    inputs: tuple[WorkflowInputDecl, ...] = ()
    outputs: tuple[WorkflowOutputDecl, ...] = ()
    metadata: FrozenDict = Field(default_factory=dict)
    tags: tuple[str, ...] = ()
    visual: WorkflowVisualMetadata | None = None

    @field_validator("metadata")
    @classmethod
    def _validate_metadata(cls, raw: Mapping[str, Any]) -> Mapping[str, Any]:
        _ensure_finite_json_structure(raw, "metadata")
        return freeze_value(raw)  # type: ignore[no-any-return]
