import React, { useState } from "react";
import type { EweApiClient } from "../api/client";

interface SettingsWorkspaceProps {
  api: EweApiClient;
  workspaceStatus: Record<string, unknown> | null;
  systemInfo: Record<string, unknown> | null;
  theme: "dark" | "light";
  reducedMotion: boolean;
  onThemeChange: (t: "dark" | "light") => void;
  onReducedMotionChange: (rm: boolean) => void;
  onWorkspaceChanged: () => Promise<void>;
}

export const SettingsWorkspace: React.FC<SettingsWorkspaceProps> = ({
  api,
  workspaceStatus,
  systemInfo,
  theme,
  reducedMotion,
  onThemeChange,
  onReducedMotionChange,
  onWorkspaceChanged,
}) => {
  const [wsPath, setWsPath] = useState("");
  const [wsMode, setWsMode] = useState<"read_write" | "read_only">("read_write");
  const [tokenInput, setTokenInput] = useState("");
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [verifyOutput, setVerifyOutput] = useState<Record<string, unknown> | null>(null);

  const handleOpenWorkspace = async () => {
    if (!wsPath.trim()) return;
    setStatusMessage(null);
    try {
      await api.openWorkspace(wsPath.trim(), wsMode);
      await onWorkspaceChanged();
      setStatusMessage(`Opened workspace at ${wsPath.trim()} (${wsMode}).`);
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "Failed to open workspace");
    }
  };

  const handleInitWorkspace = async () => {
    if (!wsPath.trim()) return;
    setStatusMessage(null);
    try {
      await api.initWorkspace(wsPath.trim());
      await onWorkspaceChanged();
      setStatusMessage(`Initialized new workspace at ${wsPath.trim()}.`);
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "Failed to initialize workspace");
    }
  };

  const handleVerifyWorkspace = async () => {
    try {
      const res = await api.verifyWorkspace();
      setVerifyOutput(res);
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "Verification failed");
    }
  };

  const handleClearCache = async () => {
    try {
      const res = await api.clearCache();
      setStatusMessage(`Cleared ${res.cleared_entries ?? 0} in-memory cache entries.`);
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "Failed to clear cache");
    }
  };

  const handleSaveToken = async () => {
    if (!tokenInput.trim()) return;
    setStatusMessage(null);
    try {
      await api.authenticateSession(tokenInput.trim());
      setTokenInput("");
      await onWorkspaceChanged();
      setStatusMessage("Session authenticated with HttpOnly cookie.");
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "Authentication failed");
    }
  };

  const handleLogout = async () => {
    try {
      await api.logoutSession();
      await onWorkspaceChanged();
      setStatusMessage("Session signed out.");
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "Sign out failed");
    }
  };

  return (
    <div className="flex h-full flex-col gap-4 overflow-auto p-4">
      <div className="rounded-lg border border-slate-800 bg-slate-900/70 p-3">
        <h2 className="text-sm font-semibold text-slate-100">Workspace, Security & Accessibility Settings</h2>
        <p className="text-xs text-slate-400">
          Explicit local workspace management (never initialized implicitly), cache controls, and workstation preferences.
        </p>
      </div>

      {statusMessage && (
        <div className="rounded border border-sky-700/60 bg-sky-950/40 p-2.5 text-xs text-sky-200">
          {statusMessage}
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3 space-y-3">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
            Local Workspace
          </h3>
          <div className="rounded bg-slate-950 p-2 text-xs text-slate-300">
            <div>Status: {workspaceStatus?.open ? "OPEN" : "None (In-memory only)"}</div>
            {Boolean(workspaceStatus?.path) && (
              <div className="mt-1 font-mono text-[11px] text-sky-300">{String(workspaceStatus?.path)}</div>
            )}
          </div>
          <input
            type="text"
            value={wsPath}
            onChange={(e) => setWsPath(e.target.value)}
            placeholder="Local workspace directory path..."
            className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100"
          />
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <select
              value={wsMode}
              onChange={(e) => setWsMode(e.target.value as "read_write" | "read_only")}
              className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-100"
            >
              <option value="read_write">Read / Write</option>
              <option value="read_only">Read Only</option>
            </select>
            <button
              onClick={() => void handleOpenWorkspace()}
              className="rounded border border-sky-700 bg-sky-900/40 px-2.5 py-1 text-sky-200 hover:bg-sky-800/50"
            >
              Open Existing
            </button>
            <button
              onClick={() => void handleInitWorkspace()}
              className="rounded border border-emerald-700 bg-emerald-900/40 px-2.5 py-1 text-emerald-200 hover:bg-emerald-800/50"
            >
              Initialize New
            </button>
            <button
              onClick={() => void handleVerifyWorkspace()}
              disabled={!workspaceStatus?.open}
              className="rounded border border-slate-700 bg-slate-800 px-2.5 py-1 text-slate-200 hover:bg-slate-700 disabled:opacity-50"
            >
              Verify Integrity
            </button>
          </div>
          {verifyOutput && (
            <pre className="max-h-40 overflow-auto rounded bg-slate-950 p-2 font-mono text-[11px] text-slate-200">
              {JSON.stringify(verifyOutput, null, 2)}
            </pre>
          )}
        </div>

        <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3 space-y-3">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
            Session Auth, Cache & Preferences
          </h3>
          <div>
            <label className="block text-[11px] text-slate-400">
              API Session Token (exchanged for HttpOnly session cookie; never stored in browser storage)
            </label>
            <div className="mt-1 flex gap-2">
              <input
                type="password"
                value={tokenInput}
                onChange={(e) => setTokenInput(e.target.value)}
                placeholder="Paste session token..."
                className="flex-1 rounded border border-slate-700 bg-slate-950 px-2.5 py-1 text-xs text-slate-100"
              />
              <button
                onClick={() => void handleSaveToken()}
                className="rounded border border-slate-700 bg-slate-800 px-2.5 py-1 text-xs text-slate-200 hover:bg-slate-700"
              >
                Apply
              </button>
              <button
                onClick={() => void handleLogout()}
                className="rounded border border-rose-800 bg-rose-950/40 px-2.5 py-1 text-xs text-rose-200 hover:bg-rose-900/40"
              >
                Sign Out
              </button>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-4 text-xs">
            <label className="flex items-center gap-2 text-slate-200">
              <span>Theme:</span>
              <select
                value={theme}
                onChange={(e) => onThemeChange(e.target.value as "dark" | "light")}
                className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-100"
              >
                <option value="dark">Dark Workstation</option>
                <option value="light">Light High-Contrast</option>
              </select>
            </label>
            <label className="flex items-center gap-2 text-slate-200">
              <input
                type="checkbox"
                checked={reducedMotion}
                onChange={(e) => onReducedMotionChange(e.target.checked)}
              />
              <span>Reduced Motion</span>
            </label>
          </div>

          <div>
            <button
              onClick={() => void handleClearCache()}
              className="rounded border border-amber-700 bg-amber-900/30 px-3 py-1.5 text-xs text-amber-200 hover:bg-amber-800/40"
            >
              Clear In-Memory Result Cache
            </button>
          </div>

          <div className="rounded bg-slate-950 p-2.5">
            <div className="mb-1 text-[11px] font-semibold uppercase text-slate-400">Runtime Diagnostics</div>
            <pre className="max-h-36 overflow-auto font-mono text-[11px] text-slate-300">
              {systemInfo ? JSON.stringify(systemInfo, null, 2) : "Loading diagnostics..."}
            </pre>
          </div>
        </div>
      </div>
    </div>
  );
};
