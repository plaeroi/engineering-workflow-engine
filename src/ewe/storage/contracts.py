"""Storage configuration, limits, and workspace manifest contracts."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from ewe.version import DB_SCHEMA_VERSION, WORKSPACE_FORMAT_VERSION, __version__


class WorkspaceAccessMode(StrEnum):
    """Supported workspace concurrency access modes."""

    READ_ONLY = "read_only"
    SINGLE_WRITER = "single_writer"


class StorageLimits(BaseModel):
    """Bounded storage, archive, and query limits."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    max_artifact_bytes: int = Field(default=33_554_432, ge=1024, le=536_870_912)
    max_workspace_artifacts_bytes: int = Field(default=1_073_741_824, ge=10_240)
    max_bundle_files: int = Field(default=10_000, ge=1, le=100_000)
    max_bundle_compressed_bytes: int = Field(default=67_108_864, ge=1024)
    max_bundle_uncompressed_bytes: int = Field(default=268_435_456, ge=1024)
    max_zip_expansion_ratio: float = Field(default=20.0, ge=1.0, le=100.0)
    max_query_limit: int = Field(default=1000, ge=1, le=10_000)


class WorkspaceManifest(BaseModel):
    """Persisted workspace.json metadata."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    workspace_id: str = Field(min_length=1, max_length=128)
    format_version: str = WORKSPACE_FORMAT_VERSION
    db_schema_version: int = DB_SCHEMA_VERSION
    created_at_utc: datetime
    runtime_version: str = __version__
    storage_limits: StorageLimits = Field(default_factory=StorageLimits)
