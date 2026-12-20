"""Local finite-difference sensitivity studies for EWE workflows."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from ewe.exceptions import ExecutionError
from ewe.models.workflow import WorkflowDefinition
from ewe.planning.planner import compile_execution_plan
from ewe.registry.registry import OperationRegistry
from ewe.runtime.engine import execute_plan
from ewe.runtime.policies import ExecutionPolicy
from ewe.runtime.states import WorkflowState


class SensitivityStudySpec(BaseModel):
    """Specification for a one-factor-at-a-time local finite-difference sensitivity study."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    workflow: WorkflowDefinition
    base_inputs: dict[str, Any]
    parameter_name: str = Field(min_length=1)
    perturbation_delta: float = Field(gt=0.0)
    output_name: str = Field(min_length=1)
    method: Literal["central", "forward"] = "central"
    parameter_unit: str | None = None
    output_unit: str | None = None


def run_local_sensitivity(
    spec: SensitivityStudySpec,
    registry: OperationRegistry,
    *,
    policy: ExecutionPolicy | None = None,
) -> dict[str, Any]:
    """Run local finite-difference sensitivity analysis around base_inputs."""
    effective_policy = policy or ExecutionPolicy()
    plan = compile_execution_plan(spec.workflow, registry, limits=effective_policy.limits)
    if spec.parameter_name not in spec.base_inputs:
        raise ExecutionError(f"Parameter '{spec.parameter_name}' is missing from base_inputs.")
    p0 = float(spec.base_inputs[spec.parameter_name])
    dp = spec.perturbation_delta

    def _eval(val: float) -> float:
        inp = dict(spec.base_inputs)
        inp[spec.parameter_name] = val
        res = execute_plan(plan, inputs=inp, policy=effective_policy)
        if res.state != WorkflowState.SUCCEEDED or spec.output_name not in res.outputs:
            raise ExecutionError(f"Sensitivity evaluation failed at {spec.parameter_name}={val}.")
        return float(res.outputs[spec.output_name])

    f0 = _eval(p0)
    f_plus = _eval(p0 + dp)
    if spec.method == "central":
        f_minus = _eval(p0 - dp)
        df_dp = (f_plus - f_minus) / (2.0 * dp)
    else:
        df_dp = (f_plus - f0) / dp

    rel_sens: float | None = None
    if f0 != 0.0 and p0 != 0.0:
        rel_sens = (p0 / f0) * df_dp

    return {
        "parameter_name": spec.parameter_name,
        "output_name": spec.output_name,
        "method": spec.method,
        "scope": "local_finite_difference_only",
        "base_parameter": p0,
        "base_output": f0,
        "perturbation_delta": dp,
        "local_sensitivity": df_dp,
        "relative_sensitivity": rel_sens,
        "parameter_unit": spec.parameter_unit,
        "output_unit": spec.output_unit,
    }
