import React, { useEffect, useState } from "react";
import type { EweApiClient } from "../api/client";

interface ArtifactsWorkspaceProps {
  api: EweApiClient;
  workspaceOpen: boolean;
}

interface ArtifactRecord {
  artifact_id: string;
  category?: string;
  media_type?: string;
  content_digest?: string;
  byte_size?: number;
  created_at_utc?: string;
  producer_operation?: string;
  quantity_kind?: string | null;
  unit?: string | null;
  metadata?: Record<string, unknown>;
}

export const ArtifactsWorkspace: React.FC<ArtifactsWorkspaceProps> = ({ api, workspaceOpen }) => {
  const [artifacts, setArtifacts] = useState<ArtifactRecord[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [preview, setPreview] = useState<Record<string, unknown> | null>(null);
  const [verifyResult, setVerifyResult] = useState<Record<string, unknown> | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [filterText, setFilterText] = useState("");

  const refresh = async () => {
    if (!workspaceOpen) {
      setArtifacts([]);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await api.listArtifacts();
      const list = Array.isArray(res.artifacts) ? (res.artifacts as unknown as ArtifactRecord[]) : [];
      setArtifacts(list);
      if (list.length > 0 && !selectedId) {
        setSelectedId(list[0].artifact_id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load artifacts");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void refresh();
  }, [workspaceOpen]);

  useEffect(() => {
    if (!selectedId || !workspaceOpen) {
      setPreview(null);
      setVerifyResult(null);
      return;
    }
    let cancelled = false;
    (async () => {
      try {
        const res = await api.previewArtifact(selectedId);
        if (!cancelled) {
          setPreview(res);
          setVerifyResult(null);
        }
      } catch (err) {
        if (!cancelled) {
          setPreview({ error: err instanceof Error ? err.message : "Preview unavailable" });
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [selectedId, workspaceOpen]);

  const handleVerify = async () => {
    if (!selectedId) return;
    try {
      const res = await api.verifyArtifact(selectedId);
      setVerifyResult(res);
    } catch (err) {
      setVerifyResult({ valid: false, error: err instanceof Error ? err.message : "Verification failed" });
    }
  };

  const handleDownload = async () => {
    if (!selectedId) return;
    const token = api.getToken();
    const res = await fetch(`/api/artifacts/${encodeURIComponent(selectedId)}/download`, {
      headers: token ? { "X-EWE-Token": token } : undefined,
      credentials: "same-origin",
    });
    if (!res.ok) {
      setError(`Download failed: HTTP ${res.status}`);
      return;
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${selectedId}.dat`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const filtered = artifacts.filter(
    (a) =>
      !filterText ||
      a.artifact_id.toLowerCase().includes(filterText.toLowerCase()) ||
      (a.category ?? "").toLowerCase().includes(filterText.toLowerCase()) ||
      (a.content_digest ?? "").toLowerCase().includes(filterText.toLowerCase())
  );

  const selected = artifacts.find((a) => a.artifact_id === selectedId) ?? null;

  return (
    <div className="flex h-full flex-col gap-3 p-4 overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800 bg-slate-900/70 p-3">
        <div>
          <h2 className="text-sm font-semibold text-slate-100">Artifact & Dataset Explorer</h2>
          <p className="text-xs text-slate-400">
            Content-addressed SHA-256 storage with bounded previews and integrity verification.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <input
            type="text"
            value={filterText}
            onChange={(e) => setFilterText(e.target.value)}
            placeholder="Filter by ID, category, or SHA-256..."
            className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1 text-xs text-slate-100"
          />
          <button
            onClick={() => void refresh()}
            disabled={!workspaceOpen || loading}
            className="rounded border border-slate-700 bg-slate-800 px-3 py-1 text-xs text-slate-200 hover:bg-slate-700 disabled:opacity-50"
          >
            {loading ? "Loading..." : "Refresh"}
          </button>
        </div>
      </div>

      {!workspaceOpen ? (
        <div className="flex flex-1 flex-col items-center justify-center rounded-lg border border-dashed border-slate-800 bg-slate-900/40 p-8 text-center">
          <p className="text-sm font-medium text-slate-300">No persistent workspace is currently open.</p>
          <p className="mt-1 max-w-md text-xs text-slate-500">
            Open or initialize a local workspace in Settings to browse persisted SHA-256 artifacts, tabular datasets, and run manifests.
          </p>
        </div>
      ) : (
        <div className="grid flex-1 grid-cols-1 gap-3 overflow-hidden lg:grid-cols-12">
          <div className="flex flex-col overflow-auto rounded-lg border border-slate-800 bg-slate-900/60 p-2 lg:col-span-5">
            {error && <div className="mb-2 rounded bg-rose-950/60 p-2 text-xs text-rose-300">{error}</div>}
            {filtered.length === 0 ? (
              <div className="p-4 text-center text-xs text-slate-500">No artifacts found in this workspace.</div>
            ) : (
              <div className="flex flex-col gap-1.5">
                {filtered.map((a) => (
                  <button
                    key={a.artifact_id}
                    onClick={() => setSelectedId(a.artifact_id)}
                    className={`rounded border p-2 text-left transition ${
                      a.artifact_id === selectedId
                        ? "border-sky-500 bg-sky-950/40"
                        : "border-slate-800 bg-slate-950/60 hover:border-slate-700"
                    }`}
                  >
                    <div className="flex items-center justify-between text-xs font-medium text-slate-100">
                      <span className="truncate font-mono">{a.artifact_id}</span>
                      <span className="ml-2 rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-300">
                        {a.category ?? "artifact"}
                      </span>
                    </div>
                    <div className="mt-1 flex items-center justify-between text-[11px] text-slate-400">
                      <span className="truncate font-mono">
                        sha256:{(a.content_digest ?? "").slice(0, 14)}...
                      </span>
                      <span>{a.byte_size ?? 0} B</span>
                    </div>
                  </button>
                ))}
              </div>
            )}
          </div>

          <div className="flex flex-col gap-3 overflow-auto rounded-lg border border-slate-800 bg-slate-900/60 p-3 lg:col-span-7">
            {selected ? (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2">
                  <div>
                    <div className="font-mono text-xs font-semibold text-sky-300">{selected.artifact_id}</div>
                    <div className="text-[11px] text-slate-400">
                      {selected.media_type ?? "application/octet-stream"} · {selected.byte_size ?? 0} bytes
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => void handleVerify()}
                      className="rounded border border-emerald-700 bg-emerald-900/40 px-2.5 py-1 text-xs text-emerald-200 hover:bg-emerald-800/50"
                    >
                      Verify SHA-256
                    </button>
                    <button
                      onClick={() => void handleDownload()}
                      className="rounded border border-slate-700 bg-slate-800 px-2.5 py-1 text-xs text-slate-200 hover:bg-slate-700"
                    >
                      Download
                    </button>
                  </div>
                </div>

                {verifyResult && (
                  <div
                    className={`rounded border p-2 text-xs ${
                      verifyResult.valid
                        ? "border-emerald-700/60 bg-emerald-950/40 text-emerald-200"
                        : "border-rose-700/60 bg-rose-950/40 text-rose-200"
                    }`}
                  >
                    Integrity Check: {verifyResult.valid ? "PASS (SHA-256 verified)" : "FAIL"} —{" "}
                    <span className="font-mono text-[11px]">{JSON.stringify(verifyResult)}</span>
                  </div>
                )}

                <div className="grid grid-cols-2 gap-2 text-xs">
                  <div className="rounded bg-slate-950/70 p-2">
                    <div className="text-[10px] uppercase text-slate-500">Content Digest</div>
                    <div className="mt-0.5 break-all font-mono text-[11px] text-slate-200">
                      {selected.content_digest ?? "N/A"}
                    </div>
                  </div>
                  <div className="rounded bg-slate-950/70 p-2">
                    <div className="text-[10px] uppercase text-slate-500">Scientific Metadata</div>
                    <div className="mt-0.5 text-[11px] text-slate-200">
                      Unit: {selected.unit ?? "unspecified"} · Kind: {selected.quantity_kind ?? "unspecified"}
                    </div>
                  </div>
                </div>

                <div className="flex-1 overflow-auto rounded border border-slate-800 bg-slate-950 p-2.5">
                  <div className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                    Bounded Preview
                  </div>
                  <pre className="whitespace-pre-wrap break-words font-mono text-[11px] text-slate-200">
                    {preview ? JSON.stringify(preview, null, 2) : "Loading bounded preview..."}
                  </pre>
                </div>
              </>
            ) : (
              <div className="flex flex-1 items-center justify-center text-xs text-slate-500">
                Select an artifact from the catalog to inspect metadata and bounded content.
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
