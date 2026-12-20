import type { Edge, Node } from "@xyflow/react";
import type {
  NodeState,
  OperationCatalogItem,
  WorkflowDefinition,
  WorkflowEdge,
  WorkflowNode,
} from "../types/ewe";

export interface StudioNodeData extends Record<string, unknown> {
  wfNode: WorkflowNode;
  spec?: OperationCatalogItem;
  executionState?: NodeState;
  outputs?: Record<string, unknown>;
}

export function workflowToFlow(
  wf: WorkflowDefinition,
  catalogMap: Map<string, OperationCatalogItem>,
  nodeStates: Record<string, NodeState> = {},
  nodeOutputs: Record<string, Record<string, unknown>> = {},
): { nodes: Node<StudioNodeData>[]; edges: Edge[] } {
  const positions = wf.visual?.node_positions || {};
  const nodes: Node<StudioNodeData>[] = wf.nodes.map((wfNode, idx) => {
    const pos = positions[wfNode.node_id] || {
      x: 80 + (idx % 3) * 300,
      y: 80 + Math.floor(idx / 3) * 200,
    };
    const spec = catalogMap.get(`${wfNode.operation_id}@${wfNode.operation_version}`);
    return {
      id: wfNode.node_id,
      type: "eweNode",
      position: pos,
      data: {
        wfNode,
        spec,
        executionState: nodeStates[wfNode.node_id],
        outputs: nodeOutputs[wfNode.node_id],
      },
    };
  });

  const edges: Edge[] = wf.edges.map((e) => ({
    id: `${e.source_node}.${e.source_port}->${e.target_node}.${e.target_port}`,
    source: e.source_node,
    sourceHandle: e.source_port,
    target: e.target_node,
    targetHandle: e.target_port,
    animated: nodeStates[e.source_node] === "RUNNING",
  }));

  return { nodes, edges };
}

export function flowToWorkflow(
  base: WorkflowDefinition,
  nodes: Node<StudioNodeData>[],
  edges: Edge[],
): WorkflowDefinition {
  const wfNodes: WorkflowNode[] = nodes.map((n) => n.data.wfNode);
  const wfEdges: WorkflowEdge[] = edges.map((e) => ({
    source_node: e.source,
    source_port: e.sourceHandle || "",
    target_node: e.target,
    target_port: e.targetHandle || "",
  }));

  const node_positions: Record<string, { x: number; y: number }> = {};
  for (const n of nodes) {
    node_positions[n.id] = { x: Math.round(n.position.x), y: Math.round(n.position.y) };
  }

  return {
    ...base,
    nodes: wfNodes,
    edges: wfEdges,
    visual: {
      ...(base.visual || {}),
      node_positions,
    },
  };
}
