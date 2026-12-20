"""Concurrency, deep immutability, retry, and real spawn-process worker tests."""

from __future__ import annotations

import threading

import pytest

from ewe import (
    CancellationToken,
    ErrorCode,
    ExecutionMode,
    ExecutionPolicy,
    FailurePolicy,
    NodeState,
    OperationCategory,
    OperationRegistry,
    OperationSpec,
    PortSpec,
    PortType,
    RetryPolicy,
    TimeoutPolicy,
    WorkflowBuilder,
    WorkflowEngine,
    WorkflowState,
)
from ewe.exceptions import EweError
from ewe.operations import register_builtin_operations
from ewe.runtime.workers.process import ProcessWorkerBackend


def test_recursive_deep_immutability() -> None:
    builder = WorkflowBuilder("deep_rec", "Recursive Immutability")
    builder.add_node(
        "arr",
        "core.constant_array",
        config={"values": [1.0, 2.0, 3.0]},
        metadata={"nested": {"tag": "v1"}},
    )
    builder.declare_output("vals", "arr", "values")
    wf = builder.build()

    with pytest.raises((TypeError, AttributeError)):
        wf.nodes[0].config["values"].append(99.0)  # type: ignore[union-attr]
    with pytest.raises(TypeError):
        wf.nodes[0].metadata["nested"]["tag"] = "mutated"  # type: ignore[index]

    engine = WorkflowEngine()
    spec = engine.registry.get("core.constant_array", "1.0.0").spec
    with pytest.raises(TypeError):
        spec.config_schema["properties"]["values"] = {}  # type: ignore[index]

    plan = engine.plan(wf)
    with pytest.raises((TypeError, AttributeError)):
        plan.nodes["arr"].validated_config["values"].append(99.0)  # type: ignore[union-attr]


def test_thread_mode_true_parallel_overlap_and_peak_concurrency() -> None:
    barrier = threading.Barrier(2, timeout=3.0)
    registry = OperationRegistry()
    register_builtin_operations(registry)

    def _barrier_op(inputs: dict[str, object], _cfg: dict[str, object]) -> dict[str, object]:
        barrier.wait()
        return {"value": float(inputs["x"]) * 2.0}  # type: ignore[arg-type]

    registry.register(
        OperationSpec(
            operation_id="test.barrier_double",
            version="1.0.0",
            name="Barrier Double",
            category=OperationCategory.MATHEMATICS,
            inputs=(PortSpec(name="x", port_type=PortType.FLOAT),),
            outputs=(PortSpec(name="value", port_type=PortType.FLOAT),),
        ),
        _barrier_op,
    )

    b = WorkflowBuilder("par_barrier", "Parallel Barrier")
    b.add_node("b1", "test.barrier_double")
    b.bind_literal("b1", "x", 5.0)
    b.add_node("b2", "test.barrier_double")
    b.bind_literal("b2", "x", 7.0)
    b.add_node("sum_node", "math.add")
    b.connect("b1", "value", "sum_node", "a")
    b.connect("b2", "value", "sum_node", "b")
    b.declare_output("total", "sum_node", "result")

    engine = WorkflowEngine(registry=registry)
    policy = ExecutionPolicy(mode=ExecutionMode.THREAD, max_concurrent_nodes=2)
    res = engine.run(b.build(), policy=policy)
    assert res.state == WorkflowState.SUCCEEDED
    assert res.outputs["total"] == 24.0
    assert res.metrics is not None
    assert res.metrics.peak_observed_concurrency == 2


