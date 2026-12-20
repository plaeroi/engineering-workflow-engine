"""Unit tests for deterministic in-memory cache, integrity, and single-flight."""

from __future__ import annotations

import concurrent.futures
import threading
from typing import Any

import pytest

from ewe import (
    CachePolicy,
    ComputationCache,
    DeterminismLevel,
    ExecutionMode,
    ExecutionPolicy,
    OperationCategory,
    OperationRegistry,
    OperationSpec,
    PortSpec,
    PortType,
    WorkflowBuilder,
    WorkflowEngine,
)
from ewe.registry.contracts import OperationHandler
from ewe.runtime.cache import compute_cache_key
from ewe.runtime.cache.persistent import has_verifiable_persistent_identity


def _default_handler(
    inputs: dict[str, Any], config: dict[str, Any], captured: int = 1
) -> dict[str, Any]:
    return {"y": captured}


def test_defaults_are_not_reused_across_persistent_sessions() -> None:
    registry = OperationRegistry()
    registry.register(
        OperationSpec(
            operation_id="test.defaults",
            version="1.0.0",
            name="Defaults",
            category=OperationCategory.MATHEMATICS,
        ),
        _default_handler,
    )
    assert not has_verifiable_persistent_identity(registry.get("test.defaults", "1.0.0"))


class _CapturedHandler:
    def __init__(self, value: int) -> None:
        self.value = value

    def __call__(self, inputs: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
        return {"y": self.value}


@pytest.mark.parametrize("kind", ["closure", "default", "callable"])
def test_shared_cache_isolates_captured_handler_instances(kind: str) -> None:
    def make_handler(value: int) -> OperationHandler:
        def closure(inputs: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
            return {"y": value}

        def default(
            inputs: dict[str, Any], config: dict[str, Any], captured: int = value
        ) -> dict[str, Any]:
            return {"y": captured}

        return {"closure": closure, "default": default, "callable": _CapturedHandler(value)}[kind]

    cache = ComputationCache()
    builder = WorkflowBuilder("captured", "Captured handler isolation")
    builder.add_node("node", "test.captured")
    builder.declare_output("y", "node", "y")
    workflow = builder.build()
    policy = ExecutionPolicy(mode=ExecutionMode.SEQUENTIAL, cache_policy=CachePolicy.READ_WRITE)
    for value in (1, 2):
        registry = OperationRegistry()
        registry.register(
            OperationSpec(
                operation_id="test.captured",
                version="1.0.0",
                name="Captured",
                category=OperationCategory.MATHEMATICS,
                outputs=(PortSpec(name="y", port_type=PortType.INTEGER),),
            ),
            make_handler(value),
        )
        engine = WorkflowEngine(registry=registry, cache=cache)
        first = engine.run(workflow, policy=policy)
        repeated = engine.run(workflow, policy=policy)
        assert first.outputs == {"y": value}
        assert repeated.outputs == {"y": value}
        assert repeated.metrics is not None and repeated.metrics.cache_hits == 1


def test_cache_hit_miss_isolation_and_nondeterministic_exclusion() -> None:
    calls = 0
    reg = OperationRegistry()

    def _det_op(inp: dict[str, object], _cfg: dict[str, object]) -> dict[str, object]:
        nonlocal calls
        calls += 1
        return {"values": [float(inp["x"]), float(inp["x"]) * 2.0]}  # type: ignore[arg-type]

    reg.register(
        OperationSpec(
            operation_id="test.det",
            version="1.0.0",
            name="Det",
            category=OperationCategory.MATHEMATICS,
            determinism=DeterminismLevel.DECLARED_DETERMINISTIC,
            inputs=(PortSpec(name="x", port_type=PortType.FLOAT),),
            outputs=(PortSpec(name="values", port_type=PortType.BOUNDED_ARRAY),),
        ),
        _det_op,
    )
    reg.register(
        OperationSpec(
            operation_id="test.nondet",
            version="1.0.0",
            name="NonDet",
            category=OperationCategory.MATHEMATICS,
            determinism=DeterminismLevel.NON_DETERMINISTIC,
            inputs=(PortSpec(name="x", port_type=PortType.FLOAT),),
            outputs=(PortSpec(name="values", port_type=PortType.BOUNDED_ARRAY),),
        ),
        _det_op,
    )

    cache = ComputationCache(max_entries=2)
    engine = WorkflowEngine(registry=reg, cache=cache)
    policy = ExecutionPolicy(mode=ExecutionMode.SEQUENTIAL, cache_policy=CachePolicy.READ_WRITE)

    b = WorkflowBuilder("c_wf", "Cache Test")
    b.add_node("n1", "test.det")
    b.bind_literal("n1", "x", 5.0)
    b.declare_output("values", "n1", "values")
    wf = b.build()

    r1 = engine.run(wf, policy=policy)
    r2 = engine.run(wf, policy=policy)
    assert r1.outputs["values"] == [5.0, 10.0]
    assert r2.outputs["values"] == [5.0, 10.0]
    assert calls == 1  # Second run hit cache!
    assert r2.metrics is not None and r2.metrics.cache_hits == 1

    # Mutating returned list does not corrupt cached entry
    r1.outputs["values"].append(999.0)
    r3 = engine.run(wf, policy=policy)
    assert r3.outputs["values"] == [5.0, 10.0]

    # Non-deterministic operation is never cached
    b_nd = WorkflowBuilder("nd_wf", "NonDet")
    b_nd.add_node("n1", "test.nondet")
    b_nd.bind_literal("n1", "x", 5.0)
    b_nd.declare_output("values", "n1", "values")
    engine.run(b_nd.build(), policy=policy)
    engine.run(b_nd.build(), policy=policy)
    assert calls == 3


def test_cache_corrupt_entry_and_lru_eviction() -> None:
    reg = OperationRegistry()
    reg.register(
        OperationSpec(
            operation_id="test.id",
            version="1.0.0",
            name="Id",
            category=OperationCategory.MATHEMATICS,
            inputs=(PortSpec(name="x", port_type=PortType.FLOAT),),
            outputs=(PortSpec(name="y", port_type=PortType.FLOAT),),
        ),
        lambda inp, _cfg: {"y": inp["x"]},
    )
    op = reg.get("test.id", "1.0.0")
    cache = ComputationCache(max_entries=2)
    k1 = compute_cache_key(op, {"x": 1.0}, {})
    k2 = compute_cache_key(op, {"x": 2.0}, {})
    k3 = compute_cache_key(op, {"x": 3.0}, {})

    cache.put(k1, {"y": 1.0})
    cache.put(k2, {"y": 2.0})
    cache.put(k3, {"y": 3.0})  # Evicts k1
    assert cache.get(k1) is None
    assert cache.stats().evictions == 1

    cache.inject_corrupt_entry_for_test(k2, '{"y": 999}')
    assert cache.get(k2) is None
    assert cache.stats().corrupt_rejected == 1


def test_single_flight_concurrent_deduplication() -> None:
    cache = ComputationCache()
    calls = 0
    lock = threading.Lock()
    barrier = threading.Barrier(1)

    def _slow_compute() -> dict[str, object]:
        nonlocal calls
        barrier.wait()
        with lock:
            calls += 1
        return {"ans": 42}

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futs = [
            pool.submit(cache.get_or_compute_single_flight, "same-key", _slow_compute)
            for _ in range(4)
        ]
        results = [f.result() for f in futs]

    assert all(res[0] == {"ans": 42} for res in results)
    assert calls == 1
