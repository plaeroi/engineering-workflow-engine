"""An external grant belongs to one application-created workflow object."""

import pytest

from ewe import (
    OperationCategory,
    OperationRegistry,
    OperationSpec,
    PortSpec,
    PortType,
    SideEffectClass,
    WorkflowBuilder,
)
from ewe.planning.planner import compile_execution_plan
from ewe.registry.contracts import DeterminismLevel
from ewe.registry.external import BoundExternalRegistry
from ewe.runtime.cache.store import is_cache_eligible
from ewe.runtime.engine import execute_plan
from ewe.validation.validator import validate_workflow


def test_external_grant_is_local_and_not_serializable() -> None:
    calls = []
    spec = OperationSpec(
        operation_id="example.submit",
        version="1.0.0",
        name="Submit",
        category=OperationCategory.EXTERNAL_INTEGRATION,
        side_effect=SideEffectClass.EXTERNAL_INTERACTION,
        determinism=DeterminismLevel.NON_DETERMINISTIC,
        outputs=(PortSpec(name="ok", port_type=PortType.BOOLEAN),),
    )

    def handler(_inputs, _config):
        calls.append(1)
        return {"ok": True}

    builder = WorkflowBuilder("fixed", "Fixed")
    builder.add_node("task", "example.submit")
    workflow = builder.build()
    ordinary = OperationRegistry()
    ordinary.register(spec, handler)
    assert not validate_workflow(workflow, ordinary).valid
    bound = BoundExternalRegistry(workflow, spec, handler)
    clone = type(workflow).model_validate_json(workflow.model_dump_json())
    assert not validate_workflow(clone, bound).valid
    assert calls == []
    plan = compile_execution_plan(workflow, bound)
    assert not is_cache_eligible(plan.nodes["task"].operation)
    assert execute_plan(plan).state.value == "SUCCEEDED"
    assert calls == [1]
    for altered in (
        spec.model_copy(update={"determinism": DeterminismLevel.DECLARED_DETERMINISTIC}),
        spec.model_copy(update={"side_effect": SideEffectClass.LOCAL_WRITE}),
    ):
        with pytest.raises(ValueError):
            BoundExternalRegistry(workflow, altered, handler)
    configured = WorkflowBuilder("other", "Other")
    configured.add_node("task", "example.submit", config={"path": "external"})
    with pytest.raises(ValueError):
        BoundExternalRegistry(configured.build(), spec, handler)
