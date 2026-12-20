import React, { useEffect, useMemo, useRef, useState } from "react";
import Plotly from "plotly.js-dist-min";
import { Canvas } from "@react-three/fiber";
import { OrbitControls, Grid, Text } from "@react-three/drei";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";
import type { RunDetail } from "../types/ewe";

interface VisualizationWorkspaceProps {
  runDetail: RunDetail | null;
  baselineRunDetail: RunDetail | null;
  experimentResult: Record<string, unknown> | null;
  theme: "dark" | "light";
  reducedMotion: boolean;
}

type PlotMode =
  | "line"
  | "scatter"
  | "bar"
  | "histogram"
  | "heatmap"
  | "contour"
  | "comparison"
  | "3d_scatter"
  | "3d_surface"
  | "3d_vectors";

interface ExtractedSeries {
  id: string;
  label: string;
  kind: "scalar" | "array1d" | "matrix2d" | "vectors3d" | "plot_descriptor";
  values: unknown;
  unit?: string;
  quantityKind?: string;
  provenanceSource: string;
}

function isFiniteNumber(v: unknown): v is number {
  return typeof v === "number" && Number.isFinite(v);
}

function isNumericArray1D(v: unknown): v is number[] {
  return Array.isArray(v) && v.length > 0 && v.every(isFiniteNumber);
}

function isNumericMatrix2D(v: unknown): v is number[][] {
  return (
    Array.isArray(v) &&
    v.length >= 2 &&
    Array.isArray(v[0]) &&
    v[0].length >= 2 &&
    v.every((row) => Array.isArray(row) && row.length === v[0].length && row.every(isFiniteNumber))
  );
}

function isVector3DList(v: unknown): v is [number, number, number][] {
  return (
    Array.isArray(v) &&
    v.length > 0 &&
    v.every((item) => Array.isArray(item) && item.length === 3 && item.every(isFiniteNumber))
  );
}

function extractSeriesFromRun(run: RunDetail | null, prefix: string): ExtractedSeries[] {
  if (!run) return [];
  const items: ExtractedSeries[] = [];
  const prov = `${prefix}run:${run.run_id}${run.semantic_digest ? ` (${run.semantic_digest.slice(0, 10)})` : ""}`;

  if (run.outputs) {
    for (const [key, val] of Object.entries(run.outputs)) {
      pushExtracted(items, `${prefix}out:${key}`, key, val, prov);
    }
  }
  if (run.node_results) {
    for (const [nodeId, nr] of Object.entries(run.node_results)) {
      for (const [port, val] of Object.entries(nr.outputs ?? {})) {
        pushExtracted(items, `${prefix}node:${nodeId}.${port}`, `${nodeId}.${port}`, val, prov);
      }
    }
  }
  return items;
}