def test_thread_mode_continue_independent_and_retry() -> None:
    attempts = 0
    registry = OperationRegistry()
    register_builtin_operations(registry)

    def _flaky_op(_inp: dict[str, object], _cfg: dict[str, object]) -> dict[str, object]:
        nonlocal attempts
        attempts += 1
        if attempts < 2:
            raise EweError("transient", code=ErrorCode.INTERNAL_ERROR)
        return {"value": 99.0}

    registry.register(
        OperationSpec(
            operation_id="test.flaky",
            version="1.0.0",
            name="Flaky",
            category=OperationCategory.MATHEMATICS,
            inputs=(),
            outputs=(PortSpec(name="value", port_type=PortType.FLOAT),),
        ),
        _flaky_op,
    )

    b = WorkflowBuilder("retry_wf", "Retry")
    b.add_node("flaky", "test.flaky")
    b.declare_output("v", "flaky", "value")
    policy = ExecutionPolicy(
        mode=ExecutionMode.THREAD,
        retry_policy=RetryPolicy(max_attempts=3, retryable_error_codes=(ErrorCode.INTERNAL_ERROR,)),
    )
    res = WorkflowEngine(registry=registry).run(b.build(), policy=policy)
    assert res.state == WorkflowState.SUCCEEDED
    assert res.outputs["v"] == 99.0
    assert attempts == 2

    # Deterministic INVALID_INPUT is never retried even with max_attempts=3
    b_div = WorkflowBuilder("no_retry_div", "No Retry Div")
    b_div.add_node("div", "math.divide")
    b_div.bind_literal("div", "numerator", 1.0)
    b_div.bind_literal("div", "denominator", 0.0)
    b_div.add_node("ok", "core.constant_scalar", config={"value": 5.0})
    b_div.declare_output("ok", "ok", "value")
    res_div = WorkflowEngine(registry=registry).run(
        b_div.build(),
        policy=ExecutionPolicy(
            mode=ExecutionMode.THREAD,
            failure_policy=FailurePolicy.CONTINUE_INDEPENDENT,
            retry_policy=RetryPolicy(
                max_attempts=3, retryable_error_codes=(ErrorCode.INTERNAL_ERROR,)
            ),
        ),
    )
    assert res_div.state == WorkflowState.FAILED
    assert res_div.node_results["div"].state == NodeState.FAILED
    assert res_div.node_results["ok"].state == NodeState.SUCCEEDED


def test_real_windows_spawn_process_mode_and_deadline_termination() -> None:
    b = WorkflowBuilder("proc_aero", "Process Aero")
    b.add_node("q", "aero.dynamic_pressure")
    b.bind_literal("q", "density", 1.225)
    b.bind_literal("q", "velocity", 100.0)
    b.add_node("lift", "aero.lift_force")
    b.connect("q", "dynamic_pressure", "lift", "dynamic_pressure")
    b.bind_literal("lift", "reference_area", 20.0)
    b.bind_literal("lift", "lift_coefficient", 0.5)
    b.declare_output("lift", "lift", "lift_force")

    engine = WorkflowEngine()
    res = engine.run(
        b.build(),
        policy=ExecutionPolicy(
            mode=ExecutionMode.PROCESS,
            max_worker_processes=2,
            native_threads_per_worker=1,
        ),
    )
    assert res.state == WorkflowState.SUCCEEDED
    assert res.outputs["lift"] == pytest.approx(61250.0, rel=1e-12)

    # Real process termination on tight deadline for heavy SVD
    n = 350
    mat = {"rows": [[2.0 if i == j else 0.01 for j in range(n)] for i in range(n)]}
    b_svd = WorkflowBuilder("proc_timeout", "Process Timeout")
    b_svd.add_node("svd", "math.svd")
    b_svd.bind_literal("svd", "matrix", mat)
    b_svd.declare_output("s", "svd", "singular_values")
    res_to = engine.run(
        b_svd.build(),
        policy=ExecutionPolicy(
            mode=ExecutionMode.PROCESS,
            timeout_policy=TimeoutPolicy(node_timeout_seconds=0.001, termination_grace_seconds=0.1),
        ),
    )
    assert res_to.state == WorkflowState.FAILED
    assert res_to.node_results["svd"].state == NodeState.FAILED

    # Non-allowlisted custom operation rejected in PROCESS mode
    reg = OperationRegistry()
    reg.register(
        OperationSpec(
            operation_id="custom.untrusted_for_proc",
            version="1.0.0",
            name="Custom",
            category=OperationCategory.MATHEMATICS,
            inputs=(),
            outputs=(PortSpec(name="x", port_type=PortType.FLOAT),),
        ),
        lambda _i, _c: {"x": 1.0},
    )
    backend = ProcessWorkerBackend()
    outcome = backend.execute_node(
        reg.get("custom.untrusted_for_proc", "1.0.0"),
        {},
        {},
        timeout_seconds=5.0,
        grace_seconds=0.5,
        cancellation_token=CancellationToken(),
        native_threads=1,
    )
    assert outcome.status == "FAILED"
    assert outcome.error_code == ErrorCode.UNKNOWN_OPERATION
