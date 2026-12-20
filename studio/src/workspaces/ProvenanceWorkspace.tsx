import React, { useEffect, useState } from "react";
import type { EweApiClient } from "../api/client";
import type { RunDetail, WorkflowDefinition } from "../types/ewe";

interface ProvenanceWorkspaceProps {
  api: EweApiClient;
  runs: RunDetail[];
  activeRunId: string | null;
  activeWorkflow: WorkflowDefinition;
  baselineRunDetail: RunDetail | null;
  onSelectBaselineRun: (run: RunDetail | null) => void;
}

export const ProvenanceWorkspace: React.FC<ProvenanceWorkspaceProps> = ({
  api,
  runs,
  activeRunId,
  activeWorkflow,
  baselineRunDetail,
  onSelectBaselineRun,
}) => {
  const [selectedRunId, setSelectedRunId] = useState<string>(activeRunId ?? runs[0]?.run_id ?? "");
  const [compareRunId, setCompareRunId] = useState<string>(baselineRunDetail?.run_id ?? "");
  const [provenance, setProvenance] = useState<Record<string, unknown> | null>(null);
  const [comparison, setComparison] = useState<Record<string, unknown> | null>(null);
  const [wfDiff, setWfDiff] = useState<Record<string, unknown> | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (activeRunId && !selectedRunId) {
      setSelectedRunId(activeRunId);
    }
  }, [activeRunId, selectedRunId]);

  useEffect(() => {
    if (!selectedRunId) {
      setProvenance(null);
      return;
    }
    let cancelled = false;
    (async () => {
      setError(null);
      try {
        const res = await api.getProvenance(selectedRunId);
        if (!cancelled) setProvenance(res);
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load provenance");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [selectedRunId, api]);

  const handleCompareRuns = async () => {
    if (!selectedRunId || !compareRunId) return;
    try {
      const [runA, runB] = await Promise.all([api.getRun(compareRunId), api.getRun(selectedRunId)]);
      onSelectBaselineRun(runA);
      const res = await api.compareResults(runA.outputs ?? {}, runB.outputs ?? {});
      setComparison(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Run comparison failed");
    }
  };

  const handleCheckSelfDiff = async () => {
    try {
      const res = await api.diffWorkflows(activeWorkflow, {
        ...activeWorkflow,
        revision: activeWorkflow.revision + 1,
      });
      setWfDiff(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Workflow diff failed");
    }
  };

  const selectedRun = runs.find((r) => r.run_id === selectedRunId) ?? null;

  return (
    <div className="flex h-full flex-col gap-3 p-4 overflow-auto">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800 bg-slate-900/70 p-3">
        <div>
          <h2 className="text-sm font-semibold text-slate-100">Provenance, Reproducibility & Comparison</h2>
          <p className="text-xs text-slate-400">
            Inspect run lineage, semantic workflow digests, environment fingerprints, and baseline-vs-modified deltas.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <select
            value={selectedRunId}
            onChange={(e) => setSelectedRunId(e.target.value)}
            className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1 text-slate-100"
          >
            <option value="">Select run...</option>
            {runs.map((r) => (
              <option key={r.run_id} value={r.run_id}>
                {r.run_id} ({r.workflow_id} · {r.state})
              </option>
            ))}
          </select>
          <button
            onClick={() => void handleCheckSelfDiff()}
            className="rounded border border-slate-700 bg-slate-800 px-2.5 py-1 text-slate-200 hover:bg-slate-700"
          >
            Check Workflow Revision Digest
          </button>
        </div>
      </div>

      {error && <div className="rounded border border-rose-800 bg-rose-950/60 p-2 text-xs text-rose-200">{error}</div>}

      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
            Reproducibility Fingerprint
          </h3>
          {selectedRun ? (
            <div className="mt-2 space-y-1.5 text-xs">
              <div className="flex justify-between rounded bg-slate-950/70 px-2 py-1">
                <span className="text-slate-400">Run ID</span>
                <span className="font-mono text-sky-300">{selectedRun.run_id}</span>
              </div>
              <div className="flex justify-between rounded bg-slate-950/70 px-2 py-1">
                <span className="text-slate-400">Workflow & Revision</span>
                <span className="font-mono text-slate-200">
                  {selectedRun.workflow_id} r{selectedRun.workflow_revision ?? 1}
                </span>
              </div>
              <div className="flex justify-between rounded bg-slate-950/70 px-2 py-1">
                <span className="text-slate-400">Semantic Digest</span>
                <span className="truncate pl-4 font-mono text-[11px] text-emerald-300">
                  {selectedRun.semantic_digest ?? "unavailable"}
                </span>
              </div>
              <div className="flex justify-between rounded bg-slate-950/70 px-2 py-1">
                <span className="text-slate-400">State</span>
                <span className="font-semibold text-slate-100">{selectedRun.state}</span>
              </div>
            </div>
          ) : (
            <p className="mt-2 text-xs text-slate-500">Execute a workflow to inspect its provenance record.</p>
          )}
        </div>

        <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
            Baseline vs Modified Run Comparison
          </h3>
          <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
            <select
              value={compareRunId}
              onChange={(e) => setCompareRunId(e.target.value)}
              className="flex-1 rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-100"
            >
              <option value="">Select baseline run...</option>
              {runs.map((r) => (
                <option key={r.run_id} value={r.run_id}>
                  {r.run_id} ({r.workflow_id})
                </option>
              ))}
            </select>
            <button
              onClick={() => void handleCompareRuns()}
              disabled={!selectedRunId || !compareRunId}
              className="rounded border border-sky-700 bg-sky-900/40 px-3 py-1 text-sky-200 hover:bg-sky-800/50 disabled:opacity-50"
            >
              Compare Outputs
            </button>
          </div>
          {comparison && (
            <pre className="mt-2 max-h-48 overflow-auto rounded bg-slate-950 p-2 font-mono text-[11px] text-slate-200">
              {JSON.stringify(comparison, null, 2)}
            </pre>
          )}
        </div>
      </div>

      {wfDiff && (
        <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
            Workflow Revision Diff Preview
          </h3>
          <pre className="mt-2 max-h-48 overflow-auto rounded bg-slate-950 p-2 font-mono text-[11px] text-slate-200">
            {JSON.stringify(wfDiff, null, 2)}
          </pre>
        </div>
      )}

      <div className="flex-1 rounded-lg border border-slate-800 bg-slate-900/60 p-3">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
          Run Provenance Graph & Lineage Record
        </h3>
        <pre className="mt-2 max-h-80 overflow-auto rounded bg-slate-950 p-2.5 font-mono text-[11px] text-slate-200">
          {provenance ? JSON.stringify(provenance, null, 2) : "No provenance record selected."}
        </pre>
      </div>
    </div>
  );
};
