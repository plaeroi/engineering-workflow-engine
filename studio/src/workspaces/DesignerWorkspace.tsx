import {
  Background,
  Controls,
  MiniMap,
  ReactFlow,
  addEdge,
  useEdgesState,
  useNodesState,
  type Connection,
  type Edge,
  type Node,
  type ReactFlowInstance,
} from "@xyflow/react";
import {
  CheckCircle2,
  Copy,
  Download,
  LayoutGrid,
  Maximize2,
  Play,
  Plus,
  Redo2,
  RotateCcw,
  Undo2,
  Upload,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import type { EweApiClient } from "../api/client";
import { WorkflowNodeCard } from "../components/WorkflowNodeCard";
import type {
  Diagnostic,
  NodeState,
  OperationCatalogItem,
  WorkflowDefinition,
  WorkflowNode,
} from "../types/ewe";
import { flowToWorkflow, workflowToFlow, type StudioNodeData } from "../utils/workflowMapper";

interface DesignerWorkspaceProps {
  api: EweApiClient;
  catalog: OperationCatalogItem[];
  workflow: WorkflowDefinition;
  onWorkflowChange: (wf: WorkflowDefinition) => void;
  onRunLaunched: (trackingId: string) => void;
  nodeStates?: Record<string, NodeState>;
  nodeOutputs?: Record<string, Record<string, unknown>>;
}

const nodeTypes = { eweNode: WorkflowNodeCard };

export function DesignerWorkspace({
  api,
  catalog,
  workflow,
  onWorkflowChange,
  onRunLaunched,
  nodeStates = {},
  nodeOutputs = {},
}: DesignerWorkspaceProps) {
  const catalogMap = useMemo(() => {
    const m = new Map<string, OperationCatalogItem>();
    for (const item of catalog) {
      m.set(`${item.operation_id}@${item.version}`, item);
    }
    return m;
  }, [catalog]);

  const initialFlow = useMemo(
    () => workflowToFlow(workflow, catalogMap, nodeStates, nodeOutputs),
    [workflow, catalogMap, nodeStates, nodeOutputs],
  );

  const [nodes, setNodes, onNodesChange] = useNodesState<Node<StudioNodeData>>(initialFlow.nodes);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>(initialFlow.edges);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [diagnostics, setDiagnostics] = useState<Diagnostic[]>([]);
  const [validStatus, setValidStatus] = useState<boolean | null>(null);
  const [history, setHistory] = useState<WorkflowDefinition[]>([]);
  const [future, setFuture] = useState<WorkflowDefinition[]>([]);
  const [clipboardNode, setClipboardNode] = useState<WorkflowNode | null>(null);
  const [statusMessage, setStatusMessage] = useState<string>("");

  useEffect(() => {
    const mapped = workflowToFlow(workflow, catalogMap, nodeStates, nodeOutputs);
    setNodes(mapped.nodes);
    setEdges(mapped.edges);
  }, [workflow, catalogMap, nodeStates, nodeOutputs, setNodes, setEdges]);

  const commitWorkflow = useCallback(
    (nextWf: WorkflowDefinition) => {
      setHistory((prev) => [...prev.slice(-24), workflow]);
      setFuture([]);
      onWorkflowChange(nextWf);
    },
    [workflow, onWorkflowChange],
  );

  const handleUndo = useCallback(() => {
    if (history.length === 0) return;
    const prev = history[history.length - 1];
    setHistory((h) => h.slice(0, -1));
    setFuture((f) => [workflow, ...f]);
    onWorkflowChange(prev);
  }, [history, workflow, onWorkflowChange]);

  const handleRedo = useCallback(() => {
    if (future.length === 0) return;
    const next = future[0];
    setFuture((f) => f.slice(1));
    setHistory((h) => [...h, workflow]);
    onWorkflowChange(next);
  }, [future, workflow, onWorkflowChange]);

  const onConnect = useCallback(
    (conn: Connection) => {
      const nextEdges = addEdge(conn, edges);
      setEdges(nextEdges);
      commitWorkflow(flowToWorkflow(workflow, nodes, nextEdges));
    },
    [edges, nodes, workflow, setEdges, commitWorkflow],
  );

  const handleAddOperation = (op: OperationCatalogItem) => {
    const idx = workflow.nodes.length + 1;
    const baseId = op.operation_id.replace(/[^a-zA-Z0-9_]/g, "_");
    let nodeId = `${baseId}_${idx}`;
    while (workflow.nodes.some((n) => n.node_id === nodeId)) {
      nodeId = `${baseId}_${idx}_${Math.floor(Math.random() * 1000)}`;
    }
    const newNode: WorkflowNode = {
      node_id: nodeId,
      operation_id: op.operation_id,
      operation_version: op.version,
      display_name: op.name,
      config: {},
      input_bindings: {},
      metadata: {},
    };
    const nextWf: WorkflowDefinition = {
      ...workflow,
      nodes: [...workflow.nodes, newNode],
      visual: {
        ...(workflow.visual || { node_positions: {} }),
        node_positions: {
          ...(workflow.visual?.node_positions || {}),
          [nodeId]: { x: 120 + (idx % 3) * 280, y: 100 + Math.floor(idx / 3) * 180 },
        },
      },
    };
    commitWorkflow(nextWf);
    setSelectedNodeId(nodeId);
  };

  const handleDuplicateSelected = useCallback(() => {
    const src = workflow.nodes.find((n) => n.node_id === selectedNodeId);
    if (!src) return;
    const newId = `${src.node_id}_copy_${workflow.nodes.length + 1}`;
    const clone: WorkflowNode = {
      ...structuredClone(src),
      node_id: newId,
      display_name: `${src.display_name} (Copy)`,
    };
    const pos = workflow.visual?.node_positions?.[src.node_id] || { x: 120, y: 120 };
    commitWorkflow({
      ...workflow,
      nodes: [...workflow.nodes, clone],
      visual: {
        ...(workflow.visual || { node_positions: {} }),
        node_positions: {
          ...(workflow.visual?.node_positions || {}),
          [newId]: { x: pos.x + 40, y: pos.y + 40 },
        },
      },
    });
    setSelectedNodeId(newId);
  }, [selectedNodeId, workflow, commitWorkflow]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
        e.preventDefault();
        handleUndo();
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") {
        e.preventDefault();
        handleRedo();
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "c" && selectedNodeId) {
        const found = workflow.nodes.find((n) => n.node_id === selectedNodeId);
        if (found) setClipboardNode(structuredClone(found));
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "v" && clipboardNode) {
        const newId = `${clipboardNode.node_id}_p${workflow.nodes.length + 1}`;
        commitWorkflow({
          ...workflow,
          nodes: [...workflow.nodes, { ...structuredClone(clipboardNode), node_id: newId }],
        });
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [handleUndo, handleRedo, selectedNodeId, clipboardNode, workflow, commitWorkflow]);

  const handleValidate = async () => {
    const current = flowToWorkflow(workflow, nodes, edges);
    onWorkflowChange(current);
    try {
      const res = await api.validateWorkflow(current);
      setValidStatus(res.valid);
      setDiagnostics(res.diagnostics);
      setStatusMessage(res.valid ? "Workflow validated successfully." : "Validation failed.");
    } catch (err) {
      setValidStatus(false);
      setStatusMessage(err instanceof Error ? err.message : "Validation error");
    }
  };

  const handleRun = async () => {
    const current = flowToWorkflow(workflow, nodes, edges);
    onWorkflowChange(current);
    try {
      const res = await api.launchRun(current, {}, { mode: "sequential" });
      setStatusMessage(`Launched run ${res.tracking_id}`);
      onRunLaunched(res.tracking_id);
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "Run launch failed");
    }
  };

  const handleExportJson = () => {
    const current = flowToWorkflow(workflow, nodes, edges);
    const blob = new Blob([JSON.stringify(current, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${current.workflow_id}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleImportJson = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    file.text().then((txt) => {
      try {
        const parsed = JSON.parse(txt) as WorkflowDefinition;
        commitWorkflow(parsed);
        setStatusMessage(`Imported ${parsed.workflow_id}`);
      } catch {
        setStatusMessage("Invalid workflow JSON file.");
      }
    });
  };

  const [rfInstance, setRfInstance] = useState<ReactFlowInstance<Node<StudioNodeData>, Edge> | null>(null);
  const [precision, setPrecision] = useState<number>(6);

  const handleAutoLayout = () => {
    const inDeg = new Map<string, number>();
    const adj = new Map<string, string[]>();
    for (const n of workflow.nodes) {
      inDeg.set(n.node_id, 0);
      adj.set(n.node_id, []);
    }
    for (const e of workflow.edges) {
      adj.get(e.source_node)?.push(e.target_node);
      inDeg.set(e.target_node, (inDeg.get(e.target_node) ?? 0) + 1);
    }
    const ranks = new Map<string, number>();
    const queue: string[] = [];
    for (const [nid, deg] of inDeg.entries()) {
      if (deg === 0) {
        queue.push(nid);
        ranks.set(nid, 0);
      }
    }
    while (queue.length > 0) {
      const cur = queue.shift()!;
      const curRank = ranks.get(cur) ?? 0;
      for (const nxt of adj.get(cur) ?? []) {
        ranks.set(nxt, Math.max(ranks.get(nxt) ?? 0, curRank + 1));
        const rem = (inDeg.get(nxt) ?? 1) - 1;
        inDeg.set(nxt, rem);
        if (rem === 0) queue.push(nxt);
      }
    }
    const laneCount = new Map<number, number>();
    const nextPositions: Record<string, { x: number; y: number }> = {};
    for (const n of workflow.nodes) {
      const r = ranks.get(n.node_id) ?? 0;
      const lane = laneCount.get(r) ?? 0;
      laneCount.set(r, lane + 1);
      nextPositions[n.node_id] = { x: 80 + r * 340, y: 80 + lane * 220 };
    }
    commitWorkflow({
      ...workflow,
      visual: { ...workflow.visual, node_positions: nextPositions },
    });
    setTimeout(() => rfInstance?.fitView({ padding: 0.2 }), 50);
  };

  const handleResetLayout = () => {
    const nextPositions: Record<string, { x: number; y: number }> = {};
    workflow.nodes.forEach((n, idx) => {
      nextPositions[n.node_id] = { x: 80 + (idx % 3) * 320, y: 80 + Math.floor(idx / 3) * 220 };
    });
    commitWorkflow({
      ...workflow,
      visual: { ...workflow.visual, node_positions: nextPositions },
    });
    setTimeout(() => rfInstance?.fitView({ padding: 0.2 }), 50);
  };

  const relatedNodeIds = useMemo(() => {
    if (!selectedNodeId) return null;
    const set = new Set<string>([selectedNodeId]);
    const upQueue = [selectedNodeId];
    const downQueue = [selectedNodeId];
    while (upQueue.length > 0) {
      const cur = upQueue.shift()!;
      for (const e of edges) {
        if (e.target === cur && !set.has(e.source)) {
          set.add(e.source);
          upQueue.push(e.source);
        }
      }
    }
    while (downQueue.length > 0) {
      const cur = downQueue.shift()!;
      for (const e of edges) {
        if (e.source === cur && !set.has(e.target)) {
          set.add(e.target);
          downQueue.push(e.target);
        }
      }
    }
    return set;
  }, [selectedNodeId, edges]);

  const styledNodes = useMemo(() => {
    if (!relatedNodeIds) return nodes;
    return nodes.map((n) => ({
      ...n,
      style: { ...n.style, opacity: relatedNodeIds.has(n.id) ? 1 : 0.4 },
    }));
  }, [nodes, relatedNodeIds]);

  const styledEdges = useMemo(() => {
    if (!relatedNodeIds) return edges;
    return edges.map((e) => {
      const active = relatedNodeIds.has(e.source) && relatedNodeIds.has(e.target);
      return {
        ...e,
        style: {
          ...e.style,
          stroke: active ? "#38bdf8" : "#334155",
          strokeWidth: active ? 2.5 : 1.2,
          opacity: active ? 1 : 0.35,
        },
      };
    });
  }, [edges, relatedNodeIds]);

  const isValidConnection = useCallback(
    (conn: Edge | Connection) => {
      if (!conn.source || !conn.target || conn.source === conn.target) return false;
      const srcWf = workflow.nodes.find((n) => n.node_id === conn.source);
      const tgtWf = workflow.nodes.find((n) => n.node_id === conn.target);
      if (!srcWf || !tgtWf) return false;
      const srcSpec = catalogMap.get(`${srcWf.operation_id}@${srcWf.operation_version}`);
      const tgtSpec = catalogMap.get(`${tgtWf.operation_id}@${tgtWf.operation_version}`);
      const outPort = srcSpec?.outputs.find((p) => p.name === conn.sourceHandle);
      const inPort = tgtSpec?.inputs.find((p) => p.name === conn.targetHandle);
      if (outPort && inPort && outPort.port_type !== inPort.port_type) {
        return false;
      }
      return true;
    },
    [workflow.nodes, catalogMap],
  );

  const filteredOps = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return catalog;
    return catalog.filter(
      (op) =>
        op.operation_id.toLowerCase().includes(q) ||
        op.name.toLowerCase().includes(q) ||
        op.category.toLowerCase().includes(q),
    );
  }, [catalog, search]);

  const groupedOps = useMemo(() => {
    const groups = new Map<string, OperationCatalogItem[]>();
    for (const op of filteredOps) {
      const domain = op.operation_id.split(".")[0] || op.category;
      const list = groups.get(domain) || [];
      list.push(op);
      groups.set(domain, list);
    }
    return Array.from(groups.entries()).sort((a, b) => a[0].localeCompare(b[0]));
  }, [filteredOps]);

  const selectedWfNode = workflow.nodes.find((n) => n.node_id === selectedNodeId) || null;
  const selectedOpSpec = selectedWfNode
    ? catalogMap.get(`${selectedWfNode.operation_id}@${selectedWfNode.operation_version}`)
    : undefined;

  const updateLiteralBinding = (nodeId: string, portName: string, rawText: string) => {
    const nextNodes = workflow.nodes.map((n) => {
      if (n.node_id !== nodeId) return n;
      const nextBindings = { ...n.input_bindings };
      if (rawText.trim() === "") {
        delete nextBindings[portName];
      } else {
        let parsed: unknown = rawText;
        try {
          parsed = JSON.parse(rawText);
        } catch {
          parsed = rawText;
        }
        nextBindings[portName] = { kind: "literal", value: parsed };
      }
      return { ...n, input_bindings: nextBindings };
    });
    commitWorkflow({ ...workflow, nodes: nextNodes });
  };

  return (
    <div className="grid h-full grid-cols-[270px_1fr_320px] overflow-hidden">
      {/* Left: Operation Palette */}
      <aside className="flex flex-col border-r border-slate-800 bg-surface-900 overflow-hidden">
        <div className="border-b border-slate-800 p-3">
          <div className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-2">
            Operation Library ({catalog.length})
          </div>
          <input
            aria-label="Search operations"
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter operations..."
            className="w-full rounded border border-slate-700 bg-surface-950 px-2.5 py-1.5 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
          />
        </div>
        <div className="flex-1 overflow-y-auto p-2 space-y-3">
          {groupedOps.map(([domain, ops]) => (
            <div key={domain}>
              <div className="px-1.5 py-1 text-[10px] font-semibold uppercase tracking-wider text-sky-400">
                {domain} ({ops.length})
              </div>
              <div className="space-y-1">
                {ops.map((op) => (
                  <button
                    key={`${op.operation_id}@${op.version}`}
                    onClick={() => handleAddOperation(op)}
                    className="flex w-full items-center justify-between rounded border border-slate-800 bg-surface-850 px-2 py-1.5 text-left text-xs hover:border-sky-500/60"
                  >
                    <div className="min-w-0">
                      <div className="truncate font-medium text-slate-200">{op.name}</div>
                      <div className="truncate font-mono text-[10px] text-slate-400">
                        {op.operation_id}
                      </div>
                    </div>
                    <Plus className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                  </button>
                ))}
              </div>
            </div>
          ))}
        </div>
      </aside>

      {/* Center: XYFlow Graph Canvas + Toolbar */}
      <section className="flex flex-col overflow-hidden bg-surface-950">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 bg-surface-900 px-3 py-2">
          <div className="flex items-center gap-2">
            <span className="font-semibold text-sm text-slate-100">{workflow.name}</span>
            <span className="rounded bg-surface-800 px-1.5 py-0.5 font-mono text-[11px] text-slate-400">
              rev {workflow.revision}
            </span>
          </div>
          <div className="flex items-center gap-1.5">
            <button
              onClick={handleUndo}
              disabled={history.length === 0}
              title="Undo (Ctrl+Z)"
              className="rounded border border-slate-700 p-1.5 text-slate-300 hover:bg-surface-800 disabled:opacity-40"
            >
              <Undo2 className="h-3.5 w-3.5" />
            </button>
            <button
              onClick={handleRedo}
              disabled={future.length === 0}
              title="Redo (Ctrl+Y)"
              className="rounded border border-slate-700 p-1.5 text-slate-300 hover:bg-surface-800 disabled:opacity-40"
            >
              <Redo2 className="h-3.5 w-3.5" />
            </button>
            <button
              onClick={handleDuplicateSelected}
              disabled={!selectedNodeId}
              title="Duplicate Selected Node"
              className="rounded border border-slate-700 p-1.5 text-slate-300 hover:bg-surface-800 disabled:opacity-40"
            >
              <Copy className="h-3.5 w-3.5" />
            </button>
            <button
              onClick={handleExportJson}
              title="Export Workflow JSON"
              className="flex items-center gap-1 rounded border border-slate-700 px-2 py-1 text-xs text-slate-200 hover:bg-surface-800"
            >
              <Download className="h-3.5 w-3.5" /> Export
            </button>
            <label className="flex cursor-pointer items-center gap-1 rounded border border-slate-700 px-2 py-1 text-xs text-slate-200 hover:bg-surface-800">
              <Upload className="h-3.5 w-3.5" /> Import
              <input type="file" accept=".json" className="hidden" onChange={handleImportJson} />
            </label>
            <button
              onClick={handleAutoLayout}
              title="Auto Layout DAG"
              className="flex items-center gap-1 rounded border border-slate-700 px-2 py-1 text-xs text-slate-200 hover:bg-surface-800"
            >
              <LayoutGrid className="h-3.5 w-3.5" /> Auto Layout
            </button>
            <button
              onClick={handleResetLayout}
              title="Reset Node Layout"
              className="rounded border border-slate-700 p-1.5 text-slate-300 hover:bg-surface-800"
            >
              <RotateCcw className="h-3.5 w-3.5" />
            </button>
            <button
              onClick={() => rfInstance?.fitView({ padding: 0.2 })}
              title="Fit Graph to View"
              className="rounded border border-slate-700 p-1.5 text-slate-300 hover:bg-surface-800"
            >
              <Maximize2 className="h-3.5 w-3.5" />
            </button>
            <button
              onClick={handleValidate}
              className="flex items-center gap-1 rounded border border-sky-600/60 bg-sky-950/50 px-2.5 py-1 text-xs font-medium text-sky-300 hover:bg-sky-900/60"
            >
              <CheckCircle2 className="h-3.5 w-3.5" /> Validate
            </button>
            <button
              onClick={handleRun}
              className="flex items-center gap-1 rounded bg-emerald-600 px-3 py-1 text-xs font-semibold text-white hover:bg-emerald-500"
            >
              <Play className="h-3.5 w-3.5" /> Execute
            </button>
          </div>
        </div>

        <div className="relative flex-1">
          <ReactFlow
            nodes={styledNodes}
            edges={styledEdges}
            nodeTypes={nodeTypes}
            onInit={setRfInstance}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onConnect={onConnect}
            isValidConnection={isValidConnection}
            onNodeClick={(_e, node) => setSelectedNodeId(node.id)}
            onPaneClick={() => setSelectedNodeId(null)}
            onNodeDragStop={(_e, _node, allNodes) =>
              onWorkflowChange(flowToWorkflow(workflow, allNodes as Node<StudioNodeData>[], edges))
            }
            fitView
          >
            <Background color="#1e293b" gap={18} />
            <Controls />
            <MiniMap nodeColor="#38bdf8" maskColor="rgba(11,13,16,0.75)" />
          </ReactFlow>
        </div>

        {/* Bottom Diagnostics Strip */}
        {(statusMessage || diagnostics.length > 0) && (
          <div className="max-h-32 overflow-y-auto border-t border-slate-800 bg-surface-900 px-3 py-2 text-xs">
            {statusMessage && (
              <div
                className={`font-medium ${validStatus === false ? "text-rose-400" : "text-emerald-400"}`}
              >
                {statusMessage}
              </div>
            )}
            {diagnostics.map((d, idx) => (
              <div
                key={idx}
                className={`mt-1 font-mono text-[11px] ${
                  d.severity === "ERROR"
                    ? "text-rose-300"
                    : d.severity === "WARNING"
                    ? "text-amber-300"
                    : "text-sky-300"
                }`}
              >
                [{d.severity} · {d.code}] {d.node_id ? `${d.node_id}: ` : ""}
                {d.message}
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Right: Node Inspector & Outputs */}
      <aside className="flex flex-col border-l border-slate-800 bg-surface-900 overflow-y-auto p-3">
        <div className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-2">
          Node Inspector
        </div>
        {!selectedWfNode ? (
          <div className="text-xs text-slate-500">
            Select a node on the canvas to inspect its contracts, literal bindings, configuration,
            and computed outputs.
          </div>
        ) : (
          <div className="space-y-4 text-xs">
            <div>
              <div className="font-semibold text-slate-100">{selectedWfNode.display_name}</div>
              <div className="font-mono text-[11px] text-sky-400">
                {selectedWfNode.operation_id}@{selectedWfNode.operation_version}
              </div>
              <div className="font-mono text-[10px] text-slate-500">id: {selectedWfNode.node_id}</div>
            </div>

            {selectedOpSpec && (
              <>
                <div className="text-slate-300">{selectedOpSpec.description}</div>
                <div>
                  <div className="font-semibold text-slate-300 mb-1.5">Input Bindings</div>
                  <div className="space-y-2">
                    {selectedOpSpec.inputs.map((port) => {
                      const binding = selectedWfNode.input_bindings[port.name];
                      const valStr =
                        binding?.kind === "literal" ? JSON.stringify(binding.value) : "";
                      const isEdgeConnected = edges.some(
                        (e) => e.target === selectedWfNode.node_id && e.targetHandle === port.name,
                      );
                      return (
                        <div key={port.name} className="rounded border border-slate-800 bg-surface-950 p-2">
                          <div className="flex justify-between">
                            <span className="font-medium text-slate-200">{port.name}</span>
                            <span className="font-mono text-[10px] text-slate-400">
                              {port.port_type}
                              {port.unit_hint ? ` [${port.unit_hint}]` : ""}
                            </span>
                          </div>
                          {isEdgeConnected ? (
                            <div className="mt-1 text-[11px] text-emerald-400">
                              Connected via upstream edge
                            </div>
                          ) : (
                            <input
                              type="text"
                              aria-label={`Literal input ${port.name}`}
                              defaultValue={valStr}
                              onBlur={(e) =>
                                updateLiteralBinding(
                                  selectedWfNode.node_id,
                                  port.name,
                                  e.target.value,
                                )
                              }
                              placeholder="Enter JSON literal (e.g. 1.225)"
                              className="mt-1 w-full rounded border border-slate-700 bg-surface-900 px-2 py-1 font-mono text-[11px] text-slate-100"
                            />
                          )}
                        </div>
                      );
                    })}
                  </div>
                </div>
              </>
            )}

            {selectedOpSpec &&
              (selectedOpSpec.scientific_assumptions.length > 0 ||
                selectedOpSpec.numerical_limitations.length > 0) && (
                <div className="rounded border border-slate-800 bg-surface-950 p-2 space-y-1.5">
                  {selectedOpSpec.scientific_assumptions.length > 0 && (
                    <div>
                      <div className="text-[10px] font-semibold uppercase text-sky-400">
                        Scientific Assumptions
                      </div>
                      <ul className="mt-0.5 list-disc pl-4 text-[11px] text-slate-300">
                        {selectedOpSpec.scientific_assumptions.map((a, i) => (
                          <li key={i}>{a}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {selectedOpSpec.numerical_limitations.length > 0 && (
                    <div>
                      <div className="text-[10px] font-semibold uppercase text-amber-400">
                        Numerical Limitations
                      </div>
                      <ul className="mt-0.5 list-disc pl-4 text-[11px] text-slate-300">
                        {selectedOpSpec.numerical_limitations.map((l, i) => (
                          <li key={i}>{l}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              )}

            {nodeOutputs[selectedWfNode.node_id] && (
              <div>
                <div className="flex items-center justify-between mb-1">
                  <div className="font-semibold text-emerald-400">Computed Outputs</div>
                  <select
                    aria-label="Node output precision"
                    value={precision}
                    onChange={(e) => setPrecision(Number(e.target.value))}
                    className="rounded border border-slate-700 bg-surface-950 px-1 py-0.5 text-[10px] text-slate-200"
                  >
                    {[3, 4, 6, 8, 10].map((p) => (
                      <option key={p} value={p}>
                        {p} sig figs
                      </option>
                    ))}
                  </select>
                </div>
                <div className="space-y-1 rounded border border-slate-800 bg-surface-950 p-2">
                  {Object.entries(nodeOutputs[selectedWfNode.node_id]).map(([port, val]) => {
                    const outSpec = selectedOpSpec?.outputs.find((o) => o.name === port);
                    const formatted =
                      typeof val === "number"
                        ? Number.isFinite(val)
                          ? Number(val.toPrecision(precision)).toString()
                          : `${String(val)} [NONFINITE]`
                        : JSON.stringify(val);
                    return (
                      <div key={port} className="flex items-center justify-between font-mono text-[11px]">
                        <span className="text-slate-300">
                          {port}
                          {outSpec?.unit_hint ? ` (${outSpec.unit_hint})` : ""}
                        </span>
                        <span className="text-sky-300 font-semibold">{formatted}</span>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}
          </div>
        )}
      </aside>
    </div>
  );
}
