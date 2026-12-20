"""Authoritative Studio state manager coordinating runs, events, cache, and workspaces."""

from __future__ import annotations

import json
import queue
import threading
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ewe.artifacts.codecs import decode_csv_dataset, decode_npy_array, decode_strict_json
from ewe.contracts.immutability import thaw_value
from ewe.diagnostics.models import ErrorCode
from ewe.exceptions import EweError
from ewe.models.workflow import WorkflowDefinition
from ewe.operations.builtin import create_default_registry
from ewe.runtime.cache.persistent import PersistentComputationCache
from ewe.runtime.cache.store import ComputationCache
from ewe.runtime.cancellation import CancellationToken
from ewe.runtime.engine import ExecutionResult, execute_plan
from ewe.runtime.events import ExecutionEvent
from ewe.runtime.experiments import (
    ExperimentDefinition,
    ExperimentResult,
    SensitivityStudySpec,
    run_experiment,
    run_local_sensitivity,
)
from ewe.runtime.policies import ExecutionPolicy
from ewe.runtime.states import WorkflowState
from ewe.sdk import WorkflowBuilder, WorkflowEngine
from ewe.storage.contracts import WorkspaceAccessMode
from ewe.storage.retention import storage_summary
from ewe.storage.run_persistence import RunPersistenceCoordinator
from ewe.storage.workspace import Workspace


@dataclass(slots=True)
class ManagedRun:
    """In-memory state for an active or recently completed Studio run."""

    run_id: str
    workflow_id: str
    state: str
    cancellation_token: CancellationToken
    events: list[dict[str, Any]] = field(default_factory=list)
    subscribers: list[queue.Queue[dict[str, Any] | None]] = field(default_factory=list)
    result: ExecutionResult | None = None
    error: str | None = None
    done: bool = False


