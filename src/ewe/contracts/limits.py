"""Configurable resource boundary definitions for EWE."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class ResourceLimits(BaseModel):
    """Conservative, explicit resource limits for workflow validation and execution."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    max_nodes: int = Field(default=256, ge=1, le=10_000)
    max_edges: int = Field(default=1024, ge=0, le=50_000)
    max_graph_depth: int = Field(default=128, ge=1, le=2048)
    max_serialized_bytes: int = Field(default=1_048_576, ge=256, le=16_777_216)
    max_config_bytes: int = Field(default=65_536, ge=64, le=1_048_576)
    max_json_depth: int = Field(default=32, ge=4, le=256)
    max_array_length: int = Field(default=100_000, ge=1, le=1_000_000)
    max_payload_bytes: int = Field(default=2_097_152, ge=256, le=33_554_432)
    max_retained_events: int = Field(default=10_000, ge=10, le=100_000)

    # Scientific computation bounds (Phase 02)
    max_matrix_rows: int = Field(default=512, ge=1, le=4096)
    max_matrix_cols: int = Field(default=512, ge=1, le=4096)
    max_matrix_elements: int = Field(default=262_144, ge=1, le=4_194_304)
    max_dataset_rows: int = Field(default=100_000, ge=1, le=1_000_000)
    max_dataset_columns: int = Field(default=256, ge=1, le=4096)
    max_interpolation_samples: int = Field(default=50_000, ge=2, le=500_000)
    max_regression_degree: int = Field(default=12, ge=1, le=32)
    max_root_iterations: int = Field(default=1000, ge=1, le=50_000)
    max_integration_samples: int = Field(default=100_000, ge=2, le=1_000_000)

    # Aggregate workflow & experiment bounds (Phase 03)
    max_total_workflow_elements: int = Field(default=1_000_000, ge=1, le=50_000_000)
    max_total_output_bytes: int = Field(default=33_554_432, ge=1024, le=268_435_456)
    max_experiment_cases: int = Field(default=1_000, ge=1, le=50_000)


DEFAULT_RESOURCE_LIMITS = ResourceLimits()
