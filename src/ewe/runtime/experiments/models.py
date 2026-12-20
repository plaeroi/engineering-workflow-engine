"""Computational experiment and parameter-sweep domain models."""

from __future__ import annotations

import math
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ewe.diagnostics.models import Diagnostic
from ewe.models.workflow import WorkflowDefinition
from ewe.runtime.states import WorkflowState


class SweepCombinationMode(StrEnum):
    """Parameter combination strategy."""

    CARTESIAN = "cartesian"
    PAIRED = "paired"


class ValuesParameter(BaseModel):
    """Explicit list of parameter values."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["values"] = "values"
    name: str = Field(min_length=1, max_length=128)
    values: tuple[Any, ...] = Field(min_length=1)
    unit: str | None = None


class LinearRangeParameter(BaseModel):
    """Linearly spaced parameter range [start, stop] with explicit sample count."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["linear"] = "linear"
    name: str = Field(min_length=1, max_length=128)
    start: float
    stop: float
    count: int = Field(ge=1, le=10_000)
    unit: str | None = None

    @model_validator(mode="after")
    def _validate_range(self) -> LinearRangeParameter:
        if not math.isfinite(self.start) or not math.isfinite(self.stop):
            raise ValueError("LinearRangeParameter start and stop must be finite.")
        if self.count > 1 and self.start == self.stop:
            raise ValueError("start and stop must differ when count > 1.")
        return self


class LogRangeParameter(BaseModel):
    """Logarithmically spaced parameter range [start, stop] with explicit sample count."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["log"] = "log"
    name: str = Field(min_length=1, max_length=128)
    start: float = Field(gt=0.0)
    stop: float = Field(gt=0.0)
    count: int = Field(ge=1, le=10_000)
    unit: str | None = None

    @model_validator(mode="after")
    def _validate_range(self) -> LogRangeParameter:
        if not math.isfinite(self.start) or not math.isfinite(self.stop):
            raise ValueError("LogRangeParameter start and stop must be finite.")
        if self.count > 1 and self.start == self.stop:
            raise ValueError("start and stop must differ when count > 1.")
        return self


ParameterSpec = Annotated[
    ValuesParameter | LinearRangeParameter | LogRangeParameter,
    Field(discriminator="kind"),
]


class ObjectiveSpec(BaseModel):
    """Explicit scalar objective declaration for design-space ranking."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    output_name: str = Field(min_length=1, max_length=128)
    direction: Literal["minimize", "maximize"] = "maximize"


class DesignConstraintSpec(BaseModel):
    """Restricted declarative inequality/equality constraint on a scalar workflow output."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    output_name: str = Field(min_length=1, max_length=128)
    operator: Literal["lt", "le", "gt", "ge", "eq"]
    threshold: float

    @model_validator(mode="after")
    def _validate_finite(self) -> DesignConstraintSpec:
        if not math.isfinite(self.threshold):
            raise ValueError("Constraint threshold must be finite.")
        return self


class ExperimentDefinition(BaseModel):
    """Authoritative definition of a bounded computational parameter-sweep experiment."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    experiment_id: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=256)
    workflow: WorkflowDefinition
    parameters: tuple[ParameterSpec, ...] = Field(min_length=1)
    combination_mode: SweepCombinationMode = SweepCombinationMode.CARTESIAN
    base_inputs: dict[str, Any] = Field(default_factory=dict)
    objective: ObjectiveSpec | None = None
    constraints: tuple[DesignConstraintSpec, ...] = ()
    max_cases: int = Field(default=256, ge=1, le=50_000)


class ExperimentCaseResult(BaseModel):
    """Execution outcome for a single parameter-sweep case."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    case_index: int = Field(ge=0)
    case_id: str
    parameters: dict[str, Any]
    state: WorkflowState
    outputs: dict[str, Any] = Field(default_factory=dict)
    feasible: bool | None = None
    diagnostics: tuple[Diagnostic, ...] = ()
    run_id: str
    duration_seconds: float = Field(ge=0.0)


class ExperimentResult(BaseModel):
    """Structured result of a bounded parameter-sweep experiment."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    experiment_id: str
    workflow_id: str
    total_cases: int = Field(ge=0)
    completed_cases: int = Field(ge=0)
    succeeded_cases: int = Field(ge=0)
    failed_cases: int = Field(ge=0)
    cancelled_cases: int = Field(ge=0)
    cases: tuple[ExperimentCaseResult, ...] = ()
    summary: dict[str, Any] = Field(default_factory=dict)
    best_observed_case: ExperimentCaseResult | None = None
    duration_seconds: float = Field(ge=0.0)
