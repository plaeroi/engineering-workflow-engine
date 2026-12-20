import { Ban, RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";
import type { EweApiClient } from "../api/client";
import type { ExecutionEvent, RunDetail } from "../types/ewe";

interface ExecutionMonitorWorkspaceProps {
  api: EweApiClient;
  activeRunId: string | null;
  onSelectRun: (runId: string) => void;
  onRunDetailLoaded?: (detail: RunDetail) => void;
}

export function ExecutionMonitorWorkspace({
  api,
  activeRunId,
  onSelectRun,
  onRunDetailLoaded,
}: ExecutionMonitorWorkspaceProps) {
  const [runs, setRuns] = useState<Array<Record<string, unknown>>>([]);
  const [detail, setDetail] = useState<RunDetail | null>(null);
  const [events, setEvents] = useState<ExecutionEvent[]>([]);
  const [precision, setPrecision] = useState<number>(6);
  const [cancelRequested, setCancelRequested] = useState<boolean>(false);

  const refreshRuns = async () => {
    try {
      const res = await api.listRuns(30);
      setRuns(res.runs);
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    refreshRuns();
  }, [activeRunId]);

  useEffect(() => {
    if (!activeRunId) return;
    setEvents([]);
    let cancelled = false;
    const stopStream = api.streamRunEvents(
      activeRunId,
      (evt) => {
        if (!cancelled) {
          setEvents((prev) =>
            prev.some((e) => e.sequence === evt.sequence) ? prev : [...prev, evt],
          );
        }
      },
      async () => {
        if (cancelled) return;
        try {
          const d = await api.getRun(activeRunId);
          setDetail(d);
          onRunDetailLoaded?.(d);
          refreshRuns();
        } catch {
          // ignore
        }
      },
    );

    api
      .getRun(activeRunId)
      .then((d) => {
        if (!cancelled) {
          setDetail(d);
          onRunDetailLoaded?.(d);
        }
      })
      .catch(() => {});

    return () => {
      cancelled = true;
      stopStream();
    };
  }, [activeRunId, api]);

  const handleCancel = async () => {
    if (!activeRunId) return;
    setCancelRequested(true);
    try {
      await api.cancelRun(activeRunId);
    } catch {
      // ignore
    }
  };

  const formatNumeric = (v: unknown): string => {
    if (typeof v === "number") {
      if (!Number.isFinite(v)) return `${String(v)} [NONFINITE WARNING]`;
      return Number(v.toPrecision(precision)).toString();
    }
    return JSON.stringify(v, null, 2);
  };

  const scientificWarnings: Array<{ severity: "ERROR" | "WARNING" | "INFO"; msg: string }> = [];
  if (detail?.outputs) {
    for (const [k, v] of Object.entries(detail.outputs)) {
      if (typeof v === "number" && !Number.isFinite(v)) {
        scientificWarnings.push({
          severity: "ERROR",
          msg: `Output '${k}' produced nonfinite value (${String(v)}).`,
        });
      }
      if (k.includes("condition_number") && typeof v === "number" && v > 1e6) {
        scientificWarnings.push({
          severity: "WARNING",
          msg: `High matrix condition number (${v.toExponential(2)}): linear system may be ill-conditioned.`,
        });
      }
    }
  }
  if (detail?.node_results) {
    for (const [nid, nr] of Object.entries(detail.node_results)) {
      for (const [pk, pv] of Object.entries(nr.outputs ?? {})) {
        if (pk.includes("condition_number") && typeof pv === "number" && pv > 1e6) {
          scientificWarnings.push({
            severity: "WARNING",
            msg: `Node '${nid}' condition_number = ${pv.toExponential(2)} (> 1e6).`,
          });
        }
      }
    }
  }
  if (detail?.state === "CANCELLED" || cancelRequested) {
    scientificWarnings.push({
      severity: "INFO",
      msg:
        detail?.state === "CANCELLED"
          ? "Workflow execution was cancelled cooperatively; downstream unexecuted nodes were marked CANCELLED/SKIPPED."
          : "Cooperative cancellation requested; awaiting active node boundary.",
    });
  }

  return (
    <div className="grid h-full grid-cols-[270px_1fr] overflow-hidden">
      <aside className="flex flex-col border-r border-slate-800 bg-surface-900 overflow-hidden">
        <div className="flex items-center justify-between border-b border-slate-800 p-3">
          <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Execution Runs
          </span>
          <button
            onClick={refreshRuns}
            title="Refresh runs"
            className="rounded p-1 text-slate-400 hover:bg-surface-800"
          >
            <RefreshCw className="h-3.5 w-3.5" />
          </button>
        </div>
        <div className="flex-1 overflow-y-auto p-2 space-y-1">
          {runs.length === 0 ? (
            <div className="p-2 text-xs text-slate-500">No runs recorded yet.</div>
          ) : (
            runs.map((r) => {
              const rid = String(r.tracking_id || r.run_id);
              return (
                <button
                  key={String(r.run_id)}
                  onClick={() => onSelectRun(String(r.run_id))}
                  className={`w-full rounded border px-2.5 py-2 text-left text-xs ${
                    activeRunId === r.run_id || activeRunId === rid
                      ? "border-sky-500 bg-sky-950/30"
                      : "border-slate-800 bg-surface-850 hover:border-slate-700"
                  }`}
                >
                  <div className="flex justify-between font-medium">
                    <span className="truncate text-slate-100">{String(r.workflow_id)}</span>
                    <span className="font-mono text-[10px] text-sky-400">{String(r.state)}</span>
                  </div>
                  <div className="truncate font-mono text-[10px] text-slate-500">
                    {String(r.run_id)}
                  </div>
                </button>
              );
            })
          )}
        </div>
      </aside>

      <section className="overflow-y-auto p-5 space-y-4 bg-surface-950">
        {!detail ? (
          <div className="text-sm text-slate-400">
            Select or execute a workflow to inspect live node states, metrics, and events.
          </div>
        ) : (
          <>
            <div className="flex items-center justify-between border-b border-slate-800 pb-3">
              <div>
                <h2 className="text-base font-semibold text-slate-100">
                  Run {detail.run_id} ({detail.state})
                </h2>
                <div className="font-mono text-[11px] text-slate-400">
                  workflow={detail.workflow_id} · digest={detail.semantic_digest?.slice(0, 16)}
                </div>
              </div>
              {!detail.done && (
                <button
                  onClick={handleCancel}
                  className="flex items-center gap-1 rounded bg-rose-700 px-3 py-1 text-xs font-medium text-white hover:bg-rose-600"
                >
                  <Ban className="h-3.5 w-3.5" /> Cancel
                </button>
              )}
            </div>

            {detail.metrics && (
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                <div className="rounded border border-slate-800 bg-surface-900 p-2.5">
                  <div className="text-slate-400">Duration</div>
                  <div className="font-mono text-sm text-slate-100">
                    {detail.metrics.workflow_duration_seconds?.toFixed(4)} s
                  </div>
                </div>
                <div className="rounded border border-slate-800 bg-surface-900 p-2.5">
                  <div className="text-slate-400">Completed Nodes</div>
                  <div className="font-mono text-sm text-emerald-400">
                    {detail.metrics.completed_operations}
                  </div>
                </div>
                <div className="rounded border border-slate-800 bg-surface-900 p-2.5">
                  <div className="text-slate-400">Peak Concurrency</div>
                  <div className="font-mono text-sm text-sky-400">
                    {detail.metrics.peak_observed_concurrency}
                  </div>
                </div>
                <div className="rounded border border-slate-800 bg-surface-900 p-2.5">
                  <div className="text-slate-400">Cache Hits / Misses</div>
                  <div className="font-mono text-sm text-slate-100">
                    {detail.metrics.cache_hits} / {detail.metrics.cache_misses}
                  </div>
                </div>
              </div>
            )}

              {detail.outputs && Object.keys(detail.outputs).length > 0 && (
              <div className="rounded border border-slate-800 bg-surface-900 p-3">
                <div className="flex items-center justify-between mb-2">
                  <div className="text-xs font-semibold uppercase text-emerald-400">
                    Workflow Outputs
                  </div>
                  <label className="flex items-center gap-1.5 text-[11px] text-slate-400">
                    <span>Precision:</span>
                    <select
                      aria-label="Output precision"
                      value={precision}
                      onChange={(e) => setPrecision(Number(e.target.value))}
                      className="rounded border border-slate-700 bg-surface-950 px-1.5 py-0.5 text-slate-200"
                    >
                      {[3, 4, 6, 8, 10, 12].map((p) => (
                        <option key={p} value={p}>
                          {p} sig figs
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  {Object.entries(detail.outputs).map(([k, v]) => (
                    <div
                      key={k}
                      className="flex items-center justify-between rounded border border-slate-800 bg-surface-950 px-2.5 py-1.5 font-mono text-xs"
                    >
                      <span className="text-slate-300">{k}</span>
                      <span className="text-sky-300 font-semibold">{formatNumeric(v)}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {(scientificWarnings.length > 0 || (detail.diagnostics && detail.diagnostics.length > 0)) && (
              <div className="rounded border border-slate-800 bg-surface-900 p-3 space-y-1.5">
                <div className="text-xs font-semibold uppercase text-slate-300">
                  Scientific & Execution Diagnostics
                </div>
                {scientificWarnings.map((w, i) => (
                  <div
                    key={`sw-${i}`}
                    className={`rounded border px-2.5 py-1.5 text-xs ${
                      w.severity === "ERROR"
                        ? "border-rose-800 bg-rose-950/50 text-rose-200"
                        : w.severity === "WARNING"
                        ? "border-amber-800 bg-amber-950/40 text-amber-200"
                        : "border-sky-800 bg-sky-950/40 text-sky-200"
                    }`}
                  >
                    <span className="font-mono font-semibold mr-1.5">[{w.severity}]</span>
                    {w.msg}
                  </div>
                ))}
                {(detail.diagnostics ?? []).map((d, i) => (
                  <div
                    key={`dg-${i}`}
                    className={`rounded border px-2.5 py-1.5 text-xs ${
                      d.severity === "ERROR"
                        ? "border-rose-800 bg-rose-950/50 text-rose-200"
                        : d.severity === "WARNING"
                        ? "border-amber-800 bg-amber-950/40 text-amber-200"
                        : "border-sky-800 bg-sky-950/40 text-sky-200"
                    }`}
                  >
                    <span className="font-mono font-semibold mr-1.5">
                      [{d.severity} · {d.code}]
                    </span>
                    {d.node_id ? `${d.node_id}: ` : ""}
                    {d.message}
                  </div>
                ))}
              </div>
            )}

            <div className="rounded border border-slate-800 bg-surface-900 p-3">
              <div className="text-xs font-semibold uppercase text-slate-400 mb-2">
                Execution Event Stream ({events.length})
              </div>
              <div className="max-h-64 overflow-y-auto space-y-1 font-mono text-[11px]">
                {events.map((ev) => (
                  <div key={ev.sequence} className="flex gap-2 border-b border-slate-800/60 py-1">
                    <span className="text-slate-500 w-8">#{ev.sequence}</span>
                    <span className="text-sky-400 w-52 shrink-0">{ev.event_type}</span>
                    <span className="text-amber-300 w-32 shrink-0">{ev.node_id || "-"}</span>
                    <span className="text-slate-300 truncate">{JSON.stringify(ev.payload)}</span>
                  </div>
                ))}
              </div>
            </div>
          </>
        )}
      </section>
    </div>
  );
}
