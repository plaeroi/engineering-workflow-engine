import { Play } from "lucide-react";
import { useState } from "react";
import type { EweApiClient } from "../api/client";
import type { WorkflowDefinition } from "../types/ewe";

interface ExperimentsWorkspaceProps {
  api: EweApiClient;
  workflow: WorkflowDefinition;
  onExperimentCompleted?: (result: Record<string, unknown>) => void;
}

export function ExperimentsWorkspace({
  api,
  workflow,
  onExperimentCompleted,
}: ExperimentsWorkspaceProps) {
  const [paramName, setParamName] = useState(workflow.inputs[0]?.name || "velocity");
  const [paramKind, setParamKind] = useState<"values" | "linear" | "log">("values");
  const [valuesText, setValuesText] = useState("50, 75, 100, 125, 150");
  const [startVal, setStartVal] = useState(50);
  const [stopVal, setStopVal] = useState(150);
  const [countVal, setCountVal] = useState(5);
  const [mode, setMode] = useState<"sequential" | "thread">("thread");
  const [workers, setWorkers] = useState(4);
  const [objectiveOutput, setObjectiveOutput] = useState(workflow.outputs[0]?.name || "");
  const [direction, setDirection] = useState<"maximize" | "minimize">("maximize");
  const [expResult, setExpResult] = useState<Record<string, unknown> | null>(null);
  const [sensResult, setSensResult] = useState<Record<string, unknown> | null>(null);
  const [errorMsg, setErrorMsg] = useState("");

  const buildExperiment = () => {
    const paramSpec =
      paramKind === "values"
        ? {
            kind: "values",
            name: paramName,
            values: valuesText
              .split(",")
              .map((s) => Number(s.trim()))
              .filter((n) => Number.isFinite(n)),
          }
        : {
            kind: paramKind,
            name: paramName,
            start: startVal,
            stop: stopVal,
            count: countVal,
          };

    return {
      experiment_id: `exp_studio_${workflow.workflow_id}`,
      name: `Sweep: ${workflow.name}`,
      workflow,
      parameters: [paramSpec],
      combination_mode: "cartesian",
      objective: objectiveOutput ? { output_name: objectiveOutput, direction } : null,
      max_cases: 256,
    };
  };

  const handleRun = async () => {
    setErrorMsg("");
    try {
      const exp = buildExperiment();
      const res = await api.runExperiment(exp, {
        mode,
        max_concurrent_nodes: workers,
      });
      setExpResult(res);
      onExperimentCompleted?.(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Experiment execution failed");
    }
  };

  const handleSensitivity = async () => {
    setErrorMsg("");
    try {
      const baseInputs: Record<string, unknown> = {};
      for (const inp of workflow.inputs) {
        baseInputs[inp.name] = inp.has_default ? inp.default_value : 100.0;
      }
      const res = await api.runSensitivity({
        workflow,
        base_inputs: baseInputs,
        parameter_name: paramName,
        perturbation_delta: 0.01,
        output_name: objectiveOutput || workflow.outputs[0]?.name || "",
        method: "central",
      });
      setSensResult(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Sensitivity failed");
    }
  };

  const cases = (expResult?.cases as Array<Record<string, unknown>>) || [];
  const best = expResult?.best_observed_case as Record<string, unknown> | null | undefined;

  return (
    <div className="h-full overflow-y-auto p-5 space-y-5 bg-surface-950">
      <div className="border-b border-slate-800 pb-3">
        <h2 className="text-lg font-semibold text-slate-100">Computational Experiments</h2>
        <p className="text-xs text-slate-400">
          Configure parameter sweeps, bounded worker policies, objective ranking, and local
          finite-difference sensitivity for <span className="font-mono">{workflow.workflow_id}</span>.
        </p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 rounded border border-slate-800 bg-surface-900 p-4 text-xs">
        <div className="space-y-2">
          <label className="block text-slate-300 font-medium">Sweep Parameter</label>
          <input
            type="text"
            value={paramName}
            onChange={(e) => setParamName(e.target.value)}
            className="w-full rounded border border-slate-700 bg-surface-950 px-2.5 py-1.5 font-mono text-slate-100"
          />
          <select
            value={paramKind}
            onChange={(e) => setParamKind(e.target.value as "values" | "linear" | "log")}
            className="w-full rounded border border-slate-700 bg-surface-950 px-2.5 py-1.5 text-slate-100"
          >
            <option value="values">Explicit Values</option>
            <option value="linear">Linear Range</option>
            <option value="log">Logarithmic Range</option>
          </select>
          {paramKind === "values" ? (
            <input
              type="text"
              value={valuesText}
              onChange={(e) => setValuesText(e.target.value)}
              className="w-full rounded border border-slate-700 bg-surface-950 px-2.5 py-1.5 font-mono text-slate-100"
            />
          ) : (
            <div className="grid grid-cols-3 gap-2">
              <input
                type="number"
                value={startVal}
                onChange={(e) => setStartVal(Number(e.target.value))}
                className="rounded border border-slate-700 bg-surface-950 px-2 py-1 font-mono"
              />
              <input
                type="number"
                value={stopVal}
                onChange={(e) => setStopVal(Number(e.target.value))}
                className="rounded border border-slate-700 bg-surface-950 px-2 py-1 font-mono"
              />
              <input
                type="number"
                value={countVal}
                onChange={(e) => setCountVal(Number(e.target.value))}
                className="rounded border border-slate-700 bg-surface-950 px-2 py-1 font-mono"
              />
            </div>
          )}
        </div>

        <div className="space-y-2">
          <label className="block text-slate-300 font-medium">Execution & Objective</label>
          <div className="grid grid-cols-2 gap-2">
            <select
              value={mode}
              onChange={(e) => setMode(e.target.value as "sequential" | "thread")}
              className="rounded border border-slate-700 bg-surface-950 px-2 py-1.5 text-slate-100"
            >
              <option value="sequential">Sequential</option>
              <option value="thread">Thread Pool</option>
            </select>
            <input
              type="number"
              min={1}
              max={16}
              value={workers}
              onChange={(e) => setWorkers(Number(e.target.value))}
              className="rounded border border-slate-700 bg-surface-950 px-2 py-1.5 font-mono"
            />
          </div>
          <div className="grid grid-cols-2 gap-2">
            <input
              type="text"
              value={objectiveOutput}
              onChange={(e) => setObjectiveOutput(e.target.value)}
              placeholder="Objective output"
              className="rounded border border-slate-700 bg-surface-950 px-2 py-1.5 font-mono"
            />
            <select
              value={direction}
              onChange={(e) => setDirection(e.target.value as "maximize" | "minimize")}
              className="rounded border border-slate-700 bg-surface-950 px-2 py-1.5 text-slate-100"
            >
              <option value="maximize">Maximize</option>
              <option value="minimize">Minimize</option>
            </select>
          </div>
        </div>

        <div className="flex flex-col justify-end gap-2">
          <button
            onClick={handleRun}
            className="flex items-center justify-center gap-1.5 rounded bg-emerald-600 px-3 py-2 font-semibold text-white hover:bg-emerald-500"
          >
            <Play className="h-3.5 w-3.5" /> Run Parameter Sweep
          </button>
          <button
            onClick={handleSensitivity}
            className="rounded border border-sky-600/60 bg-sky-950/40 px-3 py-1.5 font-medium text-sky-300 hover:bg-sky-900/50"
          >
            Run Local Sensitivity (dF/dp)
          </button>
          {errorMsg && <div className="text-rose-400">{errorMsg}</div>}
        </div>
      </div>

      {best && (
        <div className="rounded border border-emerald-700/50 bg-emerald-950/20 p-3 text-xs">
          <div className="font-semibold text-emerald-300">
            Best Observed Feasible Sample ({String(best.case_id)}) — Not a proven global optimum
          </div>
          <div className="mt-1 font-mono text-slate-200">
            params={JSON.stringify(best.parameters)} → outputs={JSON.stringify(best.outputs)}
          </div>
        </div>
      )}

      {sensResult && (
        <div className="rounded border border-sky-800/60 bg-surface-900 p-3 text-xs">
          <div className="font-semibold text-sky-300 mb-1">Local Finite-Difference Sensitivity</div>
          <pre className="font-mono text-[11px] text-slate-200">
            {JSON.stringify(sensResult, null, 2)}
          </pre>
        </div>
      )}

      {cases.length > 0 && (
        <div className="rounded border border-slate-800 bg-surface-900 overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-800 bg-surface-850 text-slate-400">
              <tr>
                <th className="px-3 py-2">Case</th>
                <th className="px-3 py-2">State</th>
                <th className="px-3 py-2">Parameters</th>
                <th className="px-3 py-2">Outputs</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70 font-mono text-[11px]">
              {cases.map((c) => (
                <tr key={String(c.case_id)}>
                  <td className="px-3 py-2 text-slate-200">{String(c.case_id)}</td>
                  <td className="px-3 py-2 text-emerald-400">{String(c.state)}</td>
                  <td className="px-3 py-2 text-slate-300">{JSON.stringify(c.parameters)}</td>
                  <td className="px-3 py-2 text-slate-200">{JSON.stringify(c.outputs)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
