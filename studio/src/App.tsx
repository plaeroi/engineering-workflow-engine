import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  BarChart3,
  Box,
  ChevronLeft,
  ChevronRight,
  FlaskConical,
  GitBranch,
  LayoutDashboard,
  Settings,
  Sliders,
  Workflow as WorkflowIcon,
} from "lucide-react";
import { EweApiClient, resolveInitialToken } from "./api/client";
import type { NodeState, OperationCatalogItem, RunDetail, WorkflowDefinition } from "./types/ewe";
import { OverviewWorkspace, type WorkspaceTab } from "./workspaces/OverviewWorkspace";
import { DesignerWorkspace } from "./workspaces/DesignerWorkspace";
import { OperationLabWorkspace } from "./workspaces/OperationLabWorkspace";
import { ExperimentsWorkspace } from "./workspaces/ExperimentsWorkspace";
import { VisualizationWorkspace } from "./workspaces/VisualizationWorkspace";
import { ExecutionMonitorWorkspace } from "./workspaces/ExecutionMonitorWorkspace";
import { ArtifactsWorkspace } from "./workspaces/ArtifactsWorkspace";
import { ProvenanceWorkspace } from "./workspaces/ProvenanceWorkspace";
import { SettingsWorkspace } from "./workspaces/SettingsWorkspace";

const DEFAULT_AEROSPACE_WORKFLOW: WorkflowDefinition = {
  workflow_id: "wf_aerospace_reference",
  name: "Aerospace Reference: Dynamic Pressure, Lift & Drag",
  description:
    "Computes dynamic pressure, lift force, and drag force from air density, airspeed, reference area, CL, and CD.",
  schema_version: "1.0.0",
  revision: 1,
  inputs: [],
  outputs: [
    { name: "dynamic_pressure", source_node: "q_node", source_port: "dynamic_pressure" },
    { name: "lift", source_node: "lift_node", source_port: "lift_force" },
    { name: "drag", source_node: "drag_node", source_port: "drag_force" },
  ],
  metadata: { domain: "aerospace" },
  tags: ["aerospace", "reference"],
  nodes: [
    {
      node_id: "q_node",
      operation_id: "aero.dynamic_pressure",
      operation_version: "1.0.0",
      display_name: "Dynamic Pressure",
      config: {},
      input_bindings: {
        density: { kind: "literal", value: 1.225 },
        velocity: { kind: "literal", value: 100.0 },
      },
      metadata: {},
    },
    {
      node_id: "lift_node",
      operation_id: "aero.lift_force",
      operation_version: "1.0.0",
      display_name: "Lift Force",
      config: {},
      input_bindings: {
        reference_area: { kind: "literal", value: 20.0 },
        lift_coefficient: { kind: "literal", value: 0.5 },
      },
      metadata: {},
    },
    {
      node_id: "drag_node",
      operation_id: "aero.drag_force",
      operation_version: "1.0.0",
      display_name: "Drag Force",
      config: {},
      input_bindings: {
        reference_area: { kind: "literal", value: 20.0 },
        drag_coefficient: { kind: "literal", value: 0.03 },
      },
      metadata: {},
    },
  ],
  edges: [
    {
      source_node: "q_node",
      source_port: "dynamic_pressure",
      target_node: "lift_node",
      target_port: "dynamic_pressure",
    },
    {
      source_node: "q_node",
      source_port: "dynamic_pressure",
      target_node: "drag_node",
      target_port: "dynamic_pressure",
    },
  ],
  visual: {
    node_positions: {
      q_node: { x: 80, y: 180 },
      lift_node: { x: 420, y: 80 },
      drag_node: { x: 420, y: 280 },
    },
  },
};

const NAV_ITEMS: Array<{ id: WorkspaceTab; label: string; icon: React.ComponentType<{ className?: string }> }> = [
  { id: "overview", label: "Overview", icon: LayoutDashboard },
  { id: "designer", label: "Visual Designer", icon: WorkflowIcon },
  { id: "lab", label: "Operation Lab", icon: FlaskConical },
  { id: "experiments", label: "Experiments", icon: Sliders },
  { id: "visualization", label: "Visualization", icon: BarChart3 },
  { id: "monitor", label: "Execution Monitor", icon: Activity },
  { id: "artifacts", label: "Artifacts", icon: Box },
  { id: "provenance", label: "Provenance", icon: GitBranch },
  { id: "settings", label: "Settings", icon: Settings },
];

