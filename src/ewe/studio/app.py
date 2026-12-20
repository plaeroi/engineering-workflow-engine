"""FastAPI application for EWE Visual Engineering Studio (Layer B)."""

from __future__ import annotations

import hmac
import json
import queue
from collections.abc import Iterator
from dataclasses import asdict
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from ewe.exceptions import EweError
from ewe.interchange.bundles import export_run_bundle, inspect_bundle
from ewe.models.revisions import compare_results, diff_workflows
from ewe.operations._helpers import has_optional_dependency
from ewe.provenance.queries import ProvenanceGraphQuery
from ewe.runtime.experiments import count_experiment_cases
from ewe.runtime.recovery import inspect_interrupted_runs, recover_run
from ewe.storage.contracts import WorkspaceAccessMode
from ewe.storage.retention import storage_summary
from ewe.studio.manager import StudioStateManager
from ewe.studio.schemas import (
    AuthSessionRequest,
    CompareResultsRequest,
    DiffWorkflowsRequest,
    ExecuteOperationRequest,
    ExportBundleRequest,
    InspectBundleRequest,
    LaunchRunRequest,
    RunExperimentRequest,
    SensitivityRequest,
    ValidateWorkflowRequest,
    WorkspaceInitRequest,
    WorkspaceOpenRequest,
)
from ewe.studio.security import (
    SESSION_COOKIE_NAME,
    StudioSecurityMiddleware,
    generate_session_token,
    is_authenticated_request,
)
from ewe.version import (
    PROVENANCE_SCHEMA_VERSION,
    WORKFLOW_SCHEMA_VERSION,
    __version__,
)


