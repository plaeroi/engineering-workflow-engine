import type {
  Diagnostic,
  ExecutionEvent,
  OperationCatalogItem,
  RunDetail,
  WorkflowDefinition,
} from "../types/ewe";

export function resolveInitialToken(): string {
  return "";
}

export class EweApiClient {
  private token: string;

  constructor(token = "") {
    this.token = token;
  }

  setToken(token: string): void {
    this.token = token;
  }

  getToken(): string {
    return this.token;
  }

  private async request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const headers = new Headers(init.headers);
    if (this.token) {
      headers.set("X-EWE-Token", this.token);
    }
    if (init.body && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    const resp = await fetch(path, { ...init, headers, credentials: "same-origin" });
    if (!resp.ok) {
      let msg = `HTTP ${resp.status}`;
      try {
        const errBody = (await resp.json()) as { message?: string; detail?: string };
        msg = errBody.message || errBody.detail || msg;
      } catch {
        // ignore parse failure
      }
      throw new Error(msg);
    }
    return (await resp.json()) as T;
  }

  health(): Promise<{ status: string; version: string }> {
    return this.request("/api/health");
  }

  authStatus(): Promise<{ authenticated: boolean }> {
    return this.request("/api/auth/status");
  }

  async authenticateSession(token: string): Promise<{ authenticated: boolean }> {
    const res = await this.request<{ authenticated: boolean }>("/api/auth/session", {
      method: "POST",
      body: JSON.stringify({ token }),
    });
    this.token = "";
    return res;
  }

  logoutSession(): Promise<{ authenticated: boolean }> {
    this.token = "";
    return this.request("/api/auth/logout", { method: "POST" });
  }

  info(): Promise<Record<string, unknown>> {
    return this.request("/api/info");
  }

  listOperations(query?: string, prefix?: string): Promise<{
    operation_count: number;
    operations: OperationCatalogItem[];
  }> {
    const params = new URLSearchParams();
    if (query) params.set("query", query);
    if (prefix) params.set("prefix", prefix);
    const qs = params.toString();
    return this.request(`/api/operations${qs ? `?${qs}` : ""}`);
  }