function pushExtracted(
  items: ExtractedSeries[],
  id: string,
  label: string,
  val: unknown,
  provenanceSource: string
) {
  if (val && typeof val === "object" && !Array.isArray(val)) {
    const obj = val as Record<string, unknown>;
    // Quantity descriptor
    if ("value" in obj && isFiniteNumber(obj.value)) {
      items.push({
        id,
        label,
        kind: "scalar",
        values: obj.value,
        unit: typeof obj.unit === "string" ? obj.unit : undefined,
        quantityKind: typeof obj.quantity_kind === "string" ? obj.quantity_kind : undefined,
        provenanceSource,
      });
      return;
    }
    // Scientific plot descriptor (from Phase 2 visualization operations)
    if ("plot_type" in obj || "series" in obj || "x" in obj || "y" in obj) {
      items.push({
        id,
        label: `${label} [descriptor]`,
        kind: "plot_descriptor",
        values: obj,
        unit: typeof obj.y_unit === "string" ? obj.y_unit : undefined,
        provenanceSource,
      });
      if (isNumericArray1D(obj.x)) {
        items.push({
          id: `${id}.x`,
          label: `${label}.x`,
          kind: "array1d",
          values: obj.x,
          unit: typeof obj.x_unit === "string" ? obj.x_unit : undefined,
          provenanceSource,
        });
      }
      if (isNumericArray1D(obj.y)) {
        items.push({
          id: `${id}.y`,
          label: `${label}.y`,
          kind: "array1d",
          values: obj.y,
          unit: typeof obj.y_unit === "string" ? obj.y_unit : undefined,
          provenanceSource,
        });
      }
      if (isNumericMatrix2D(obj.z ?? obj.matrix ?? obj.values)) {
        items.push({
          id: `${id}.matrix`,
          label: `${label}.matrix`,
          kind: "matrix2d",
          values: obj.z ?? obj.matrix ?? obj.values,
          provenanceSource,
        });
      }
      return;
    }
    // Generic object with numeric arrays inside
    for (const [subk, subv] of Object.entries(obj)) {
      if (isNumericMatrix2D(subv)) {
        items.push({ id: `${id}.${subk}`, label: `${label}.${subk}`, kind: "matrix2d", values: subv, provenanceSource });
      } else if (isVector3DList(subv)) {
        items.push({ id: `${id}.${subk}`, label: `${label}.${subk}`, kind: "vectors3d", values: subv, provenanceSource });
      } else if (isNumericArray1D(subv)) {
        items.push({ id: `${id}.${subk}`, label: `${label}.${subk}`, kind: "array1d", values: subv, provenanceSource });
      }
    }
    return;
  }

  if (isFiniteNumber(val)) {
    items.push({ id, label, kind: "scalar", values: val, provenanceSource });
  } else if (isVector3DList(val)) {
    items.push({ id, label, kind: "vectors3d", values: val, provenanceSource });
  } else if (isNumericMatrix2D(val)) {
    items.push({ id, label, kind: "matrix2d", values: val, provenanceSource });
  } else if (isNumericArray1D(val)) {
    items.push({ id, label, kind: "array1d", values: val, provenanceSource });
  }
}

function extractSeriesFromExperiment(exp: Record<string, unknown> | null): ExtractedSeries[] {
  if (!exp) return [];
  const cases = Array.isArray(exp.cases) ? (exp.cases as Array<Record<string, unknown>>) : [];
  if (cases.length === 0) return [];
  const prov = `experiment:${String(exp.experiment_id ?? "latest")} (${cases.length} cases)`;

  const paramKeys = new Set<string>();
  const outKeys = new Set<string>();
  for (const c of cases) {
    const params = (c.parameters ?? {}) as Record<string, unknown>;
    const outs = (c.outputs ?? {}) as Record<string, unknown>;
    Object.keys(params).forEach((k) => paramKeys.add(k));
    Object.keys(outs).forEach((k) => outKeys.add(k));
  }

  const items: ExtractedSeries[] = [];
  for (const pk of paramKeys) {
    const arr = cases.map((c) => (c.parameters as Record<string, unknown> | undefined)?.[pk]);
    if (isNumericArray1D(arr)) {
      items.push({ id: `exp.param.${pk}`, label: `param: ${pk}`, kind: "array1d", values: arr, provenanceSource: prov });
    }
  }
  for (const ok of outKeys) {
    const arr = cases.map((c) => {
      const v = (c.outputs as Record<string, unknown> | undefined)?.[ok];
      if (v && typeof v === "object" && "value" in (v as Record<string, unknown>)) {
        return (v as Record<string, unknown>).value;
      }
      return v;
    });
    if (isNumericArray1D(arr)) {
      items.push({ id: `exp.out.${ok}`, label: `output: ${ok}`, kind: "array1d", values: arr, provenanceSource: prov });
    }
  }
  return items;
}

