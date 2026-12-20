"""Security boundary tests for EWE Phase 1."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from ewe import (
    ErrorCode,
    OperationCategory,
    OperationRegistry,
    OperationSpec,
    PortSpec,
    PortType,
    ResourceLimits,
    SerializationError,
    SideEffectClass,
    WorkflowBuilder,
    WorkflowEngine,
    WorkflowState,
)
from ewe.operations import register_builtin_operations


def test_unregistered_operation_and_code_injection_id_rejected() -> None:
    engine = WorkflowEngine()

    # Code-injection operation_id rejected at model/JSON validation boundary
    with pytest.raises(ValidationError):
        WorkflowBuilder("sec_inject", "Code Injection").add_node("n1", "__import__('os').system")
    with pytest.raises(SerializationError):
        engine.load_json(
            '{"workflow_id":"sec","name":"sec","schema_version":"1.0.0",'
            '"nodes":[{"node_id":"n1","operation_id":"__import__(\'os\').system",'
            '"operation_version":"1.0.0","display_name":"n1"}]}'
        )

    # Valid-syntax unregistered operation_id rejected by validator
    b = WorkflowBuilder("sec_unreg", "Unregistered Op")
    b.add_node("n1", "os.system")
    val = engine.validate(b.build())
    assert not val.valid
    assert val.errors[0].code == ErrorCode.UNKNOWN_OPERATION


def test_non_pure_side_effect_operation_rejected_in_phase1() -> None:
    registry = OperationRegistry()
    register_builtin_operations(registry)
    registry.register(
        OperationSpec(
            operation_id="ext.shell_like",
            version="1.0.0",
            name="External Interaction",
            category=OperationCategory.EXTERNAL_INTEGRATION,
            side_effect=SideEffectClass.EXTERNAL_INTERACTION,
            inputs=(),
            outputs=(PortSpec(name="ok", port_type=PortType.BOOLEAN),),
        ),
        lambda _inp, _cfg: {"ok": True},
    )

    engine = WorkflowEngine(registry=registry)
    b = WorkflowBuilder("sec_side_effect", "Side Effect Policy")
    b.add_node("n1", "ext.shell_like")
    val = engine.validate(b.build())
    assert not val.valid
    assert val.errors[0].code == ErrorCode.INVALID_WORKFLOW


def test_oversized_graph_and_array_rejected() -> None:
    limits = ResourceLimits(max_nodes=2, max_edges=1, max_array_length=3)
    engine = WorkflowEngine(limits=limits)

    b_nodes = WorkflowBuilder("too_many_nodes", "Too Many Nodes")
    b_nodes.add_node("n1", "core.constant_scalar", config={"value": 1.0})
    b_nodes.add_node("n2", "core.constant_scalar", config={"value": 2.0})
    b_nodes.add_node("n3", "core.constant_scalar", config={"value": 3.0})
    val_nodes = engine.validate(b_nodes.build())
    assert not val_nodes.valid
    assert any(d.code == ErrorCode.RESOURCE_LIMIT_EXCEEDED for d in val_nodes.errors)

    b_arr = WorkflowBuilder("too_long_arr", "Too Long Array")
    b_arr.add_node("n1", "core.constant_array", config={"values": [1.0, 2.0, 3.0, 4.0]})
    b_arr.declare_output("vals", "n1", "values")
    res_arr = engine.run(b_arr.build())
    assert res_arr.state == WorkflowState.FAILED
    assert any(d.code == ErrorCode.RESOURCE_LIMIT_EXCEEDED for d in res_arr.diagnostics)


def test_unhandled_exception_does_not_leak_sensitive_details() -> None:
    secret = "SUPER_SECRET_TOKEN_VALUE_12345"

    def _leaky_op(_inp: dict[str, object], _cfg: dict[str, object]) -> dict[str, object]:
        raise RuntimeError(f"internal failure with {secret}")

    registry = OperationRegistry()
    registry.register(
        OperationSpec(
            operation_id="test.leaky",
            version="1.0.0",
            name="Leaky Op",
            category=OperationCategory.MATHEMATICS,
            inputs=(),
            outputs=(PortSpec(name="x", port_type=PortType.FLOAT),),
        ),
        _leaky_op,
    )
    engine = WorkflowEngine(registry=registry)
    b = WorkflowBuilder("sec_leak", "Sanitized Exception")
    b.add_node("n1", "test.leaky")
    res = engine.run(b.build())

    assert res.state == WorkflowState.FAILED
    for diag in res.diagnostics:
        assert secret not in diag.message
        assert "Traceback" not in diag.message
    for evt in res.events:
        assert secret not in str(evt.payload)
