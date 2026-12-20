"""Typed Pydantic v2 request/response contracts for EWE Studio API."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from ewe.models.workflow import WorkflowDefinition
from ewe.runtime.experiments.models import ExperimentDefinition
from ewe.runtime.experiments.sensitivity import SensitivityStudySpec
from ewe.runtime.policies import ExecutionPolicy
from ewe.storage.contracts import WorkspaceAccessMode


class AuthSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=1, max_length=512)


class ValidateWorkflowRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workflow: WorkflowDefinition


class DiffWorkflowsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    baseline: WorkflowDefinition
    modified: WorkflowDefinition


class CompareResultsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    baseline_outputs: dict[str, Any]
    modified_outputs: dict[str, Any]
    baseline_units: dict[str, str] | None = None
    modified_units: dict[str, str] | None = None


class ExecuteOperationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: str = "1.0.0"
    inputs: dict[str, Any] = Field(default_factory=dict)
    config: dict[str, Any] = Field(default_factory=dict)


class LaunchRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workflow: WorkflowDefinition
    inputs: dict[str, Any] = Field(default_factory=dict)
    policy: ExecutionPolicy = Field(default_factory=ExecutionPolicy)


class RunExperimentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    experiment: ExperimentDefinition
    policy: ExecutionPolicy = Field(default_factory=ExecutionPolicy)


class SensitivityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    study: SensitivityStudySpec
    policy: ExecutionPolicy = Field(default_factory=ExecutionPolicy)


class WorkspaceOpenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(min_length=1)
    mode: WorkspaceAccessMode = WorkspaceAccessMode.SINGLE_WRITER


class WorkspaceInitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(min_length=1)
    workspace_id: str | None = None


class InspectBundleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bundle_path: str = Field(min_length=1)


class ExportBundleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    output_path: str = Field(min_length=1)