export function App() {
  const api = useMemo(() => new EweApiClient(resolveInitialToken()), []);
  const [activeTab, setActiveTab] = useState<WorkspaceTab>("overview");
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [theme, setTheme] = useState<"dark" | "light">("dark");
  const [reducedMotion, setReducedMotion] = useState(false);

  const [catalog, setCatalog] = useState<OperationCatalogItem[]>([]);
  const [examples, setExamples] = useState<Array<{ filename: string; workflow: WorkflowDefinition }>>([]);
  const [workflow, setWorkflow] = useState<WorkflowDefinition>(DEFAULT_AEROSPACE_WORKFLOW);
  const [runs, setRuns] = useState<RunDetail[]>([]);
  const [activeRunId, setActiveRunId] = useState<string | null>(null);
  const [runDetail, setRunDetail] = useState<RunDetail | null>(null);
  const [baselineRunDetail, setBaselineRunDetail] = useState<RunDetail | null>(null);
  const [experimentResult, setExperimentResult] = useState<Record<string, unknown> | null>(null);
  const [workspaceStatus, setWorkspaceStatus] = useState<Record<string, unknown> | null>(null);
  const [systemInfo, setSystemInfo] = useState<Record<string, unknown> | null>(null);
  const [bootstrapError, setBootstrapError] = useState<string | null>(null);
  const [authRequired, setAuthRequired] = useState(false);
  const [authTokenInput, setAuthTokenInput] = useState("");
  const [authSubmitting, setAuthSubmitting] = useState(false);

  const loadWorkspaceAndInfo = useCallback(async () => {
    try {
      const auth = await api.authStatus();
      if (!auth.authenticated) {
        setAuthRequired(true);
        setBootstrapError("Session authentication required.");
        return;
      }
      setAuthRequired(false);
      const [ws, info, opsRes, exRes, runsRes] = await Promise.all([
        api.getWorkspace(),
        api.info(),
        api.listOperations(),
        api.listExamples(),
        api.listRuns(30),
      ]);
      setWorkspaceStatus(ws);
      setSystemInfo(info);
      setCatalog(opsRes.operations);
      setExamples(exRes.examples);
      setRuns((runsRes.runs as unknown as RunDetail[]) ?? []);
      setBootstrapError(null);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Unable to connect to EWE Studio API";
      setBootstrapError(msg);
      if (msg.toLowerCase().includes("token")) {
        setAuthRequired(true);
      }
    }
  }, [api]);

  const handleSessionAuthenticate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!authTokenInput.trim()) return;
    setAuthSubmitting(true);
    try {
      await api.authenticateSession(authTokenInput.trim());
      setAuthTokenInput("");
      setAuthRequired(false);
      setBootstrapError(null);
      await loadWorkspaceAndInfo();
    } catch (err) {
      setBootstrapError(err instanceof Error ? err.message : "Missing or invalid session token.");
      setAuthRequired(true);
    } finally {
      setAuthSubmitting(false);
    }
  };

  useEffect(() => {
    void loadWorkspaceAndInfo();
  }, [loadWorkspaceAndInfo]);

  const handleRunLaunched = useCallback(
    (trackingId: string) => {
      setActiveRunId(trackingId);
      setActiveTab("monitor");
    },
    []
  );

  const handleRunDetailLoaded = useCallback(
    (detail: RunDetail) => {
      setRunDetail(detail);
      setRuns((prev) => {
        const idx = prev.findIndex((r) => r.run_id === detail.run_id);
        if (idx >= 0) {
          const next = [...prev];
          next[idx] = detail;
          return next;
        }
        return [detail, ...prev];
      });
    },
    []
  );

  // Poll activeRunId briefly when not on monitor tab so Designer/Overview stay fresh
  useEffect(() => {
    if (!activeRunId) return;
    let cancelled = false;
    const poll = async () => {
      try {
        const detail = await api.getRun(activeRunId);
        if (!cancelled) {
          handleRunDetailLoaded(detail);
          if (!detail.done) {
            setTimeout(() => {
              if (!cancelled) void poll();
            }, 400);
          }
        }
      } catch {
        // ignore transient poll errors
      }
    };
    void poll();
    return () => {
      cancelled = true;
    };
  }, [activeRunId, api, handleRunDetailLoaded]);

  const nodeStates = useMemo(() => {
    const map: Record<string, NodeState> = {};
    if (runDetail?.node_results) {
      for (const [nid, nr] of Object.entries(runDetail.node_results)) {
        map[nid] = nr.state;
      }
    }
    return map;
  }, [runDetail]);

  const nodeOutputs = useMemo(() => {
    const map: Record<string, Record<string, unknown>> = {};
    if (runDetail?.node_results) {
      for (const [nid, nr] of Object.entries(runDetail.node_results)) {
        map[nid] = nr.outputs ?? {};
      }
    }
    return map;
  }, [runDetail]);

  return (
    <div
      className={`flex h-screen w-screen overflow-hidden ${
        theme === "dark" ? "bg-slate-950 text-slate-100" : "bg-slate-100 text-slate-900"
      }`}
    >
      <aside
        className={`flex flex-col border-r border-slate-800 bg-slate-900/95 transition-all ${
          sidebarCollapsed ? "w-14" : "w-56"
        }`}
        aria-label="Primary Workspace Navigation"
      >
        <div className="flex items-center justify-between border-b border-slate-800 px-3 py-3">
          {!sidebarCollapsed && (
            <div className="min-w-0">
              <div className="truncate text-xs font-bold tracking-wide text-sky-400">EWE STUDIO</div>
              <div className="truncate text-[10px] text-slate-400">
                v{String(systemInfo?.version ?? "0.5.0")} · Scientific Core
              </div>
            </div>
          )}
          <button
            onClick={() => setSidebarCollapsed((c) => !c)}
            aria-label={sidebarCollapsed ? "Expand navigation" : "Collapse navigation"}
            className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-slate-100"
          >
            {sidebarCollapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
          </button>
        </div>

        <nav className="flex-1 space-y-1 overflow-y-auto p-2">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const isActive = activeTab === item.id;
            return (
              <button
                key={item.id}
                onClick={() => setActiveTab(item.id)}
                data-testid={`nav-${item.id}`}
                title={item.label}
                className={`flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-xs font-medium transition ${
                  isActive
                    ? "bg-sky-600/20 text-sky-300 border border-sky-700/50"
                    : "text-slate-300 hover:bg-slate-800/80 hover:text-slate-100 border border-transparent"
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" />
                {!sidebarCollapsed && <span className="truncate">{item.label}</span>}
              </button>
            );
          })}
        </nav>

        {!sidebarCollapsed && (
          <div className="border-t border-slate-800 p-2.5 text-[11px] text-slate-400">
            <div>Ops: {catalog.length}</div>
            <div className="truncate">
              Workspace: {workspaceStatus?.open ? String(workspaceStatus.mode ?? "open") : "In-Memory"}
            </div>
          </div>
        )}
      </aside>

      <main className="flex flex-1 flex-col overflow-hidden">
        {authRequired && (
          <form
            onSubmit={(e) => void handleSessionAuthenticate(e)}
            className="flex flex-wrap items-center justify-between gap-3 border-b border-amber-800 bg-amber-950/60 px-4 py-2.5 text-xs text-amber-100"
          >
            <div>
              <span className="font-semibold">Session Authentication Required:</span>{" "}
              {bootstrapError || "Enter the session token from %LOCALAPPDATA%\\ewe-studio\\session.token."}
            </div>
            <div className="flex items-center gap-2">
              <input
                type="password"
                aria-label="Session Token"
                value={authTokenInput}
                onChange={(e) => setAuthTokenInput(e.target.value)}
                placeholder="Paste session token..."
                className="w-64 rounded border border-amber-700 bg-slate-950 px-2.5 py-1 text-xs text-slate-100"
              />
              <button
                type="submit"
                disabled={authSubmitting}
                className="rounded border border-sky-600 bg-sky-700 px-3 py-1 font-medium text-white hover:bg-sky-600 disabled:opacity-50"
              >
                {authSubmitting ? "Verifying..." : "Authenticate"}
              </button>
            </div>
          </form>
        )}
        {!authRequired && bootstrapError && (
          <div className="border-b border-rose-800 bg-rose-950/70 px-4 py-2 text-xs text-rose-200">
            API Connection Warning: {bootstrapError} — verify session token in Settings.
          </div>
        )}

        <div className="flex-1 overflow-hidden">
          {activeTab === "overview" && (
            <OverviewWorkspace
              operations={catalog}
              runs={runs}
              examples={examples}
              workspaceStatus={workspaceStatus}
              systemInfo={systemInfo}
              onLoadWorkflow={setWorkflow}
              onNavigate={setActiveTab}
              onSelectRun={(id) => setActiveRunId(id)}
            />
          )}
          {activeTab === "designer" && (
            <DesignerWorkspace
              api={api}
              catalog={catalog}
              workflow={workflow}
              onWorkflowChange={setWorkflow}
              onRunLaunched={handleRunLaunched}
              nodeStates={nodeStates}
              nodeOutputs={nodeOutputs}
            />
          )}
          {activeTab === "lab" && <OperationLabWorkspace api={api} catalog={catalog} />}
          {activeTab === "experiments" && (
            <ExperimentsWorkspace
              api={api}
              workflow={workflow}
              onExperimentCompleted={(res) => setExperimentResult(res)}
            />
          )}
          {activeTab === "visualization" && (
            <VisualizationWorkspace
              runDetail={runDetail}
              baselineRunDetail={baselineRunDetail}
              experimentResult={experimentResult}
              theme={theme}
              reducedMotion={reducedMotion}
            />
          )}
          {activeTab === "monitor" && (
            <ExecutionMonitorWorkspace
              api={api}
              activeRunId={activeRunId}
              onSelectRun={(id) => setActiveRunId(id)}
              onRunDetailLoaded={handleRunDetailLoaded}
            />
          )}
          {activeTab === "artifacts" && (
            <ArtifactsWorkspace api={api} workspaceOpen={Boolean(workspaceStatus?.open)} />
          )}
          {activeTab === "provenance" && (
            <ProvenanceWorkspace
              api={api}
              runs={runs}
              activeRunId={activeRunId}
              activeWorkflow={workflow}
              baselineRunDetail={baselineRunDetail}
              onSelectBaselineRun={setBaselineRunDetail}
            />
          )}
          {activeTab === "settings" && (
            <SettingsWorkspace
              api={api}
              workspaceStatus={workspaceStatus}
              systemInfo={systemInfo}
              theme={theme}
              reducedMotion={reducedMotion}
              onThemeChange={setTheme}
              onReducedMotionChange={setReducedMotion}
              onWorkspaceChanged={loadWorkspaceAndInfo}
            />
          )}
        </div>
      </main>
    </div>
  );
}

export default App;
