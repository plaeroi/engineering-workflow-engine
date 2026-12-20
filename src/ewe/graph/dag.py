"""Directed Acyclic Graph (DAG) engine for EWE workflows."""

from __future__ import annotations

import heapq
from collections import deque

from ewe.diagnostics.models import Diagnostic, ErrorCode
from ewe.exceptions import GraphError
from ewe.models.workflow import WorkflowDefinition, WorkflowEdge, WorkflowNode


class WorkflowGraph:
    """Iterative, deterministic DAG representation of a WorkflowDefinition."""

    def __init__(self, workflow: WorkflowDefinition) -> None:
        self._workflow_id = workflow.workflow_id
        self._nodes: dict[str, WorkflowNode] = {}
        self._incoming: dict[str, list[WorkflowEdge]] = {}
        self._outgoing: dict[str, list[WorkflowEdge]] = {}
        self._predecessors: dict[str, set[str]] = {}
        self._successors: dict[str, set[str]] = {}

        for node in workflow.nodes:
            if node.node_id in self._nodes:
                raise GraphError(
                    f"Duplicate node identifier '{node.node_id}'.",
                    code=ErrorCode.DUPLICATE_NODE,
                    diagnostic=Diagnostic(
                        code=ErrorCode.DUPLICATE_NODE,
                        message=f"Duplicate node identifier '{node.node_id}'.",
                        workflow_id=workflow.workflow_id,
                        node_id=node.node_id,
                    ),
                )
            self._nodes[node.node_id] = node
            self._incoming[node.node_id] = []
            self._outgoing[node.node_id] = []
            self._predecessors[node.node_id] = set()
            self._successors[node.node_id] = set()

        seen_edges: set[tuple[str, str, str, str]] = set()
        for edge in workflow.edges:
            if edge.source_node not in self._nodes:
                raise GraphError(
                    f"Edge references unknown source node '{edge.source_node}'.",
                    code=ErrorCode.INVALID_WORKFLOW,
                    diagnostic=Diagnostic(
                        code=ErrorCode.INVALID_WORKFLOW,
                        message=f"Edge references unknown source node '{edge.source_node}'.",
                        workflow_id=workflow.workflow_id,
                        node_id=edge.source_node,
                        port=edge.source_port,
                    ),
                )
            if edge.target_node not in self._nodes:
                raise GraphError(
                    f"Edge references unknown destination node '{edge.target_node}'.",
                    code=ErrorCode.INVALID_WORKFLOW,
                    diagnostic=Diagnostic(
                        code=ErrorCode.INVALID_WORKFLOW,
                        message=f"Edge references unknown destination node '{edge.target_node}'.",
                        workflow_id=workflow.workflow_id,
                        node_id=edge.target_node,
                        port=edge.target_port,
                    ),
                )
            if edge.source_node == edge.target_node:
                raise GraphError(
                    f"Self-loop detected on node '{edge.source_node}'.",
                    code=ErrorCode.GRAPH_CYCLE,
                    diagnostic=Diagnostic(
                        code=ErrorCode.GRAPH_CYCLE,
                        message=f"Self-loop detected on node '{edge.source_node}'.",
                        workflow_id=workflow.workflow_id,
                        node_id=edge.source_node,
                    ),
                )
            edge_key = (
                edge.source_node,
                edge.source_port,
                edge.target_node,
                edge.target_port,
            )
            if edge_key in seen_edges:
                raise GraphError(
                    f"Duplicate edge {edge.source_node}.{edge.source_port} -> "
                    f"{edge.target_node}.{edge.target_port}.",
                    code=ErrorCode.INVALID_WORKFLOW,
                    diagnostic=Diagnostic(
                        code=ErrorCode.INVALID_WORKFLOW,
                        message=(
                            f"Duplicate edge {edge.source_node}.{edge.source_port} -> "
                            f"{edge.target_node}.{edge.target_port}."
                        ),
                        workflow_id=workflow.workflow_id,
                        node_id=edge.target_node,
                        port=edge.target_port,
                    ),
                )
            seen_edges.add(edge_key)

            self._outgoing[edge.source_node].append(edge)
            self._incoming[edge.target_node].append(edge)
            self._successors[edge.source_node].add(edge.target_node)
            self._predecessors[edge.target_node].add(edge.source_node)

    def node_ids(self) -> tuple[str, ...]:
        """Return all node identifiers in sorted order."""
        return tuple(sorted(self._nodes))

    def get_node(self, node_id: str) -> WorkflowNode:
        """Look up a WorkflowNode by identifier."""
        if node_id not in self._nodes:
            raise GraphError(
                f"Unknown node '{node_id}'.",
                code=ErrorCode.INVALID_WORKFLOW,
            )
        return self._nodes[node_id]

    def incoming_edges(self, node_id: str) -> tuple[WorkflowEdge, ...]:
        """Return all incoming edges for a node."""
        return tuple(self._incoming[node_id])

    def outgoing_edges(self, node_id: str) -> tuple[WorkflowEdge, ...]:
        """Return all outgoing edges for a node."""
        return tuple(self._outgoing[node_id])

    def predecessors(self, node_id: str) -> tuple[str, ...]:
        """Return sorted direct predecessor node IDs."""
        return tuple(sorted(self._predecessors[node_id]))

    def successors(self, node_id: str) -> tuple[str, ...]:
        """Return sorted direct successor node IDs."""
        return tuple(sorted(self._successors[node_id]))

    def ancestors(self, node_id: str) -> frozenset[str]:
        """Return all transitive ancestor node IDs iteratively."""
        visited: set[str] = set()
        queue: deque[str] = deque(self._predecessors[node_id])
        while queue:
            current = queue.popleft()
            if current in visited:
                continue
            visited.add(current)
            for pred in self._predecessors[current]:
                if pred not in visited:
                    queue.append(pred)
        return frozenset(visited)

    def descendants(self, node_id: str) -> frozenset[str]:
        """Return all transitive descendant node IDs iteratively."""
        visited: set[str] = set()
        queue: deque[str] = deque(self._successors[node_id])
        while queue:
            current = queue.popleft()
            if current in visited:
                continue
            visited.add(current)
            for succ in self._successors[current]:
                if succ not in visited:
                    queue.append(succ)
        return frozenset(visited)

    def topological_order(self) -> tuple[str, ...]:
        """Compute deterministic topological order using Kahn's algorithm with min-heap tie-breaking."""
        in_degree: dict[str, int] = {nid: len(self._predecessors[nid]) for nid in self._nodes}
        heap: list[str] = [nid for nid, deg in in_degree.items() if deg == 0]
        heapq.heapify(heap)

        order: list[str] = []
        while heap:
            current = heapq.heappop(heap)
            order.append(current)
            for succ in sorted(self._successors[current]):
                in_degree[succ] -= 1
                if in_degree[succ] == 0:
                    heapq.heappush(heap, succ)

        if len(order) != len(self._nodes):
            cycle = self._find_cycle_path()
            cycle_str = " -> ".join(cycle) if cycle else "unknown cycle"
            raise GraphError(
                f"Graph cycle detected: {cycle_str}",
                code=ErrorCode.GRAPH_CYCLE,
                diagnostic=Diagnostic(
                    code=ErrorCode.GRAPH_CYCLE,
                    message=f"Graph cycle detected: {cycle_str}",
                    workflow_id=self._workflow_id,
                    details={"cycle": cycle},
                ),
            )
        return tuple(order)

    def _find_cycle_path(self) -> list[str]:
        """Find a deterministic cycle path using iterative 3-color DFS."""
        white, gray, black = 0, 1, 2
        color: dict[str, int] = {nid: white for nid in self._nodes}
        parent: dict[str, str | None] = {nid: None for nid in self._nodes}

        for start in sorted(self._nodes):
            if color[start] != white:
                continue
            stack: list[tuple[str, int]] = [(start, 0)]
            succ_cache: dict[str, list[str]] = {}
            while stack:
                node, idx = stack[-1]
                if node not in succ_cache:
                    color[node] = gray
                    succ_cache[node] = sorted(self._successors[node])
                succs = succ_cache[node]
                if idx < len(succs):
                    stack[-1] = (node, idx + 1)
                    nxt = succs[idx]
                    if color[nxt] == gray:
                        # Reconstruct cycle from nxt -> ... -> node -> nxt
                        path: list[str] = [nxt]
                        curr: str | None = node
                        while curr is not None and curr != nxt:
                            path.append(curr)
                            curr = parent[curr]
                        path.append(nxt)
                        path.reverse()
                        return path
                    if color[nxt] == white:
                        parent[nxt] = node
                        stack.append((nxt, 0))
                else:
                    color[node] = black
                    stack.pop()
        return []

    def execution_groups(self) -> tuple[tuple[str, ...], ...]:
        """Group nodes into topological dependency levels (waves)."""
        order = self.topological_order()
        if not order:
            return ()
        level_of: dict[str, int] = {}
        for nid in order:
            preds = self._predecessors[nid]
            level_of[nid] = 0 if not preds else max(level_of[p] for p in preds) + 1
        max_level = max(level_of.values())
        groups: list[tuple[str, ...]] = []
        for lvl in range(max_level + 1):
            members = tuple(sorted(nid for nid, lval in level_of.items() if lval == lvl))
            if members:
                groups.append(members)
        return tuple(groups)

    def connected_components(self) -> tuple[tuple[str, ...], ...]:
        """Return undirected connected components sorted deterministically."""
        visited: set[str] = set()
        components: list[tuple[str, ...]] = []
        for start in sorted(self._nodes):
            if start in visited:
                continue
            comp: list[str] = []
            queue: deque[str] = deque([start])
            visited.add(start)
            while queue:
                curr = queue.popleft()
                comp.append(curr)
                neighbors = self._predecessors[curr] | self._successors[curr]
                for nbr in sorted(neighbors):
                    if nbr not in visited:
                        visited.add(nbr)
                        queue.append(nbr)
            components.append(tuple(sorted(comp)))
        return tuple(components)

    def max_depth(self) -> int:
        """Return longest path length (in nodes) in the DAG."""
        groups = self.execution_groups()
        return len(groups)
