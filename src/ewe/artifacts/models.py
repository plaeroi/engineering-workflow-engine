"""Immutable scientific artifact and dataset metadata contracts."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from ewe.version import ARTIFACT_FORMAT_VERSION


class ArtifactCategory(StrEnum):
    """Supported scientific and workflow artifact categories."""

    SCALAR_RESULT = "scalar_result"
    NUMERICAL_ARRAY = "numerical_array"
    MATRIX = "matrix"
    TABULAR_DATASET = "tabular_dataset"
    TIME_SERIES = "time_series"
    VECTOR_DATASET = "vector_dataset"
    PLOT_DESCRIPTOR = "plot_descriptor"
    WORKFLOW_DEFINITION = "workflow_definition"
    EXECUTION_MANIFEST = "execution_manifest"
    EXPERIMENT_RESULT = "experiment_result"
    VALIDATION_REPORT = "validation_report"
    EXTERNAL_FILE_REF = "external_file_ref"


class ScientificDatasetSchema(BaseModel):
    """Durable schema metadata for tabular and structured scientific datasets."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    column_names: tuple[str, ...] = Field(min_length=1)
    column_types: dict[str, str] = Field(default_factory=dict)
    units: dict[str, str] = Field(default_factory=dict)
    quantity_kinds: dict[str, str] = Field(default_factory=dict)
    missing_value_convention: str = "null"
    reference_frame: str | None = None
    row_count: int = Field(ge=0)
    sampling_metadata: dict[str, Any] = Field(default_factory=dict)
    assumptions: tuple[str, ...] = ()


class ArtifactMetadata(BaseModel):
    """Immutable metadata record for a content-addressed scientific artifact.

    Content identity (`content_digest`) is strictly separated from creation
    timestamp and provenance context so identical bytes can carry multiple
    distinct scientific provenance relationships.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    artifact_id: str = Field(min_length=1, max_length=128)
    content_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    hash_algorithm: Literal["sha256"] = "sha256"
    format_version: str = ARTIFACT_FORMAT_VERSION
    category: ArtifactCategory
    media_type: str = Field(min_length=1, max_length=128)
    byte_size: int = Field(ge=0)
    quantity_kind: str | None = None
    unit: str | None = None
    reference_frame: str | None = None
    shape: tuple[int, ...] | None = None
    dtype: str | None = None
    producer_operation_id: str | None = None
    producer_operation_version: str | None = None
    run_id: str | None = None
    node_id: str | None = None
    scientific_metadata: dict[str, Any] = Field(default_factory=dict)
    created_at_utc: datetime