function ThreeSceneContent({
  mode,
  points3D,
  surfaceMatrix,
  vectors3D,
  xLabel,
  yLabel,
  zLabel,
  controlsRef,
  theme,
}: {
  mode: "3d_scatter" | "3d_surface" | "3d_vectors";
  points3D: Array<[number, number, number]>;
  surfaceMatrix: number[][] | null;
  vectors3D: Array<[number, number, number]>;
  xLabel: string;
  yLabel: string;
  zLabel: string;
  controlsRef: React.RefObject<OrbitControlsImpl | null>;
  theme: "dark" | "light";
}) {
  // Normalize coordinates into [-4, 4] box for visual inspection while preserving real values in labels
  const normalizedPoints = useMemo(() => {
    if (points3D.length === 0) return [];
    const xs = points3D.map((p) => p[0]);
    const ys = points3D.map((p) => p[1]);
    const zs = points3D.map((p) => p[2]);
    const norm = (v: number, arr: number[]) => {
      const min = Math.min(...arr);
      const max = Math.max(...arr);
      if (max - min === 0) return 0;
      return ((v - min) / (max - min)) * 6 - 3;
    };
    return points3D.map((p) => [norm(p[0], xs), norm(p[2], zs), norm(p[1], ys)] as [number, number, number]);
  }, [points3D]);

  const surfaceVertices = useMemo(() => {
    if (!surfaceMatrix || surfaceMatrix.length < 2) return [];
    const flat = surfaceMatrix.flat();
    const min = Math.min(...flat);
    const max = Math.max(...flat);
    const span = max - min || 1;
    const rows = surfaceMatrix.length;
    const cols = surfaceMatrix[0].length;
    const pts: Array<{ pos: [number, number, number]; ratio: number }> = [];
    for (let r = 0; r < rows; r++) {
      for (let c = 0; c < cols; c++) {
        const x = (c / (cols - 1)) * 6 - 3;
        const z = (r / (rows - 1)) * 6 - 3;
        const ratio = (surfaceMatrix[r][c] - min) / span;
        const y = ratio * 4 - 2;
        pts.push({ pos: [x, y, z], ratio });
      }
    }
    return pts;
  }, [surfaceMatrix]);

  const textColor = theme === "dark" ? "#cbd5e1" : "#1e293b";

  return (
    <>
      <ambientLight intensity={0.7} />
      <directionalLight position={[8, 12, 8]} intensity={0.9} />
      <Grid args={[10, 10]} cellSize={1} sectionSize={5} fadeDistance={25} />
      <axesHelper args={[4]} />
      <Text position={[4.3, 0, 0]} fontSize={0.28} color={textColor}>
        {xLabel}
      </Text>
      <Text position={[0, 4.3, 0]} fontSize={0.28} color={textColor}>
        {zLabel}
      </Text>
      <Text position={[0, 0, 4.3]} fontSize={0.28} color={textColor}>
        {yLabel}
      </Text>

      {mode === "3d_scatter" &&
        normalizedPoints.map((pos, idx) => (
          <mesh key={idx} position={pos}>
            <sphereGeometry args={[0.14, 16, 16]} />
            <meshStandardMaterial color="#38bdf8" />
          </mesh>
        ))}

      {mode === "3d_surface" &&
        surfaceVertices.map((pt, idx) => {
          const r = Math.round(56 + pt.ratio * 190);
          const g = Math.round(189 - pt.ratio * 90);
          const b = Math.round(248 - pt.ratio * 180);
          return (
            <mesh key={idx} position={pt.pos}>
              <boxGeometry args={[0.25, 0.25, 0.25]} />
              <meshStandardMaterial color={`rgb(${r},${g},${b})`} />
            </mesh>
          );
        })}

      {mode === "3d_vectors" &&
        vectors3D.map((vec, idx) => {
          const mag = Math.hypot(vec[0], vec[1], vec[2]) || 1;
          const scale = Math.min(3.5, Math.max(0.4, mag)) / mag;
          const end: [number, number, number] = [vec[0] * scale, vec[2] * scale, vec[1] * scale];
          const origin: [number, number, number] = [(idx % 5) - 2, 0, Math.floor(idx / 5) - 2];
          return (
            <group key={idx} position={origin}>
              <mesh position={[end[0] / 2, end[1] / 2, end[2] / 2]}>
                <sphereGeometry args={[0.1, 12, 12]} />
                <meshStandardMaterial color="#f59e0b" />
              </mesh>
              <mesh position={end}>
                <coneGeometry args={[0.12, 0.3, 12]} />
                <meshStandardMaterial color="#34d399" />
              </mesh>
            </group>
          );
        })}

      <OrbitControls ref={controlsRef as React.RefObject<OrbitControlsImpl>} makeDefault />
    </>
  );
}

