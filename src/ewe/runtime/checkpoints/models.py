"""Execution checkpoint contracts."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from ewe.version import CHECKPOINT_FORMAT_VERSION


class CheckpointPolicy(StrEnum):
    """When execution checkpoints are created during a persisted run."""

    NONE = "none"
    EVERY_NODE = "every_node"
    EVERY_N_NODES = "every_n_nodes"
    BOUNDARY = "boundary"


class CheckpointRecord(BaseModel):
    """Immutable, integrity-checked execution checkpoint."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    checkpoint_id: str
    run_id: str
    workflow_id: str
    workflow_revision: int
    semantic_digest: str
    checkpoint_format_version: str = CHECKPOINT_FORMAT_VERSION
    python_version: str
    completed_nodes: tuple[str, ...] = ()
    node_states: dict[str, str] = Field(default_factory=dict)
    output_artifact_map: dict[str, str] = Field(default_factory=dict)
    integrity_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    created_at_utc: datetime
