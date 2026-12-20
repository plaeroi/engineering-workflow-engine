"""Scientific provenance models for EWE workflow executions."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from ewe.diagnostics.models import Diagnostic
from ewe.planning.canonical import sha256_canonical
from ewe.version import PROVENANCE_SCHEMA_VERSION


def digest_port_values(values: dict[str, Any]) -> dict[str, str]:
    """Compute SHA-256 digests for each port value without storing raw sensitive payloads."""
    digests: dict[str, str] = {}
    for key in sorted(values):
        val = values[key]
        serializable = val.model_dump(mode="json") if isinstance(val, BaseModel) else val
        digests[key] = sha256_canonical(serializable)
    return digests


class NodeProvenance(BaseModel):
    """Provenance record for a single node execution."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    node_id: str
    operation_id: str
    operation_version: str
    status: str
    dependencies: tuple[str, ...] = ()
    input_digests: dict[str, str] = Field(default_factory=dict)
    output_digests: dict[str, str] = Field(default_factory=dict)
    started_at_utc: datetime | None = None
    completed_at_utc: datetime | None = None
    duration_seconds: float | None = Field(default=None, ge=0.0)
    scientific_assumptions: tuple[str, ...] = ()


class ProvenanceRecord(BaseModel):
    """Complete scientific provenance record for a single workflow execution run."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: str = PROVENANCE_SCHEMA_VERSION
    run_id: str
    plan_id: str
    workflow_id: str
    workflow_revision: int
    semantic_digest: str
    status: str
    started_at_utc: datetime
    completed_at_utc: datetime
    duration_seconds: float = Field(ge=0.0)
    runtime_version: str
    python_version: str
    platform_system: str
    platform_machine: str
    workflow_input_digests: dict[str, str] = Field(default_factory=dict)
    workflow_output_digests: dict[str, str] = Field(default_factory=dict)
    nodes: dict[str, NodeProvenance] = Field(default_factory=dict)
    diagnostics: tuple[Diagnostic, ...] = ()
