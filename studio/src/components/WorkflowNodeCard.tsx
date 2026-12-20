import { Handle, Position, type NodeProps } from "@xyflow/react";
import type { StudioNodeData } from "../utils/workflowMapper";

const STATE_BORDER: Record<string, string> = {
  PENDING: "border-slate-600",
  READY: "border-sky-400",
  RUNNING: "border-amber-400 ring-2 ring-amber-400/30",
  SUCCEEDED: "border-emerald-500",
  FAILED: "border-rose-500 ring-2 ring-rose-500/30",
  SKIPPED: "border-slate-700 opacity-60",
  CANCELLED: "border-orange-500 opacity-75",
};

const STATE_BADGE: Record<string, string> = {
  PENDING: "bg-slate-700 text-slate-300",
  READY: "bg-sky-900 text-sky-200",
  RUNNING: "bg-amber-900 text-amber-200",
  SUCCEEDED: "bg-emerald-900 text-emerald-200",
  FAILED: "bg-rose-900 text-rose-200",
  SKIPPED: "bg-slate-800 text-slate-400",
  CANCELLED: "bg-orange-900 text-orange-200",
};

export function WorkflowNodeCard({ data, selected }: NodeProps) {
  const nodeData = data as StudioNodeData;
  const { wfNode, spec, executionState } = nodeData;
  const borderCls = executionState
    ? STATE_BORDER[executionState] || "border-slate-600"
    : selected
      ? "border-sky-400 ring-2 ring-sky-400/30"
      : "border-slate-700";

  const inputs = spec?.inputs || [];
  const outputs = spec?.outputs || [];

  return (
    <div
      className={`min-w-[230px] rounded-md border bg-surface-900 text-xs shadow-lg ${borderCls}`}
    >
      <div className="flex items-center justify-between gap-2 border-b border-slate-800 bg-surface-850 px-2.5 py-1.5 rounded-t-md">
        <div className="truncate font-semibold text-slate-100">{wfNode.display_name}</div>
        {executionState ? (
          <span
            className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${STATE_BADGE[executionState] || "bg-slate-700"}`}
          >
            {executionState}
          </span>
        ) : (
          <span className="font-mono text-[10px] text-slate-400">v{wfNode.operation_version}</span>
        )}
      </div>
      <div className="px-2.5 py-1 text-[10px] font-mono text-sky-400 border-b border-slate-800/70">
        {wfNode.operation_id}
      </div>

      <div className="grid grid-cols-2 gap-1 py-1.5">
        <div className="space-y-1">
          {inputs.map((port) => {
            const bound = wfNode.input_bindings[port.name];
            return (
              <div key={port.name} className="relative flex items-center pl-3 pr-1 py-0.5">
                <Handle
                  type="target"
                  position={Position.Left}
                  id={port.name}
                  className="!h-2.5 !w-2.5 !bg-sky-400 !border-surface-950"
                />
                <span className="truncate text-slate-300" title={`${port.port_type} ${port.unit_hint || ""}`}>
                  {port.name}
                </span>
                {bound && (
                  <span className="ml-1 text-[9px] text-amber-300 font-mono">
                    {bound.kind === "literal" ? "=" : "←"}
                  </span>
                )}
              </div>
            );
          })}
        </div>

        <div className="space-y-1 text-right">
          {outputs.map((port) => (
            <div key={port.name} className="relative flex items-center justify-end pl-1 pr-3 py-0.5">
              <span className="truncate text-emerald-300" title={`${port.port_type} ${port.unit_hint || ""}`}>
                {port.name}
              </span>
              <Handle
                type="source"
                position={Position.Right}
                id={port.name}
                className="!h-2.5 !w-2.5 !bg-emerald-400 !border-surface-950"
              />
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