  executeOperation(
    operationId: string,
    payload: { version: string; inputs: Record<string, unknown>; config: Record<string, unknown> },
  ): Promise<{
    state: string;
    outputs: Record<string, unknown>;
    diagnostics: Diagnostic[];
    duration_seconds: number;
    provenance: Record<string, unknown>;
  }> {
    return this.request(`/api/operations/${encodeURIComponent(operationId)}/execute`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  listExamples(): Promise<{
    examples: Array<{ filename: string; workflow: WorkflowDefinition }>;
  }> {
    return this.request("/api/workflows/examples");
  }

  validateWorkflow(workflow: WorkflowDefinition): Promise<{
    valid: boolean;
    topological_order: string[];
    execution_groups: string[][];
    diagnostics: Diagnostic[];
  }> {
    return this.request("/api/workflows/validate", {
      method: "POST",
      body: JSON.stringify({ workflow }),
    });
  }

  diffWorkflows(
    baseline: WorkflowDefinition,
    modified: WorkflowDefinition,
  ): Promise<Record<string, unknown>> {
    return this.request("/api/workflows/diff", {
      method: "POST",
      body: JSON.stringify({ baseline, modified }),
    });
  }

  compareResults(
    baselineOutputs: Record<string, unknown>,
    modifiedOutputs: Record<string, unknown>,
  ): Promise<Record<string, unknown>> {
    return this.request("/api/results/compare", {
      method: "POST",
      body: JSON.stringify({
        baseline_outputs: baselineOutputs,
        modified_outputs: modifiedOutputs,
      }),
    });
  }

  launchRun(
    workflow: WorkflowDefinition,
    inputs: Record<string, unknown> = {},
    policy: Record<string, unknown> = {},
  ): Promise<{ tracking_id: string; state: string }> {
    return this.request("/api/runs", {
      method: "POST",
      body: JSON.stringify({ workflow, inputs, policy }),
    });
  }

  listRuns(limit = 50): Promise<{ runs: Array<Record<string, unknown>> }> {
    return this.request(`/api/runs?limit=${limit}`);
  }

  getRun(runId: string): Promise<RunDetail> {
    return this.request(`/api/runs/${encodeURIComponent(runId)}`);
  }

  cancelRun(runId: string): Promise<{ run_id: string; cancellation_requested: boolean }> {
    return this.request(`/api/runs/${encodeURIComponent(runId)}/cancel`, { method: "POST" });
  }

  streamRunEvents(
    runId: string,
    onEvent: (evt: ExecutionEvent) => void,
    onEnd: () => void,
    afterSequence = 0,
  ): () => void {
    const qs = new URLSearchParams({
      after_sequence: String(afterSequence),
    });
    const es = new EventSource(`/api/runs/${encodeURIComponent(runId)}/events/stream?${qs}`, {
      withCredentials: true,
    });
    es.addEventListener("ewe", (msg) => {
      try {
        onEvent(JSON.parse((msg as MessageEvent).data) as ExecutionEvent);
      } catch {
        // ignore malformed event
      }
    });
    es.addEventListener("end", () => {
      es.close();
      onEnd();
    });
    es.onerror = () => {
      // Allow browser EventSource reconnect on transient errors
    };
    return () => es.close();
  }

  runExperiment(
    experiment: Record<string, unknown>,
    policy: Record<string, unknown> = {},
  ): Promise<Record<string, unknown>> {
    return this.request("/api/experiments/run", {
      method: "POST",
      body: JSON.stringify({ experiment, policy }),
    });
  }

  validateExperiment(
    experiment: Record<string, unknown>,
    policy: Record<string, unknown> = {},
  ): Promise<{ valid: boolean; total_cases: number }> {
    return this.request("/api/experiments/validate", {
      method: "POST",
      body: JSON.stringify({ experiment, policy }),
    });
  }

  runSensitivity(
    study: Record<string, unknown>,
    policy: Record<string, unknown> = {},
  ): Promise<Record<string, unknown>> {
    return this.request("/api/experiments/sensitivity", {
      method: "POST",
      body: JSON.stringify({ study, policy }),
    });
  }

  listArtifacts(): Promise<{ artifacts: Array<Record<string, unknown>> }> {
    return this.request("/api/artifacts");
  }

  previewArtifact(artifactId: string): Promise<Record<string, unknown>> {
    return this.request(`/api/artifacts/${encodeURIComponent(artifactId)}/preview`);
  }

  verifyArtifact(artifactId: string): Promise<Record<string, unknown>> {
    return this.request(`/api/artifacts/${encodeURIComponent(artifactId)}/verify`, {
      method: "POST",
    });
  }

  getProvenance(runId: string): Promise<Record<string, unknown>> {
    return this.request(`/api/provenance/${encodeURIComponent(runId)}`);
  }

  getWorkspace(): Promise<Record<string, unknown>> {
    return this.request("/api/workspace");
  }

  openWorkspace(path: string, mode = "single_writer"): Promise<Record<string, unknown>> {
    return this.request("/api/workspace/open", {
      method: "POST",
      body: JSON.stringify({ path, mode }),
    });
  }

  initWorkspace(path: string, workspaceId?: string): Promise<Record<string, unknown>> {
    return this.request("/api/workspace/init", {
      method: "POST",
      body: JSON.stringify({ path, workspace_id: workspaceId }),
    });
  }

  verifyWorkspace(): Promise<Record<string, unknown>> {
    return this.request("/api/workspace/verify", { method: "POST" });
  }

  clearCache(): Promise<{ cleared_entries: number }> {
    return this.request("/api/cache/clear", { method: "POST" });
  }
}