export const VisualizationWorkspace: React.FC<VisualizationWorkspaceProps> = ({
  runDetail,
  baselineRunDetail,
  experimentResult,
  theme,
  reducedMotion,
}) => {
  const plotlyRef = useRef<HTMLDivElement | null>(null);
  const controlsRef = useRef<OrbitControlsImpl | null>(null);

  const seriesList = useMemo(() => {
    return [
      ...extractSeriesFromRun(runDetail, ""),
      ...extractSeriesFromExperiment(experimentResult),
    ];
  }, [runDetail, experimentResult]);

  const baselineScalars = useMemo(() => {
    return extractSeriesFromRun(baselineRunDetail, "baseline:").filter((s) => s.kind === "scalar");
  }, [baselineRunDetail]);

  const arraySeries = useMemo(() => seriesList.filter((s) => s.kind === "array1d"), [seriesList]);
  const scalarSeries = useMemo(() => seriesList.filter((s) => s.kind === "scalar"), [seriesList]);
  const matrixSeries = useMemo(() => seriesList.filter((s) => s.kind === "matrix2d"), [seriesList]);
  const vectorSeries = useMemo(() => seriesList.filter((s) => s.kind === "vectors3d"), [seriesList]);

  const [plotMode, setPlotMode] = useState<PlotMode>("bar");
  const [xSeriesId, setXSeriesId] = useState<string>("");
  const [ySeriesId, setYSeriesId] = useState<string>("");
  const [zSeriesId, setZSeriesId] = useState<string>("");
  const [matrixId, setMatrixId] = useState<string>("");
  const [contourThreshold, setContourThreshold] = useState<number>(10);
  const [xScale, setXScale] = useState<"linear" | "log">("linear");
  const [yScale, setYScale] = useState<"linear" | "log">("linear");
  const [colorscale, setColorscale] = useState<"Viridis" | "Cividis" | "Plasma" | "RdBu">("Viridis");
  const [hoverPrecision, setHoverPrecision] = useState<number>(6);

  // Auto-select sensible defaults when data arrives
  useEffect(() => {
    if (arraySeries.length >= 2 && !xSeriesId && !ySeriesId) {
      setXSeriesId(arraySeries[0].id);
      setYSeriesId(arraySeries[1].id);
      setPlotMode("line");
    } else if (arraySeries.length === 1 && !ySeriesId) {
      setYSeriesId(arraySeries[0].id);
      setPlotMode("line");
    } else if (scalarSeries.length > 0 && arraySeries.length === 0) {
      setPlotMode("bar");
    }
    if (arraySeries.length >= 3 && !zSeriesId) {
      setZSeriesId(arraySeries[2].id);
    }
    if (matrixSeries.length > 0 && !matrixId) {
      setMatrixId(matrixSeries[0].id);
    }
  }, [arraySeries, scalarSeries, matrixSeries, xSeriesId, ySeriesId, zSeriesId, matrixId]);

  const is3D = plotMode === "3d_scatter" || plotMode === "3d_surface" || plotMode === "3d_vectors";

  // Render Plotly 2D charts
  useEffect(() => {
    if (is3D || !plotlyRef.current) return;
    const el = plotlyRef.current;

    const bg = theme === "dark" ? "#0f172a" : "#ffffff";
    const fg = theme === "dark" ? "#e2e8f0" : "#0f172a";
    const grid = theme === "dark" ? "#1e293b" : "#e2e8f0";

    const xItem = arraySeries.find((s) => s.id === xSeriesId);
    const yItem = arraySeries.find((s) => s.id === ySeriesId) ?? arraySeries[0];
    const mItem = matrixSeries.find((s) => s.id === matrixId) ?? matrixSeries[0];

    let traces: Array<Record<string, unknown>> = [];
    let title = "Scientific Visualization";
    let xTitle = xItem ? `${xItem.label}${xItem.unit ? ` (${xItem.unit})` : ""}` : "Index / Quantity";
    let yTitle = yItem ? `${yItem.label}${yItem.unit ? ` (${yItem.unit})` : ""}` : "Value";

    if (plotMode === "bar" && (scalarSeries.length > 0 || !yItem)) {
      traces = [
        {
          type: "bar",
          x: scalarSeries.map((s) => (s.unit ? `${s.label} (${s.unit})` : s.label)),
          y: scalarSeries.map((s) => s.values as number),
          marker: { color: "#38bdf8" },
        },
      ];
      title = "Run Scalar Outputs";
      xTitle = "Output Quantity";
      yTitle = "Measured / Computed Value";
    } else if (plotMode === "comparison") {
      const currentMap = new Map(scalarSeries.map((s) => [s.label, s]));
      const sharedLabels = baselineScalars
        .map((b) => b.label.replace(/^baseline:/, ""))
        .filter((lbl) => currentMap.has(lbl));
      traces = [
        {
          type: "bar",
          name: `Baseline (${baselineRunDetail?.run_id ?? "none"})`,
          x: sharedLabels,
          y: sharedLabels.map(
            (lbl) => (baselineScalars.find((b) => b.label === lbl)?.values as number) ?? 0
          ),
          marker: { color: "#64748b" },
        },
        {
          type: "bar",
          name: `Current (${runDetail?.run_id ?? "none"})`,
          x: sharedLabels,
          y: sharedLabels.map((lbl) => (currentMap.get(lbl)?.values as number) ?? 0),
          marker: { color: "#38bdf8" },
        },
      ];
      title = "Baseline vs Current Run Comparison";
      xTitle = "Output Quantity";
      yTitle = "Value";
    } else if ((plotMode === "heatmap" || plotMode === "contour") && mItem) {
      const z = mItem.values as number[][];
      traces = [
        plotMode === "contour"
          ? { type: "contour", z, ncontours: contourThreshold, colorscale }
          : { type: "heatmap", z, colorscale },
      ];
      title = `${mItem.label} (${plotMode})`;
      xTitle = "Column Index";
      yTitle = "Row Index";
    } else if (plotMode === "histogram" && yItem) {
      traces = [
        {
          type: "histogram",
          x: yItem.values as number[],
          marker: { color: "#34d399" },
        },
      ];
      title = `Distribution: ${yItem.label}`;
      xTitle = yTitle;
      yTitle = "Count";
    } else if (yItem) {
      const yVals = yItem.values as number[];
      const xVals =
        xItem && (xItem.values as number[]).length === yVals.length
          ? (xItem.values as number[])
          : yVals.map((_, i) => i);
      if (!xItem) xTitle = "Sample Index";
      traces = [
        {
          type: "scatter",
          mode: plotMode === "scatter" ? "markers" : "lines+markers",
          x: xVals,
          y: yVals,
          line: { color: "#38bdf8", width: 2 },
          marker: { color: "#38bdf8", size: 6 },
        },
      ];
      title = `${yItem.label} vs ${xTitle}`;
    }

    const layout: Record<string, unknown> = {
      title: { text: title, font: { color: fg, size: 14 } },
      paper_bgcolor: bg,
      plot_bgcolor: bg,
      font: { color: fg, size: 12 },
      xaxis: {
        title: { text: xTitle },
        type: plotMode === "bar" || plotMode === "comparison" ? undefined : xScale,
        hoverformat: `.${hoverPrecision}g`,
        gridcolor: grid,
        zerolinecolor: grid,
      },
      yaxis: {
        title: { text: yTitle },
        type: yScale,
        hoverformat: `.${hoverPrecision}g`,
        gridcolor: grid,
        zerolinecolor: grid,
      },
      hovermode: "closest",
      showlegend: traces.length > 1,
      margin: { t: 48, r: 24, b: 56, l: 64 },
      barmode: plotMode === "comparison" ? "group" : undefined,
      transition: reducedMotion ? undefined : { duration: 150 },
    };

    Plotly.newPlot(el, traces, layout, { responsive: true, displaylogo: false });

    const observer =
      typeof ResizeObserver !== "undefined"
        ? new ResizeObserver(() => {
            Plotly.Plots?.resize(el);
          })
        : null;
    observer?.observe(el);

    return () => {
      observer?.disconnect();
      Plotly.purge(el);
    };
  }, [
    is3D,
    plotMode,
    xSeriesId,
    ySeriesId,
    matrixId,
    contourThreshold,
    xScale,
    yScale,
    colorscale,
    hoverPrecision,
    arraySeries,
    scalarSeries,
    matrixSeries,
    baselineScalars,
    baselineRunDetail,
    runDetail,
    theme,
    reducedMotion,
  ]);

  const points3D = useMemo((): Array<[number, number, number]> => {
    const xs = arraySeries.find((s) => s.id === xSeriesId)?.values as number[] | undefined;
    const ys = arraySeries.find((s) => s.id === ySeriesId)?.values as number[] | undefined;
    const zs = arraySeries.find((s) => s.id === zSeriesId)?.values as number[] | undefined;
    if (!xs || !ys || !zs) return [];
    const n = Math.min(xs.length, ys.length, zs.length);
    return Array.from({ length: n }, (_, i) => [xs[i], ys[i], zs[i]]);
  }, [arraySeries, xSeriesId, ySeriesId, zSeriesId]);

  const activeMatrix = (matrixSeries.find((s) => s.id === matrixId) ?? matrixSeries[0])?.values as
    | number[][]
    | undefined;

  const activeVectors = (vectorSeries[0]?.values as Array<[number, number, number]> | undefined) ?? [];

  const handleExportPng = () => {
    if (plotlyRef.current && !is3D) {
      Plotly.downloadImage(plotlyRef.current, {
        format: "png",
        width: 1200,
        height: 750,
        filename: `ewe-${plotMode}-${runDetail?.run_id ?? "plot"}`,
      });
    }
  };

  return (
    <div className="flex h-full flex-col gap-3 p-4 overflow-auto">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800 bg-slate-900/70 p-3">
        <div>
          <h2 className="text-sm font-semibold text-slate-100">Scientific Visualization Studio</h2>
          <p className="text-xs text-slate-400">
            Plots reflect actual engine outputs and experiment cases only — no fabricated solver fields.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          {is3D && (
            <button
              onClick={() => controlsRef.current?.reset()}
              className="rounded border border-slate-700 bg-slate-800 px-2.5 py-1 text-slate-200 hover:bg-slate-700"
            >
              Reset 3D Camera
            </button>
          )}
          {!is3D && seriesList.length > 0 && (
            <button
              onClick={handleExportPng}
              className="rounded border border-sky-700 bg-sky-900/40 px-2.5 py-1 text-sky-200 hover:bg-sky-800/50"
            >
              Export PNG
            </button>
          )}
        </div>
      </div>

      {seriesList.length === 0 ? (
        <div className="flex flex-1 flex-col items-center justify-center rounded-lg border border-dashed border-slate-800 bg-slate-900/40 p-8 text-center">
          <p className="text-sm font-medium text-slate-300">No plottable run or experiment data loaded yet.</p>
          <p className="mt-1 max-w-md text-xs text-slate-500">
            Execute a workflow in the Visual Designer or run a parameter sweep in Computational Experiments, then return here to inspect 2D and 3D visualizations with full unit and provenance labels.
          </p>
        </div>
      ) : (
        <>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
            <div className="rounded border border-slate-800 bg-slate-900/60 p-2.5">
              <label className="block text-[11px] uppercase tracking-wider text-slate-400">
                Visualization Type
              </label>
              <select
                value={plotMode}
                onChange={(e) => setPlotMode(e.target.value as PlotMode)}
                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-slate-100"
              >
                <option value="bar" disabled={scalarSeries.length === 0}>
                  2D Bar (Scalar Outputs)
                </option>
                <option value="line" disabled={arraySeries.length === 0}>
                  2D Line / Response Curve
                </option>
                <option value="scatter" disabled={arraySeries.length === 0}>
                  2D Scatter
                </option>
                <option value="histogram" disabled={arraySeries.length === 0}>
                  2D Histogram
                </option>
                <option value="heatmap" disabled={matrixSeries.length === 0}>
                  2D Matrix Heatmap
                </option>
                <option value="contour" disabled={matrixSeries.length === 0}>
                  2D Contour (Gridded Matrix)
                </option>
                <option value="comparison" disabled={!baselineRunDetail || scalarSeries.length === 0}>
                  2D Baseline vs Current
                </option>
                <option value="3d_scatter" disabled={arraySeries.length < 3}>
                  3D Scatter (Three.js)
                </option>
                <option value="3d_surface" disabled={matrixSeries.length === 0}>
                  3D Surface (Three.js)
                </option>
                <option value="3d_vectors" disabled={vectorSeries.length === 0}>
                  3D Vector Glyphs (Three.js)
                </option>
              </select>
            </div>

            {!is3D && (
              <div className="rounded border border-slate-800 bg-slate-900/60 p-2.5 space-y-1.5">
                <label className="block text-[11px] uppercase tracking-wider text-slate-400">
                  Axes, Precision & Colorscale
                </label>
                <div className="flex flex-wrap gap-1.5 text-xs">
                  <select
                    aria-label="X Axis Scale"
                    value={xScale}
                    onChange={(e) => setXScale(e.target.value as "linear" | "log")}
                    className="rounded border border-slate-700 bg-slate-950 px-1.5 py-1 text-slate-100"
                  >
                    <option value="linear">X: Linear</option>
                    <option value="log">X: Log10</option>
                  </select>
                  <select
                    aria-label="Y Axis Scale"
                    value={yScale}
                    onChange={(e) => setYScale(e.target.value as "linear" | "log")}
                    className="rounded border border-slate-700 bg-slate-950 px-1.5 py-1 text-slate-100"
                  >
                    <option value="linear">Y: Linear</option>
                    <option value="log">Y: Log10</option>
                  </select>
                  <select
                    aria-label="Hover Precision"
                    value={hoverPrecision}
                    onChange={(e) => setHoverPrecision(Number(e.target.value))}
                    className="rounded border border-slate-700 bg-slate-950 px-1.5 py-1 text-slate-100"
                  >
                    {[3, 4, 6, 8, 10].map((p) => (
                      <option key={p} value={p}>
                        {p} sig figs
                      </option>
                    ))}
                  </select>
                  {(plotMode === "heatmap" || plotMode === "contour") && (
                    <select
                      aria-label="Colorscale"
                      value={colorscale}
                      onChange={(e) =>
                        setColorscale(e.target.value as "Viridis" | "Cividis" | "Plasma" | "RdBu")
                      }
                      className="rounded border border-slate-700 bg-slate-950 px-1.5 py-1 text-slate-100"
                    >
                      <option value="Viridis">Viridis</option>
                      <option value="Cividis">Cividis</option>
                      <option value="Plasma">Plasma</option>
                      <option value="RdBu">RdBu</option>
                    </select>
                  )}
                </div>
              </div>
            )}

            {arraySeries.length > 0 && (
              <>
                <div className="rounded border border-slate-800 bg-slate-900/60 p-2.5">
                  <label className="block text-[11px] uppercase tracking-wider text-slate-400">
                    X Axis Series
                  </label>
                  <select
                    value={xSeriesId}
                    onChange={(e) => setXSeriesId(e.target.value)}
                    className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-slate-100"
                  >
                    <option value="">Sample Index</option>
                    {arraySeries.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.label} {s.unit ? `[${s.unit}]` : ""}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="rounded border border-slate-800 bg-slate-900/60 p-2.5">
                  <label className="block text-[11px] uppercase tracking-wider text-slate-400">
                    Y Axis Series
                  </label>
                  <select
                    value={ySeriesId}
                    onChange={(e) => setYSeriesId(e.target.value)}
                    className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-slate-100"
                  >
                    {arraySeries.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.label} {s.unit ? `[${s.unit}]` : ""}
                      </option>
                    ))}
                  </select>
                </div>
              </>
            )}

            {plotMode === "3d_scatter" && arraySeries.length >= 3 && (
              <div className="rounded border border-slate-800 bg-slate-900/60 p-2.5">
                <label className="block text-[11px] uppercase tracking-wider text-slate-400">
                  Z Axis Series
                </label>
                <select
                  value={zSeriesId}
                  onChange={(e) => setZSeriesId(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-slate-100"
                >
                  {arraySeries.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.label} {s.unit ? `[${s.unit}]` : ""}
                    </option>
                  ))}
                </select>
              </div>
            )}

            {plotMode === "contour" && matrixSeries.length > 0 && (
              <div className="rounded border border-slate-800 bg-slate-900/60 p-2.5">
                <label className="block text-[11px] uppercase tracking-wider text-slate-400">
                  Contour Levels ({contourThreshold})
                </label>
                <input
                  type="range"
                  min={4}
                  max={25}
                  value={contourThreshold}
                  onChange={(e) => setContourThreshold(Number(e.target.value))}
                  className="mt-2 w-full"
                />
              </div>
            )}
          </div>

          <div className="relative min-h-[420px] flex-1 rounded-lg border border-slate-800 bg-slate-950 p-2">
            {!is3D ? (
              <div ref={plotlyRef} className="h-[420px] w-full" data-testid="plotly-container" />
            ) : (
              <div className="h-[420px] w-full" data-testid="three-container">
                <Canvas camera={{ position: [7, 6, 7], fov: 45 }}>
                  <ThreeSceneContent
                    mode={plotMode as "3d_scatter" | "3d_surface" | "3d_vectors"}
                    points3D={points3D}
                    surfaceMatrix={activeMatrix ?? null}
                    vectors3D={activeVectors}
                    xLabel={arraySeries.find((s) => s.id === xSeriesId)?.label ?? "X"}
                    yLabel={arraySeries.find((s) => s.id === ySeriesId)?.label ?? "Y"}
                    zLabel={arraySeries.find((s) => s.id === zSeriesId)?.label ?? "Z"}
                    controlsRef={controlsRef}
                    theme={theme}
                  />
                </Canvas>
              </div>
            )}
          </div>

          <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3 text-xs text-slate-300">
            <div className="font-semibold text-slate-200">Data Provenance & Units</div>
            <div className="mt-1 grid grid-cols-1 gap-1 md:grid-cols-2">
              {seriesList.slice(0, 8).map((s) => (
                <div key={s.id} className="flex items-center justify-between rounded bg-slate-950/70 px-2 py-1">
                  <span className="truncate font-mono text-[11px] text-sky-300">
                    {s.label}
                    {s.unit ? ` (${s.unit})` : ""}
                  </span>
                  <span className="ml-2 truncate text-[11px] text-slate-400">{s.provenanceSource}</span>
                </div>
              ))}
            </div>
          </div>
        </>
      )}
    </div>
  );
};
