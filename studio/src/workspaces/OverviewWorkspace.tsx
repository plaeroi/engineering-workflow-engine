import React from "react";
import type { OperationCatalogItem, RunDetail, WorkflowDefinition } from "../types/ewe";

export type WorkspaceTab =
  | "overview"
  | "designer"
  | "lab"
  | "experiments"
  | "visualization"
  | "monitor"
  | "artifacts"
  | "provenance"
  | "settings";

interface OverviewWorkspaceProps {
  operations: OperationCatalogItem[];
  runs: RunDetail[];
  examples: Array<{ filename: string; workflow: WorkflowDefinition }>;
  workspaceStatus: Record<string, unknown> | null;
  systemInfo: Record<string, unknown> | null;
  onLoadWorkflow: (wf: WorkflowDefinition) => void;
  onNavigate: (tab: WorkspaceTab) => void;
  onSelectRun: (runId: string) => void;
}

export const OverviewWorkspace: React.FC<OverviewWorkspaceProps> = ({
  operations,
  runs,
  examples,
  workspaceStatus,
  systemInfo,
  onLoadWorkflow,
  onNavigate,
  onSelectRun,
}) => {
  const succeededRuns = runs.filter((r) => r.state === "SUCCEEDED").length;
  const failedRuns = runs.filter((r) => r.state === "FAILED").length;
  const categories = Array.from(new Set(operations.map((o) => o.category))).sort();

  return (
    <div className="flex h-full flex-col gap-4 overflow-auto p-4">
      <div className="rounded-lg border border-slate-800 bg-slate-900/70 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h1 className="text-lg font-semibold text-slate-100">Engineering Workflow Engine Studio</h1>
            <p className="text-xs text-slate-400">
              Local-first, typed, reproducible scientific workflow workbench backed by EWE{" "}
              {String(systemInfo?.version ?? "0.5.0")}.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={() => onNavigate("designer")}
              className="rounded border border-sky-600 bg-sky-600/20 px-3 py-1.5 text-xs font-medium text-sky-200 hover:bg-sky-600/30"
            >
              Open Visual Designer
            </button>
            <button
              onClick={() => onNavigate("experiments")}
              className="rounded border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-700"
            >
              Run Parameter Sweep
            </button>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
          <div className="text-[11px] uppercase tracking-wider text-slate-400">Registered Operations</div>
          <div className="mt-1 text-2xl font-semibold text-sky-300">{operations.length}</div>
          <div className="mt-0.5 text-[11px] text-slate-500">{categories.length} scientific categories</div>
        </div>
        <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
          <div className="text-[11px] uppercase tracking-wider text-slate-400">Session Runs</div>
          <div className="mt-1 text-2xl font-semibold text-slate-100">{runs.length}</div>
          <div className="mt-0.5 text-[11px] text-slate-500">
            {succeededRuns} succeeded · {failedRuns} failed
          </div>
        </div>
        <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
          <div className="text-[11px] uppercase tracking-wider text-slate-400">Workspace State</div>
          <div className="mt-1 text-lg font-semibold text-emerald-300">
            {workspaceStatus?.open ? String(workspaceStatus.mode ?? "open") : "In-Memory"}
          </div>
          <div className="mt-0.5 truncate text-[11px] text-slate-500">
            {workspaceStatus?.open ? String(workspaceStatus.path ?? "") : "No implicit disk writes"}
          </div>
        </div>
        <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
          <div className="text-[11px] uppercase tracking-wider text-slate-400">Quick-Start Examples</div>
          <div className="mt-1 text-2xl font-semibold text-amber-300">{examples.length}</div>
          <div className="mt-0.5 text-[11px] text-slate-500">Validated scientific templates</div>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
            Quick-Start Scientific Workflows
          </h2>
          {examples.length === 0 ? (
            <p className="mt-2 text-xs text-slate-500">No example workflow files found.</p>
          ) : (
            <div className="mt-2 flex flex-col gap-2">
              {examples.map((ex) => (
                <div
                  key={ex.filename}
                  className="flex items-center justify-between rounded border border-slate-800 bg-slate-950/70 p-2.5"
                >
                  <div className="min-w-0 pr-2">
                    <div className="truncate text-xs font-semibold text-slate-100">{ex.workflow.name}</div>
                    <div className="truncate text-[11px] text-slate-400">
                      {ex.workflow.description || ex.filename} · {ex.workflow.nodes.length} nodes
                    </div>
                  </div>
                  <button
                    onClick={() => {
                      onLoadWorkflow(ex.workflow);
                      onNavigate("designer");
                    }}
                    className="shrink-0 rounded border border-sky-700 bg-sky-900/40 px-2.5 py-1 text-xs text-sky-200 hover:bg-sky-800/50"
                  >
                    Load in Designer
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
            Recent Execution History
          </h2>
          {runs.length === 0 ? (
            <p className="mt-2 text-xs text-slate-500">
              No runs recorded in this session yet. Load an example or build a workflow in the Designer to execute.
            </p>
          ) : (
            <div className="mt-2 flex flex-col gap-2">
              {runs.slice(0, 8).map((r) => (
                <button
                  key={r.run_id}
                  onClick={() => {
                    onSelectRun(r.run_id);
                    onNavigate("monitor");
                  }}
                  className="flex items-center justify-between rounded border border-slate-800 bg-slate-950/70 p-2 text-left hover:border-slate-700"
                >
                  <div>
                    <div className="font-mono text-xs text-slate-100">{r.run_id}</div>
                    <div className="text-[11px] text-slate-400">
                      {r.workflow_id} · {r.duration_seconds != null ? `${r.duration_seconds.toFixed(3)}s` : "running"}
                    </div>
                  </div>
                  <span
                    className={`rounded px-2 py-0.5 text-[10px] font-semibold ${
                      r.state === "SUCCEEDED"
                        ? "bg-emerald-950 text-emerald-300"
                        : r.state === "FAILED"
                        ? "bg-rose-950 text-rose-300"
                        : "bg-sky-950 text-sky-300"
                    }`}
                  >
                    {r.state}
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
