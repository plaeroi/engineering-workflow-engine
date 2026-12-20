"""Unit tests for the DAG engine and workflow graph validation."""

from __future__ import annotations

import pytest

from ewe import (
    ErrorCode,
    GraphError,
    WorkflowBuilder,
    WorkflowDefinition,
    WorkflowEdge,
    WorkflowEngine,
    WorkflowNode,
)
from ewe.graph import WorkflowGraph


def _node(nid: str, op: str = "math.add") -> WorkflowNode:
    return WorkflowNode(
        node_id=nid,
        operation_id=op,
        operation_version="1.0.0",
        display_name=nid,
    )


def test_linear_and_diamond_graph_ordering() -> None:
    # Diamond: a -> b, a -> c, b -> d, c -> d
    wf = WorkflowDefinition(
        workflow_id="diamond",
        name="Diamond",
        nodes=(_node("d"), _node("c"), _node("b"), _node("a")),
        edges=(
            WorkflowEdge(source_node="a", source_port="result", target_node="b", target_port="a"),
            WorkflowEdge(source_node="a", source_port="result", target_node="c", target_port="a"),
            WorkflowEdge(source_node="b", source_port="result", target_node="d", target_port="a"),
            WorkflowEdge(source_node="c", source_port="result", target_node="d", target_port="b"),
        ),
    )
    graph = WorkflowGraph(wf)
    order = graph.topological_order()
    assert order == ("a", "b", "c", "d")
    assert graph.execution_groups() == (("a",), ("b", "c"), ("d",))
    assert graph.ancestors("d") == frozenset({"a", "b", "c"})
    assert graph.descendants("a") == frozenset({"b", "c", "d"})
    assert graph.connected_components() == (("a", "b", "c", "d"),)


def test_branching_and_disconnected_components() -> None:
    wf = WorkflowDefinition(
        workflow_id="disconnected",
        name="Disconnected",
        nodes=(_node("x1"), _node("x2"), _node("y1"), _node("y2")),
        edges=(
            WorkflowEdge(source_node="x1", source_port="result", target_node="x2", target_port="a"),
            WorkflowEdge(source_node="y1", source_port="result", target_node="y2", target_port="a"),
        ),
    )
    graph = WorkflowGraph(wf)
    assert graph.connected_components() == (("x1", "x2"), ("y1", "y2"))
    assert graph.topological_order() == ("x1", "x2", "y1", "y2")


def test_self_loop_rejected() -> None:
    wf = WorkflowDefinition(
        workflow_id="self_loop",
        name="Self Loop",
        nodes=(_node("a"),),
        edges=(
            WorkflowEdge(source_node="a", source_port="result", target_node="a", target_port="a"),
        ),
    )
    with pytest.raises(GraphError) as exc_info:
        WorkflowGraph(wf)
    assert exc_info.value.code == ErrorCode.GRAPH_CYCLE


def test_multi_node_cycle_detected() -> None:
    wf = WorkflowDefinition(
        workflow_id="cycle",
        name="Cycle",
        nodes=(_node("a"), _node("b"), _node("c")),
        edges=(
            WorkflowEdge(source_node="a", source_port="result", target_node="b", target_port="a"),
            WorkflowEdge(source_node="b", source_port="result", target_node="c", target_port="a"),
            WorkflowEdge(source_node="c", source_port="result", target_node="a", target_port="a"),
        ),
    )
    graph = WorkflowGraph(wf)
    with pytest.raises(GraphError) as exc_info:
        graph.topological_order()
    assert exc_info.value.code == ErrorCode.GRAPH_CYCLE


def test_duplicate_nodes_and_edges_and_missing_nodes() -> None:
    dup_node_wf = WorkflowDefinition(
        workflow_id="dup_node",
        name="Dup Node",
        nodes=(_node("a"), _node("a")),
    )
    with pytest.raises(GraphError) as exc_info:
        WorkflowGraph(dup_node_wf)
    assert exc_info.value.code == ErrorCode.DUPLICATE_NODE

    dup_edge_wf = WorkflowDefinition(
        workflow_id="dup_edge",
        name="Dup Edge",
        nodes=(_node("a"), _node("b")),
        edges=(
            WorkflowEdge(source_node="a", source_port="result", target_node="b", target_port="a"),
            WorkflowEdge(source_node="a", source_port="result", target_node="b", target_port="a"),
        ),
    )
    with pytest.raises(GraphError):
        WorkflowGraph(dup_edge_wf)

    missing_node_wf = WorkflowDefinition(
        workflow_id="missing_node",
        name="Missing Node",
        nodes=(_node("a"),),
        edges=(
            WorkflowEdge(
                source_node="a", source_port="result", target_node="ghost", target_port="a"
            ),
        ),
    )
    with pytest.raises(GraphError):
        WorkflowGraph(missing_node_wf)


def test_invalid_ports_and_multiple_connections_rejected() -> None:
    builder = WorkflowBuilder("bad_ports", "Bad Ports")
    builder.add_node("c1", "core.constant_scalar", config={"value": 1.0})
    builder.add_node("c2", "core.constant_scalar", config={"value": 2.0})
    builder.add_node("add", "math.add")
    builder.connect("c1", "value", "add", "a")
    builder.connect("c2", "value", "add", "a")  # multiple connections to 'a'
    builder.connect("c1", "nonexistent_port", "add", "b")

    engine = WorkflowEngine()
    res = engine.validate(builder.build())
    assert not res.valid
    codes = {d.code for d in res.errors}
    assert ErrorCode.INCOMPATIBLE_PORT in codes
