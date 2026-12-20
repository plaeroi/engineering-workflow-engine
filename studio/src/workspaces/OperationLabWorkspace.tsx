import { Play } from "lucide-react";
import { useMemo, useState } from "react";
import type { EweApiClient } from "../api/client";
import { MathFormula } from "../components/MathFormula";
import type { Diagnostic, OperationCatalogItem } from "../types/ewe";

interface OperationLabWorkspaceProps {
  api: EweApiClient;
  catalog: OperationCatalogItem[];
}

export function OperationLabWorkspace({ api, catalog }: OperationLabWorkspaceProps) {
  const [search, setSearch] = useState("");
  const [selectedId, setSelectedId] = useState<string>(
    catalog.find((c) => c.operation_id === "aero.dynamic_pressure")?.operation_id ||
      catalog[0]?.operation_id ||
      "",
  );
  const [inputValues, setInputValues] = useState<Record<string, string>>({
    density: "1.225",
    velocity: "100.0",
  });
  const [configText, setConfigText] = useState("{}");
  const [execResult, setExecResult] = useState<{
    state: string;
    outputs: Record<string, unknown>;
    diagnostics: Diagnostic[];
    duration_seconds: number;
  } | null>(null);
  const [errorMsg, setErrorMsg] = useState("");

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return catalog;
    return catalog.filter(
      (op) =>
        op.operation_id.toLowerCase().includes(q) ||
        op.name.toLowerCase().includes(q) ||
        op.description.toLowerCase().includes(q),
    );
  }, [catalog, search]);

  const selected = catalog.find((c) => c.operation_id === selectedId) || filtered[0];

  const handleRun = async () => {
    if (!selected) return;
    setErrorMsg("");
    try {
      const inputs: Record<string, unknown> = {};
      for (const p of selected.inputs) {
        const raw = inputValues[p.name];
        if (raw !== undefined && raw.trim() !== "") {
          inputs[p.name] = JSON.parse(raw);
        }
      }
      const cfg = configText.trim() ? (JSON.parse(configText) as Record<string, unknown>) : {};
      const res = await api.executeOperation(selected.operation_id, {
        version: selected.version,
        inputs,
        config: cfg,
      });
      setExecResult(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Execution failed");
    }
  };

  return (
    <div className="grid h-full grid-cols-[290px_1fr] overflow-hidden">
      <aside className="flex flex-col border-r border-slate-800 bg-surface-900 overflow-hidden">
        <div className="border-b border-slate-800 p-3">
          <div className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-2">
            Operation Catalog ({catalog.length})
          </div>
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search operations..."
            className="w-full rounded border border-slate-700 bg-surface-950 px-2.5 py-1.5 text-xs text-slate-100"
          />
        </div>
        <div className="flex-1 overflow-y-auto p-2 space-y-1">
          {filtered.map((op) => (
            <button
              key={`${op.operation_id}@${op.version}`}
              onClick={() => {
                setSelectedId(op.operation_id);
                setExecResult(null);
                setErrorMsg("");
              }}
              className={`w-full rounded border px-2.5 py-1.5 text-left text-xs ${
                selected?.operation_id === op.operation_id
                  ? "border-sky-500 bg-sky-950/30"
                  : "border-slate-800 bg-surface-850 hover:border-slate-700"
              }`}
            >
              <div className="font-medium text-slate-100 truncate">{op.name}</div>
              <div className="font-mono text-[10px] text-sky-400 truncate">{op.operation_id}</div>
            </button>
          ))}
        </div>
      </aside>

      <section className="overflow-y-auto p-5 space-y-5 bg-surface-950">
        {!selected ? (
          <div className="text-sm text-slate-400">No operations available.</div>
        ) : (
          <>
            <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-800 pb-4">
              <div>
                <h2 className="text-lg font-semibold text-slate-100">{selected.name}</h2>
                <div className="font-mono text-xs text-sky-400">
                  {selected.operation_id}@{selected.version} · {selected.category}
                </div>
                <p className="mt-2 text-xs text-slate-300 max-w-2xl">{selected.description}</p>
              </div>
              <div className="flex flex-wrap gap-2 text-[11px]">
                <span className="rounded bg-surface-800 px-2 py-1 text-slate-300">
                  {selected.side_effect}
                </span>
                <span className="rounded bg-surface-800 px-2 py-1 text-slate-300">
                  {selected.determinism}
                </span>
                <span
                  className={`rounded px-2 py-1 ${
                    selected.dependencies_available
                      ? "bg-emerald-950 text-emerald-300"
                      : "bg-rose-950 text-rose-300"
                  }`}
                >
                  {selected.dependencies_available ? "Deps Ready" : "Missing Optional Deps"}
                </span>
              </div>
            </div>

            {selected.formula && (
              <div className="rounded border border-slate-800 bg-surface-900 p-3">
                <div className="text-[11px] font-semibold uppercase text-slate-400 mb-1">
                  Mathematical Formulation
                </div>
                <MathFormula formula={selected.formula} className="text-sm text-sky-200" />
              </div>
            )}

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div className="rounded border border-slate-800 bg-surface-900 p-3 space-y-3">
                <div className="text-xs font-semibold uppercase text-slate-400">
                  Controlled Test Inputs
                </div>
                {selected.inputs.map((port) => (
                  <div key={port.name}>
                    <label className="flex justify-between text-xs text-slate-200 mb-1">
                      <span>{port.name}</span>
                      <span className="font-mono text-[10px] text-slate-400">
                        {port.port_type}
                        {port.unit_hint ? ` [${port.unit_hint}]` : ""}
                      </span>
                    </label>
                    <input
                      type="text"
                      value={inputValues[port.name] ?? ""}
                      onChange={(e) =>
                        setInputValues((prev) => ({ ...prev, [port.name]: e.target.value }))
                      }
                      placeholder={port.has_default ? `default: ${JSON.stringify(port.default_value)}` : "JSON value"}
                      className="w-full rounded border border-slate-700 bg-surface-950 px-2.5 py-1.5 font-mono text-xs text-slate-100"
                    />
                  </div>
                ))}
                <div>
                  <label className="block text-xs text-slate-300 mb-1">Config (JSON)</label>
                  <input
                    type="text"
                    value={configText}
                    onChange={(e) => setConfigText(e.target.value)}
                    className="w-full rounded border border-slate-700 bg-surface-950 px-2.5 py-1.5 font-mono text-xs text-slate-100"
                  />
                </div>
                <button
                  onClick={handleRun}
                  className="flex items-center gap-1.5 rounded bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500"
                >
                  <Play className="h-3.5 w-3.5" /> Execute Operation
                </button>
                {errorMsg && <div className="text-xs text-rose-400">{errorMsg}</div>}
              </div>

              <div className="rounded border border-slate-800 bg-surface-900 p-3 space-y-3">
                <div className="text-xs font-semibold uppercase text-slate-400">
                  Outputs & Assumptions
                </div>
                {execResult ? (
                  <div className="space-y-2 text-xs">
                    <div className="flex justify-between">
                      <span
                        className={
                          execResult.state === "SUCCEEDED" ? "text-emerald-400" : "text-rose-400"
                        }
                      >
                        State: {execResult.state}
                      </span>
                      <span className="font-mono text-slate-400">
                        {(execResult.duration_seconds * 1000).toFixed(3)} ms
                      </span>
                    </div>
                    <pre className="rounded border border-slate-800 bg-surface-950 p-2 font-mono text-[11px] text-slate-100 overflow-x-auto">
                      {JSON.stringify(execResult.outputs, null, 2)}
                    </pre>
                    {execResult.diagnostics.length > 0 && (
                      <div className="text-rose-300 font-mono text-[11px]">
                        {execResult.diagnostics.map((d, i) => (
                          <div key={i}>
                            [{d.code}] {d.message}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                ) : (
                  <div className="text-xs text-slate-500">
                    Run the operation to inspect validated outputs and timings.
                  </div>
                )}

                {selected.scientific_assumptions.length > 0 && (
                  <div className="pt-2 border-t border-slate-800">
                    <div className="text-[11px] font-semibold text-slate-400 mb-1">Assumptions</div>
                    <ul className="list-disc pl-4 space-y-0.5 text-[11px] text-slate-300">
                      {selected.scientific_assumptions.map((a, i) => (
                        <li key={i}>{a}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            </div>
          </>
        )}
      </section>
    </div>
  );
}
