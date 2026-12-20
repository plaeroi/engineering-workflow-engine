"""Integration tests for execution lifecycle, failure propagation, cancellation, provenance, and CLI."""

from __future__ import annotations

from pathlib import Path

import pytest

from ewe import (
    CancellationToken,
    ErrorCode,
    ExecutionError,
    FailurePolicy,
    NodeState,
    OperationCategory,
    OperationRegistry,
    OperationSpec,
    PortSpec,
    PortType,
    WorkflowBuilder,
    WorkflowEngine,
    WorkflowState,
)
from ewe.cli.main import main as cli_main
from ewe.operations import register_builtin_operations
from ewe.runtime import transition_node_state, transition_workflow_state


def test_successful_execution_provenance_and_independent_runs() -> None:
    builder = WorkflowBuilder("math_pipe", "Math Pipe")
    builder.add_node("arr", "core.constant_array", config={"values": [2.0, 4.0, 6.0, 8.0]})
    builder.add_node("mean", "math.mean")
    builder.add_node("scale", "math.linear_transform", config={"scale": 3.0, "offset": 1.0})
    builder.connect("arr", "values", "mean", "values")
    builder.connect("mean", "mean", "scale", "x")
    builder.declare_output("mean", "mean", "mean")
    builder.declare_output("scaled", "scale", "y")

    engine = WorkflowEngine()
    wf = builder.build()
    r1 = engine.run(wf)
    r2 = engine.run(wf)

    assert r1.state == WorkflowState.SUCCEEDED
    assert r2.state == WorkflowState.SUCCEEDED
    assert r1.outputs == {"mean": 5.0, "scaled": 16.0}
    assert r2.outputs == r1.outputs
    assert r1.run_id != r2.run_id
    assert r1.semantic_digest == r2.semantic_digest
    assert r1.provenance.workflow_output_digests == r2.provenance.workflow_output_digests

    # Monotonic event sequence numbers
    seqs = [e.sequence for e in r1.events]
    assert seqs == list(range(1, len(seqs) + 1))


def test_failure_propagation_and_independent_branch_policies() -> None:
    builder = WorkflowBuilder("fail_prop", "Failure Propagation")
    builder.add_node("bad_div", "math.divide")
    builder.bind_literal("bad_div", "numerator", 10.0)
    builder.bind_literal("bad_div", "denominator", 0.0)

    builder.add_node("downstream", "math.linear_transform", config={"scale": 2.0, "offset": 0.0})
    builder.connect("bad_div", "result", "downstream", "x")

    builder.add_node("independent", "core.constant_scalar", config={"value": 42.0})
    builder.declare_output("ind_out", "independent", "value")

    engine = WorkflowEngine()
    wf = builder.build()

    # Default FAIL_FAST: bad_div fails, downstream (and any unexecuted node after) is skipped
    res_ff = engine.run(wf, failure_policy=FailurePolicy.FAIL_FAST)
    assert res_ff.state == WorkflowState.FAILED
    assert res_ff.node_results["bad_div"].state == NodeState.FAILED
    assert res_ff.node_results["downstream"].state == NodeState.SKIPPED

    # CONTINUE_INDEPENDENT: independent branch succeeds, downstream still skipped
    res_ci = engine.run(wf, failure_policy=FailurePolicy.CONTINUE_INDEPENDENT)
    assert res_ci.state == WorkflowState.FAILED
    assert res_ci.node_results["bad_div"].state == NodeState.FAILED
    assert res_ci.node_results["downstream"].state == NodeState.SKIPPED
    assert res_ci.node_results["independent"].state == NodeState.SUCCEEDED


def test_cooperative_cancellation_between_nodes() -> None:
    token = CancellationToken()

    def _cancelling_op(inputs: dict[str, object], _cfg: dict[str, object]) -> dict[str, object]:
        token.cancel("Cancelled after first node")
        return {"value": inputs["value"]}

    registry = OperationRegistry()
    register_builtin_operations(registry)
    registry.register(
        OperationSpec(
            operation_id="test.canceller",
            version="1.0.0",
            name="Canceller",
            category=OperationCategory.TRANSFORMATION,
            inputs=(PortSpec(name="value", port_type=PortType.FLOAT),),
            outputs=(PortSpec(name="value", port_type=PortType.FLOAT),),
        ),
        _cancelling_op,
    )

    builder = WorkflowBuilder("cancel_test", "Cancel Test")
    builder.add_node("step1", "test.canceller")
    builder.bind_literal("step1", "value", 5.0)
    builder.add_node("step2", "math.linear_transform", config={"scale": 2.0, "offset": 0.0})
    builder.connect("step1", "value", "step2", "x")
    builder.declare_output("out", "step2", "y")

    engine = WorkflowEngine(registry=registry)
    res = engine.run(builder.build(), cancellation_token=token)
    assert res.state == WorkflowState.CANCELLED
    assert res.node_results["step1"].state == NodeState.SUCCEEDED
    assert res.node_results["step2"].state == NodeState.CANCELLED


def test_illegal_state_transitions_rejected() -> None:
    with pytest.raises(ExecutionError):
        transition_workflow_state(WorkflowState.SUCCEEDED, WorkflowState.RUNNING)
    with pytest.raises(ExecutionError):
        transition_node_state(NodeState.FAILED, NodeState.SUCCEEDED, node_id="n1")


def test_operation_version_mismatch_and_invalid_handler_output() -> None:
    engine = WorkflowEngine()
    b_ver = WorkflowBuilder("ver_mismatch", "Version Mismatch")
    b_ver.add_node("c1", "core.constant_scalar", version="2.0.0", config={"value": 1.0})
    val = engine.validate(b_ver.build())
    assert not val.valid
    assert val.errors[0].code == ErrorCode.UNSUPPORTED_OPERATION_VERSION

    # Invalid handler output (non-dict / missing output port)
    registry = OperationRegistry()
    registry.register(
        OperationSpec(
            operation_id="test.bad_out",
            version="1.0.0",
            name="Bad Out",
            category=OperationCategory.MATHEMATICS,
            inputs=(),
            outputs=(PortSpec(name="y", port_type=PortType.FLOAT),),
        ),
        lambda _inp, _cfg: {"y": float("nan")},
    )
    eng2 = WorkflowEngine(registry=registry)
    b_out = WorkflowBuilder("bad_out_wf", "Bad Out")
    b_out.add_node("n1", "test.bad_out")
    b_out.declare_output("y", "n1", "y")
    res = eng2.run(b_out.build())
    assert res.state == WorkflowState.FAILED
    assert res.node_results["n1"].state == NodeState.FAILED


def test_cli_commands_and_examples() -> None:
    examples_dir = Path(__file__).resolve().parents[2] / "examples"
    assert cli_main(["info"]) == 0
    assert cli_main(["operations", "list"]) == 0
    assert (
        cli_main(["workflow", "validate", str(examples_dir / "example_a_math_pipeline.json")]) == 0
    )
    assert (
        cli_main(["workflow", "plan", str(examples_dir / "example_b_aerospace_forces.json")]) == 0
    )
    assert cli_main(["workflow", "run", str(examples_dir / "example_b_aerospace_forces.json")]) == 0
    assert (
        cli_main(["workflow", "run", str(examples_dir / "example_c_failure_propagation.json")]) == 1
    )