class StudioStateManager:
    """Thread-safe coordinator binding FastAPI routes to the authoritative EWE core."""

    def __init__(
        self,
        *,
        workspace_path: str | Path | None = None,
        access_mode: WorkspaceAccessMode = WorkspaceAccessMode.SINGLE_WRITER,
    ) -> None:
        self._lock = threading.RLock()
        self._registry = create_default_registry()
        self._mem_cache = ComputationCache()
        self._workspace: Workspace | None = None
        if workspace_path is not None:
            self._workspace = Workspace.open(workspace_path, mode=access_mode)
        self._runs: dict[str, ManagedRun] = {}
        self._experiments: dict[str, ExperimentResult] = {}

    def close(self) -> None:
        with self._lock:
            if self._workspace is not None:
                self._workspace.close()
                self._workspace = None

    def engine(self) -> WorkflowEngine:
        with self._lock:
            return WorkflowEngine(
                registry=self._registry,
                cache=self._mem_cache
                if self._workspace is None
                else PersistentComputationCache(self._workspace),
                workspace=self._workspace,
            )

    @property
    def workspace(self) -> Workspace | None:
        with self._lock:
            return self._workspace

    def workspace_status(self) -> dict[str, Any]:
        with self._lock:
            if self._workspace is None:
                return {"open": False, "mode": None, "manifest": None, "storage": None}
            return {
                "open": True,
                "path": str(self._workspace.root),
                "mode": self._workspace.mode.value,
                "manifest": self._workspace.manifest.model_dump(mode="json"),
                "storage": storage_summary(self._workspace),
            }

    def open_workspace(self, path: str, mode: WorkspaceAccessMode) -> dict[str, Any]:
        with self._lock:
            if self._workspace is not None:
                self._workspace.close()
                self._workspace = None
            self._workspace = Workspace.open(path, mode=mode)
            return self.workspace_status()

    def init_workspace(self, path: str, workspace_id: str | None = None) -> dict[str, Any]:
        with self._lock:
            if self._workspace is not None:
                self._workspace.close()
                self._workspace = None
            self._workspace = Workspace.init(path, workspace_id=workspace_id)
            return self.workspace_status()

    def execute_single_operation(
        self,
        operation_id: str,
        *,
        version: str,
        inputs: dict[str, Any],
        config: dict[str, Any],
    ) -> dict[str, Any]:
        """Execute a single registered operation through the authoritative WorkflowEngine."""
        eng = self.engine()
        reg_op = eng.registry.get(operation_id, version)
        b = WorkflowBuilder(f"lab_{operation_id}", f"Lab: {operation_id}")
        b.add_node("op", operation_id, version=version, config=config)
        for port_name, val in inputs.items():
            b.bind_literal("op", port_name, val)
        for out_port in reg_op.spec.outputs:
            b.declare_output(out_port.name, "op", out_port.name)
        res = eng.run(b.build())
        return {
            "state": res.state.value,
            "outputs": res.outputs,
            "diagnostics": [d.model_dump(mode="json") for d in res.diagnostics],
            "duration_seconds": res.duration_seconds,
            "provenance": res.provenance.model_dump(mode="json"),
        }

    def launch_run(
        self,
        workflow: WorkflowDefinition,
        *,
        inputs: dict[str, Any],
        policy: ExecutionPolicy,
    ) -> str:
        """Validate, plan, and start a workflow run asynchronously, returning a stable run_id."""
        eng = self.engine()
        plan = eng.plan(workflow)
        with self._lock:
            ws = self._workspace
            if ws is not None and ws.mode == WorkspaceAccessMode.SINGLE_WRITER:
                RunPersistenceCoordinator(ws).register_workflow_revision(
                    workflow, plan.semantic_digest
                )

        # Pre-allocate a Studio tracking ID; the actual ExecutionResult.run_id is mapped cleanly
        tracking_id = f"studio-{uuid.uuid4().hex[:16]}"
        token = CancellationToken()
        managed = ManagedRun(
            run_id=tracking_id,
            workflow_id=workflow.workflow_id,
            state=WorkflowState.RUNNING.value,
            cancellation_token=token,
        )
        with self._lock:
            self._runs[tracking_id] = managed

        def _on_event(evt: ExecutionEvent) -> None:
            evt_dict = evt.model_dump(mode="json")
            with self._lock:
                managed.events.append(evt_dict)
                for q in list(managed.subscribers):
                    q.put(evt_dict)

        def _worker() -> None:
            try:
                res = execute_plan(
                    plan,
                    inputs=inputs,
                    cancellation_token=token,
                    policy=policy,
                    on_event=_on_event,
                    cache=self._mem_cache if ws is None else None,
                    workspace=ws
                    if (ws is not None and ws.mode == WorkspaceAccessMode.SINGLE_WRITER)
                    else None,
                )
                with self._lock:
                    managed.result = res
                    managed.state = res.state.value
                    # Also index by actual engine run_id
                    self._runs[res.run_id] = managed
            except Exception as exc:
                with self._lock:
                    managed.state = WorkflowState.FAILED.value
                    managed.error = f"{type(exc).__name__}: {exc}"
            finally:
                with self._lock:
                    managed.done = True
                    for q in list(managed.subscribers):
                        q.put(None)

        thread = threading.Thread(target=_worker, name=f"ewe-studio-{tracking_id}", daemon=True)
        thread.start()
        return tracking_id

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self._lock:
            managed = self._runs.get(run_id)
            if managed is not None:
                if managed.result is not None:
                    res = managed.result
                    return {
                        "run_id": res.run_id,
                        "tracking_id": managed.run_id,
                        "workflow_id": res.workflow_id,
                        "workflow_revision": res.workflow_revision,
                        "semantic_digest": res.semantic_digest,
                        "state": res.state.value,
                        "outputs": res.outputs,
                        "node_results": {
                            nid: nr.model_dump(mode="json") for nid, nr in res.node_results.items()
                        },
                        "diagnostics": [d.model_dump(mode="json") for d in res.diagnostics],
                        "duration_seconds": res.duration_seconds,
                        "metrics": res.metrics.model_dump(mode="json") if res.metrics else None,
                        "provenance": res.provenance.model_dump(mode="json"),
                        "done": managed.done,
                    }
                return {
                    "run_id": managed.run_id,
                    "tracking_id": managed.run_id,
                    "workflow_id": managed.workflow_id,
                    "state": managed.state,
                    "events_count": len(managed.events),
                    "error": managed.error,
                    "done": managed.done,
                }
            if self._workspace is not None:
                pc = RunPersistenceCoordinator(self._workspace)
                row = pc.get_run(run_id)
                if row is not None:
                    return {
                        "run_id": row["run_id"],
                        "workflow_id": row["workflow_id"],
                        "workflow_revision": row["workflow_revision"],
                        "semantic_digest": row["semantic_digest"],
                        "state": row["state"],
                        "outputs": json.loads(row["outputs_json"]),
                        "node_results": {
                            nr["node_id"]: {
                                "node_id": nr["node_id"],
                                "state": nr["state"],
                                "outputs": json.loads(nr["outputs_json"]),
                                "diagnostics": json.loads(nr["diagnostics_json"]),
                                "duration_seconds": nr["duration_seconds"],
                            }
                            for nr in pc.get_node_runs(run_id)
                        },
                        "diagnostics": json.loads(row["diagnostics_json"]),
                        "duration_seconds": row["duration_seconds"],
                        "provenance": json.loads(row["provenance_json"])
                        if row["provenance_json"]
                        else {},
                        "done": row["state"] in ("SUCCEEDED", "FAILED", "CANCELLED"),
                    }
        return None

    def list_runs(self, *, limit: int = 50) -> list[dict[str, Any]]:
        seen: dict[str, dict[str, Any]] = {}
        with self._lock:
            if self._workspace is not None:
                for row in RunPersistenceCoordinator(self._workspace).list_runs(limit=limit):
                    seen[str(row["run_id"])] = row
            for m in self._runs.values():
                rid = m.result.run_id if m.result is not None else m.run_id
                if rid not in seen:
                    seen[rid] = {
                        "run_id": rid,
                        "tracking_id": m.run_id,
                        "workflow_id": m.workflow_id,
                        "state": m.state,
                        "duration_seconds": m.result.duration_seconds if m.result else None,
                    }
        return list(seen.values())[:limit]

    def cancel_run(self, run_id: str) -> dict[str, Any]:
        with self._lock:
            managed = self._runs.get(run_id)
            if managed is None:
                raise EweError(
                    f"Run '{run_id}' is not an active Studio run.", code=ErrorCode.INVALID_INPUT
                )
            managed.cancellation_token.cancel("Cancelled via EWE Studio.")
            return {"run_id": run_id, "cancellation_requested": True}

    def get_run_events(
        self, run_id: str, *, after_sequence: int = 0, limit: int = 500
    ) -> list[dict[str, Any]]:
        with self._lock:
            managed = self._runs.get(run_id)
            if managed is not None:
                filtered = [e for e in managed.events if int(e["sequence"]) > after_sequence]
                return filtered[:limit]
            if self._workspace is not None:
                return RunPersistenceCoordinator(self._workspace).get_run_events(
                    run_id, after_sequence=after_sequence, limit=limit
                )
        return []

    def subscribe_run_events(
        self, run_id: str, *, after_sequence: int = 0
    ) -> tuple[list[dict[str, Any]], queue.Queue[dict[str, Any] | None], bool]:
        """Return (replay_events, live_queue, already_done) atomically."""
        q: queue.Queue[dict[str, Any] | None] = queue.Queue(maxsize=2048)
        with self._lock:
            managed = self._runs.get(run_id)
            if managed is None:
                persisted = self.get_run_events(run_id, after_sequence=after_sequence)
                return persisted, q, True
            replay = [e for e in managed.events if int(e["sequence"]) > after_sequence]
            if managed.done:
                return replay, q, True
            managed.subscribers.append(q)
            return replay, q, False

    def unsubscribe_run_events(self, run_id: str, q: queue.Queue[dict[str, Any] | None]) -> None:
        with self._lock:
            managed = self._runs.get(run_id)
            if managed is not None and q in managed.subscribers:
                managed.subscribers.remove(q)

    def run_experiment_sync(
        self,
        experiment: ExperimentDefinition,
        policy: ExecutionPolicy,
    ) -> ExperimentResult:
        eng = self.engine()
        res = run_experiment(experiment, eng.registry, policy=policy, cache=self._mem_cache)
        with self._lock:
            self._experiments[res.experiment_id] = res
        return res

    def run_sensitivity_sync(
        self,
        study: SensitivityStudySpec,
        policy: ExecutionPolicy,
    ) -> dict[str, Any]:
        return run_local_sensitivity(study, self._registry, policy=policy)

    def preview_artifact(
        self,
        artifact_id: str,
        *,
        max_bytes: int = 262_144,
        max_items: int = 100,
    ) -> dict[str, Any]:
        ws = self.workspace
        if ws is None:
            raise EweError("No workspace is open.", code=ErrorCode.INVALID_WORKFLOW)
        meta = ws.get_artifact_metadata(artifact_id)
        if meta.byte_size > max_bytes:
            return {
                "artifact_id": artifact_id,
                "truncated": True,
                "byte_size": meta.byte_size,
                "max_preview_bytes": max_bytes,
                "preview": None,
                "message": "Artifact exceeds browser preview byte cap; use download endpoint.",
            }
        raw = ws.store.get_bytes(meta.content_digest, max_bytes=max_bytes)
        if meta.media_type == "text/csv":
            cols = decode_csv_dataset(raw, max_bytes=max_bytes, max_rows=max_items)
            return {
                "artifact_id": artifact_id,
                "truncated": False,
                "format": "csv",
                "preview": cols,
            }
        if meta.media_type == "application/x-npy":
            arr = decode_npy_array(raw, max_bytes=max_bytes)
            flat = arr.ravel()[:max_items].tolist()
            return {
                "artifact_id": artifact_id,
                "truncated": int(arr.size) > max_items,
                "format": "npy",
                "shape": list(arr.shape),
                "dtype": str(arr.dtype),
                "preview": flat,
            }
        parsed = decode_strict_json(raw, max_bytes=max_bytes)
        return {
            "artifact_id": artifact_id,
            "truncated": False,
            "format": "json",
            "preview": thaw_value(parsed),
        }