def create_studio_app(
    *,
    workspace_path: str | Path | None = None,
    access_mode: WorkspaceAccessMode = WorkspaceAccessMode.SINGLE_WRITER,
    session_token: str | None = None,
    static_dir: str | Path | None = None,
) -> FastAPI:
    """Create the local-first EWE Studio FastAPI application."""
    token = session_token or generate_session_token()
    manager = StudioStateManager(workspace_path=workspace_path, access_mode=access_mode)

    app = FastAPI(
        title="Engineering Workflow Engine Studio API",
        version=__version__,
        docs_url=None,
        redoc_url=None,
    )
    app.state.session_token = token
    app.state.manager = manager
    app.add_middleware(StudioSecurityMiddleware, session_token=token)

    @app.exception_handler(EweError)
    async def _ewe_error_handler(_req: Request, exc: EweError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "error": exc.code.value,
                "message": str(exc),
                "diagnostics": [d.model_dump(mode="json") for d in exc.diagnostics],
            },
        )

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/api/auth/status")
    def auth_status(request: Request) -> dict[str, bool]:
        return {"authenticated": is_authenticated_request(request, token)}

    @app.post("/api/auth/session")
    def create_auth_session(req: AuthSessionRequest, response: Response) -> dict[str, bool]:
        if not hmac.compare_digest(req.token.strip(), token):
            raise HTTPException(
                status_code=401,
                detail="Missing or invalid session token.",
            )
        response.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=token,
            httponly=True,
            samesite="strict",
            path="/",
            secure=False,
        )
        return {"authenticated": True}

    @app.post("/api/auth/logout")
    def clear_auth_session(response: Response) -> dict[str, bool]:
        response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
        return {"authenticated": False}

    @app.get("/api/info")
    def info() -> dict[str, Any]:
        return {
            "version": __version__,
            "workflow_schema_version": WORKFLOW_SCHEMA_VERSION,
            "provenance_schema_version": PROVENANCE_SCHEMA_VERSION,
            "operation_count": len(manager.engine().registry.list_specs()),
            "optional_dependencies": {
                "numpy": has_optional_dependency("numpy"),
                "scipy": has_optional_dependency("scipy"),
                "fastapi": has_optional_dependency("fastapi"),
            },
            "workspace": manager.workspace_status(),
            "cache": asdict(manager.engine().cache_stats()),
        }

    @app.get("/api/operations")
    def list_operations(
        query: str | None = Query(default=None),
        prefix: str | None = Query(default=None),
    ) -> dict[str, Any]:
        reg = manager.engine().registry
        if query or prefix:
            specs = reg.search_specs(query=query, operation_id_prefix=prefix)
            allowed = {(s.operation_id, s.version) for s in specs}
            catalog = [
                c for c in reg.export_catalog() if (c["operation_id"], c["version"]) in allowed
            ]
        else:
            catalog = reg.export_catalog()
        return {"operation_count": len(catalog), "operations": catalog}

    @app.get("/api/operations/{operation_id}")
    def describe_operation(operation_id: str, version: str = "1.0.0") -> dict[str, Any]:
        reg = manager.engine().registry
        reg_op = reg.get(operation_id, version)
        for item in reg.export_catalog():
            if item["operation_id"] == reg_op.spec.operation_id and item["version"] == version:
                return item
        raise HTTPException(status_code=404, detail="Operation not found.")

    @app.post("/api/operations/{operation_id}/execute")
    def execute_operation(operation_id: str, req: ExecuteOperationRequest) -> dict[str, Any]:
        return manager.execute_single_operation(
            operation_id,
            version=req.version,
            inputs=req.inputs,
            config=req.config,
        )

    @app.get("/api/workflows/examples")
    def list_examples() -> dict[str, Any]:
        examples_root = Path(__file__).resolve().parents[3] / "examples"
        items: list[dict[str, Any]] = []
        for folder in (examples_root, examples_root / "templates"):
            if not folder.is_dir():
                continue
            for p in sorted(folder.glob("*.json")):
                try:
                    data = json.loads(p.read_text(encoding="utf-8"))
                    items.append({"filename": p.name, "workflow": data})
                except Exception:
                    continue
        return {"examples": items}

    @app.post("/api/workflows/validate")
    def validate_wf(req: ValidateWorkflowRequest) -> dict[str, Any]:
        res = manager.engine().validate(req.workflow)
        return {
            "valid": res.valid,
            "topological_order": list(res.topological_order),
            "execution_groups": [list(g) for g in res.execution_groups],
            "diagnostics": [d.model_dump(mode="json") for d in res.diagnostics],
        }

    @app.post("/api/workflows/plan")
    def plan_wf(req: ValidateWorkflowRequest) -> dict[str, Any]:
        plan = manager.engine().plan(req.workflow)
        return {
            "plan_id": plan.plan_id,
            "workflow_id": plan.workflow_id,
            "workflow_revision": plan.workflow_revision,
            "semantic_digest": plan.semantic_digest,
            "execution_order": list(plan.execution_order),
            "execution_groups": [list(g) for g in plan.execution_groups],
        }

    @app.post("/api/workflows/diff")
    def diff_wf(req: DiffWorkflowsRequest) -> dict[str, Any]:
        return diff_workflows(req.baseline, req.modified)

    @app.post("/api/results/compare")
    def cmp_results(req: CompareResultsRequest) -> dict[str, Any]:
        return compare_results(
            req.baseline_outputs,
            req.modified_outputs,
            baseline_units=req.baseline_units,
            modified_units=req.modified_units,
        )

    @app.post("/api/runs")
    def launch_run(req: LaunchRunRequest) -> dict[str, Any]:
        tracking_id = manager.launch_run(req.workflow, inputs=req.inputs, policy=req.policy)
        return {"tracking_id": tracking_id, "state": "RUNNING"}

    @app.get("/api/runs")
    def get_runs(limit: int = Query(default=50, ge=1, le=500)) -> dict[str, Any]:
        return {"runs": manager.list_runs(limit=limit)}

    @app.get("/api/runs/{run_id}")
    def get_run(run_id: str) -> dict[str, Any]:
        data = manager.get_run(run_id)
        if data is None:
            raise HTTPException(status_code=404, detail=f"Unknown run '{run_id}'.")
        return data

    @app.get("/api/runs/{run_id}/events")
    def get_run_events(
        run_id: str,
        after_sequence: int = Query(default=0, ge=0),
        limit: int = Query(default=500, ge=1, le=2000),
    ) -> dict[str, Any]:
        return {
            "run_id": run_id,
            "events": manager.get_run_events(run_id, after_sequence=after_sequence, limit=limit),
        }

    @app.get("/api/runs/{run_id}/events/stream")
    def stream_run_events(
        run_id: str,
        request: Request,
        after_sequence: int = Query(default=0, ge=0),
    ) -> StreamingResponse:
        last_id_hdr = request.headers.get("last-event-id")
        if last_id_hdr and last_id_hdr.isdigit():
            after_sequence = max(after_sequence, int(last_id_hdr))

        replay, q, already_done = manager.subscribe_run_events(
            run_id, after_sequence=after_sequence
        )

        def _gen() -> Iterator[str]:
            try:
                for evt in replay:
                    yield f"id: {evt['sequence']}\nevent: ewe\ndata: {json.dumps(evt)}\n\n"
                if already_done:
                    yield f"event: end\ndata: {json.dumps({'run_id': run_id})}\n\n"
                    return
                while True:
                    try:
                        item = q.get(timeout=2.0)
                    except queue.Empty:
                        yield ": heartbeat\n\n"
                        continue
                    if item is None:
                        yield f"event: end\ndata: {json.dumps({'run_id': run_id})}\n\n"
                        break
                    yield f"id: {item['sequence']}\nevent: ewe\ndata: {json.dumps(item)}\n\n"
            finally:
                manager.unsubscribe_run_events(run_id, q)

        return StreamingResponse(_gen(), media_type="text/event-stream")

    @app.post("/api/runs/{run_id}/cancel")
    def cancel_run(run_id: str) -> dict[str, Any]:
        return manager.cancel_run(run_id)

    @app.post("/api/runs/{run_id}/recover")
    def recover_ws_run(run_id: str) -> dict[str, Any]:
        ws = manager.workspace
        if ws is None:
            raise HTTPException(status_code=400, detail="No workspace is open.")
        res = recover_run(ws, run_id, manager.engine().registry)
        return {"recovered_run_id": res.run_id, "state": res.state.value, "outputs": res.outputs}

    @app.post("/api/experiments/validate")
    def validate_exp(req: RunExperimentRequest) -> dict[str, Any]:
        count = count_experiment_cases(req.experiment, policy=req.policy)
        manager.engine().plan(req.experiment.workflow)
        return {"valid": True, "total_cases": count}

    @app.post("/api/experiments/run")
    def run_exp(req: RunExperimentRequest) -> dict[str, Any]:
        res = manager.run_experiment_sync(req.experiment, req.policy)
        return res.model_dump(mode="json")

    @app.get("/api/experiments")
    def list_exps() -> dict[str, Any]:
        ws = manager.workspace
        persisted: list[dict[str, Any]] = []
        if ws is not None:
            rows = ws.db.query_all(
                "SELECT experiment_id, name, workflow_id, total_cases, state, created_at_utc "
                "FROM experiments ORDER BY created_at_utc DESC LIMIT 100"
            )
            persisted = [dict(r) for r in rows]
        in_mem = [
            {
                "experiment_id": e.experiment_id,
                "workflow_id": e.workflow_id,
                "total_cases": e.total_cases,
                "succeeded_cases": e.succeeded_cases,
                "failed_cases": e.failed_cases,
            }
            for e in manager._experiments.values()
        ]
        return {"persisted": persisted, "session": in_mem}

    @app.get("/api/experiments/{experiment_id}")
    def get_exp(experiment_id: str) -> dict[str, Any]:
        if experiment_id in manager._experiments:
            return manager._experiments[experiment_id].model_dump(mode="json")
        ws = manager.workspace
        if ws is not None:
            row = ws.db.query_one(
                "SELECT * FROM experiments WHERE experiment_id = ?", (experiment_id,)
            )
            if row is not None:
                cases = ws.db.query_all(
                    "SELECT * FROM experiment_cases WHERE experiment_id = ? ORDER BY case_index ASC",
                    (experiment_id,),
                )
                return {"experiment": dict(row), "cases": [dict(c) for c in cases]}
        raise HTTPException(status_code=404, detail=f"Unknown experiment '{experiment_id}'.")

    @app.post("/api/experiments/sensitivity")
    def run_sens(req: SensitivityRequest) -> dict[str, Any]:
        return manager.run_sensitivity_sync(req.study, req.policy)

    @app.get("/api/artifacts")
    def list_artifacts(limit: int = Query(default=100, ge=1, le=500)) -> dict[str, Any]:
        ws = manager.workspace
        if ws is None:
            return {"artifacts": []}
        rows = ws.db.query_all(
            "SELECT artifact_id, content_digest, category, media_type, byte_size, "
            "unit, quantity_kind, run_id, node_id, created_at_utc "
            "FROM artifacts ORDER BY created_at_utc DESC LIMIT ?",
            (limit,),
        )
        return {"artifacts": [dict(r) for r in rows]}

    @app.get("/api/artifacts/{artifact_id}")
    def get_artifact(artifact_id: str) -> dict[str, Any]:
        ws = manager.workspace
        if ws is None:
            raise HTTPException(status_code=400, detail="No workspace is open.")
        return ws.get_artifact_metadata(artifact_id).model_dump(mode="json")

    @app.get("/api/artifacts/{artifact_id}/preview")
    def preview_artifact(artifact_id: str) -> dict[str, Any]:
        return manager.preview_artifact(artifact_id)

    @app.get("/api/artifacts/{artifact_id}/download")
    def download_artifact(artifact_id: str) -> Response:
        ws = manager.workspace
        if ws is None:
            raise HTTPException(status_code=400, detail="No workspace is open.")
        meta = ws.get_artifact_metadata(artifact_id)
        data = ws.store.get_bytes(
            meta.content_digest, max_bytes=ws.manifest.storage_limits.max_artifact_bytes
        )
        return Response(
            content=data,
            media_type=meta.media_type,
            headers={"Content-Disposition": f'attachment; filename="{meta.artifact_id}.dat"'},
        )

    @app.post("/api/artifacts/{artifact_id}/verify")
    def verify_artifact(artifact_id: str) -> dict[str, Any]:
        ws = manager.workspace
        if ws is None:
            raise HTTPException(status_code=400, detail="No workspace is open.")
        meta = ws.get_artifact_metadata(artifact_id)
        ok, size, err = ws.store.verify_digest(meta.content_digest)
        return {
            "artifact_id": artifact_id,
            "content_digest": meta.content_digest,
            "valid": ok,
            "byte_size": size,
            "error": err,
        }

    @app.get("/api/provenance/{run_id}")
    def get_provenance(run_id: str) -> dict[str, Any]:
        ws = manager.workspace
        if ws is not None:
            lin = ProvenanceGraphQuery(ws).run_lineage(run_id)
            if lin.get("found"):
                return lin
        run_data = manager.get_run(run_id)
        if run_data is not None:
            return {"found": True, "run_id": run_id, "provenance": run_data.get("provenance", {})}
        raise HTTPException(status_code=404, detail=f"Unknown run '{run_id}'.")

    @app.get("/api/workspace")
    def get_workspace() -> dict[str, Any]:
        status = manager.workspace_status()
        if manager.workspace is not None:
            status["interrupted_runs"] = inspect_interrupted_runs(manager.workspace)
        return status

    @app.post("/api/workspace/open")
    def open_workspace(req: WorkspaceOpenRequest) -> dict[str, Any]:
        return manager.open_workspace(req.path, req.mode)

    @app.post("/api/workspace/init")
    def init_workspace(req: WorkspaceInitRequest) -> dict[str, Any]:
        return manager.init_workspace(req.path, workspace_id=req.workspace_id)

    @app.post("/api/workspace/verify")
    def verify_workspace() -> dict[str, Any]:
        ws = manager.workspace
        if ws is None:
            raise HTTPException(status_code=400, detail="No workspace is open.")
        return ws.verify_integrity()

    @app.get("/api/storage")
    def get_storage() -> dict[str, Any]:
        ws = manager.workspace
        if ws is None:
            return {"open": False}
        return storage_summary(ws)

    @app.post("/api/cache/clear")
    def clear_cache() -> dict[str, Any]:
        removed = manager.engine().clear_cache()
        return {"cleared_entries": removed}

    @app.post("/api/bundles/export/{run_id}")
    def export_bundle_api(run_id: str, req: ExportBundleRequest) -> dict[str, Any]:
        ws = manager.workspace
        if ws is None:
            raise HTTPException(status_code=400, detail="No workspace is open.")
        out = export_run_bundle(ws, run_id, req.output_path)
        return {"exported_path": str(out)}

    @app.post("/api/bundles/inspect")
    def inspect_bundle_api(req: InspectBundleRequest) -> dict[str, Any]:
        return inspect_bundle(req.bundle_path)

    # Optional static SPA serving
    resolved_static = (
        Path(static_dir) if static_dir is not None else (Path(__file__).resolve().parent / "static")
    )
    if resolved_static.is_dir() and (resolved_static / "index.html").is_file():
        assets_dir = resolved_static / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="studio-assets")

        @app.get("/")
        def serve_index() -> FileResponse:
            return FileResponse(str(resolved_static / "index.html"))

        if (resolved_static / "favicon.svg").is_file():

            @app.get("/favicon.svg", include_in_schema=False)
            def serve_favicon() -> FileResponse:
                return FileResponse(resolved_static / "favicon.svg", media_type="image/svg+xml")

    return app
