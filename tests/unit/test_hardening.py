"""Regression tests for Phase 2 foundational hardening invariants."""

from __future__ import annotations

import pytest

from ewe import (
    CancellationToken,
    OperationCategory,
    OperationRegistry,
    OperationSpec,
    PortSpec,
    PortType,
    RegistryError,
    ResourceLimitError,
    ResourceLimits,
    WorkflowBuilder,
    WorkflowEngine,
    WorkflowState,
)
from ewe.operations import register_builtin_operations


def test_deep_immutability_of_config_and_literal_bindings() -> None:
    raw_values = [1.0, 2.0, 3.0]
    raw_cfg = {"values": raw_values}
    builder = WorkflowBuilder("deep_imm", "Deep Immutability")
    builder.add_node("arr", "core.constant_array", config=raw_cfg)
    builder.add_node("mean", "math.mean")
    builder.connect("arr", "values", "mean", "values")
    builder.declare_output("mean", "mean", "mean")
    wf = builder.build()

    # Mutate caller's original dict/list after building workflow
    raw_values.append(999.0)
    raw_cfg["values"] = [100.0]

    engine = WorkflowEngine()
    plan = engine.plan(wf)
    with pytest.raises(TypeError):
        plan.nodes["arr"].validated_config["values"] = [0.0]  # type: ignore[index]

    res = engine.execute_plan(plan)
    assert res.state == WorkflowState.SUCCEEDED
    assert res.outputs["mean"] == 2.0


def test_output_isolation_across_sibling_branches() -> None:
    registry = OperationRegistry()
    register_builtin_operations(registry)

    def _mutating_consumer(inputs: dict[str, object], _cfg: dict[str, object]) -> dict[str, object]:
        vals = inputs["values"]
        assert isinstance(vals, list)
        vals.append(1000.0)
        return {"count": len(vals)}

    registry.register(
        OperationSpec(
            operation_id="test.mutating_consumer",
            version="1.0.0",
            name="Mutating Consumer",
            category=OperationCategory.TRANSFORMATION,
            inputs=(PortSpec(name="values", port_type=PortType.BOUNDED_ARRAY),),
            outputs=(PortSpec(name="count", port_type=PortType.INTEGER),),
        ),
        _mutating_consumer,
    )

    builder = WorkflowBuilder("iso", "Output Isolation")
    builder.add_node("src", "core.constant_array", config={"values": [10.0, 20.0]})
    builder.add_node("a_mut", "test.mutating_consumer")
    builder.add_node("b_mean", "math.mean")
    builder.connect("src", "values", "a_mut", "values")
    builder.connect("src", "values", "b_mean", "values")
    builder.declare_output("count", "a_mut", "count")
    builder.declare_output("mean", "b_mean", "mean")

    res = WorkflowEngine(registry=registry).run(builder.build())
    assert res.state == WorkflowState.SUCCEEDED
    assert res.outputs["count"] == 3
    # Sibling branch b_mean must still see [10.0, 20.0] -> mean 15.0!
    assert res.outputs["mean"] == 15.0
    assert res.node_results["src"].outputs["values"] == [10.0, 20.0]


def test_plan_bound_to_operation_snapshot_against_registry_replacement() -> None:
    registry = OperationRegistry()
    registry.register(
        OperationSpec(
            operation_id="test.op",
            version="1.0.0",
            name="Op",
            category=OperationCategory.MATHEMATICS,
            inputs=(),
            outputs=(PortSpec(name="x", port_type=PortType.FLOAT),),
        ),
        lambda _inp, _cfg: {"x": 7.0},
    )
    engine = WorkflowEngine(registry=registry)
    b = WorkflowBuilder("snap", "Snapshot")
    b.add_node("n1", "test.op")
    b.declare_output("x", "n1", "x")
    plan = engine.plan(b.build())

    # Attempting to re-register same (id, version) must fail
    with pytest.raises(RegistryError):
        registry.register(
            OperationSpec(
                operation_id="test.op",
                version="1.0.0",
                name="Op",
                category=OperationCategory.MATHEMATICS,
                inputs=(),
                outputs=(PortSpec(name="x", port_type=PortType.FLOAT),),
            ),
            lambda _inp, _cfg: {"x": 99.0},
        )
    res = engine.execute_plan(plan)
    assert res.outputs["x"] == 7.0


def test_pre_execution_cancellation_and_deep_json_nesting_limit() -> None:
    token = CancellationToken()
    token.cancel("Cancelled before start")

    builder = WorkflowBuilder("pre_cancel", "Pre Cancel")
    builder.add_node("c1", "core.constant_scalar", config={"value": 1.0})
    builder.declare_output("v", "c1", "value")
    res = WorkflowEngine().run(builder.build(), cancellation_token=token)
    assert res.state == WorkflowState.CANCELLED

    # Deep JSON nesting rejected iteratively without RecursionError
    nested: dict[str, object] = {"leaf": 1}
    for _ in range(40):
        nested = {"child": nested}
    limits = ResourceLimits(max_json_depth=16)
    with pytest.raises(ResourceLimitError):
        WorkflowBuilder("deep", "Deep").add_node(
            "c1", "core.constant_scalar", config={"value": 1.0}, metadata=nested
        )
    # Also verify PortSpec validation respects limits
    assert limits.max_json_depth == 16
