"""Backend API, SSE streaming, security, and Phase 4 closure tests for EWE Studio."""

from __future__ import annotations

import math
import time
from pathlib import Path

from fastapi.testclient import TestClient

from ewe import (
    OperationCategory,
    OperationRegistry,
    OperationSpec,
    PortSpec,
    PortType,
    WorkflowBuilder,
    Workspace,
)
from ewe.runtime.recovery import recover_run
from ewe.studio.app import create_studio_app


def test_packaged_favicon_is_served_without_authentication(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text('<link rel="icon" href="/favicon.svg">')
    icon = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"/>'
    (tmp_path / "favicon.svg").write_text(icon)
    client = TestClient(create_studio_app(static_dir=tmp_path, session_token="test-secret-token"))
    response = client.get("/favicon.svg")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/svg+xml")
    assert response.text == icon


def _aero_workflow_dict() -> dict[str, object]:
    b = WorkflowBuilder("api_aero", "API Aero")
    b.add_node("q", "aero.dynamic_pressure")
    b.bind_literal("q", "density", 1.225)
    b.bind_literal("q", "velocity", 100.0)
    b.add_node("lift", "aero.lift_force")
    b.connect("q", "dynamic_pressure", "lift", "dynamic_pressure")
    b.bind_literal("lift", "reference_area", 20.0)
    b.bind_literal("lift", "lift_coefficient", 0.5)
    b.add_node("drag", "aero.drag_force")
    b.connect("q", "dynamic_pressure", "drag", "dynamic_pressure")
    b.bind_literal("drag", "reference_area", 20.0)
    b.bind_literal("drag", "drag_coefficient", 0.03)
    b.declare_output("q", "q", "dynamic_pressure")
    b.declare_output("lift", "lift", "lift_force")
    b.declare_output("drag", "drag", "drag_force")
    return b.build().model_dump(mode="json")


def test_studio_api_security_controls(tmp_path: Path) -> None:
    app = create_studio_app(session_token="test-secret-token")
    client = TestClient(app)

    # Health is public
    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "ok"

    # Protected endpoints require token
    assert client.get("/api/info").status_code == 401
    assert client.get("/api/operations", headers={"X-EWE-Token": "wrong"}).status_code == 401

    # Non-loopback Host rejected
    r_host = client.get(
        "/api/info",
        headers={"X-EWE-Token": "test-secret-token", "Host": "evil.example.com:8420"},
    )
    assert r_host.status_code == 403

    # Cross-origin POST rejected
    r_origin = client.post(
        "/api/cache/clear",
        headers={"X-EWE-Token": "test-secret-token", "Origin": "https://attacker.example"},
    )
    assert r_origin.status_code == 403

    # Cross-port loopback Origin POST rejected (CSRF protection)
    r_cross_port = client.post(
        "/api/cache/clear",
        headers={
            "X-EWE-Token": "test-secret-token",
            "Host": "127.0.0.1:8420",
            "Origin": "http://127.0.0.1:3000",
        },
    )
    assert r_cross_port.status_code == 403

    # Oversized Content-Length rejected
    r_big = client.post(
        "/api/workflows/validate",
        headers={"X-EWE-Token": "test-secret-token", "Content-Length": "99999999"},
        content=b"{}",
    )
    assert r_big.status_code == 413


def test_studio_api_full_workflow_workspace_and_sse(tmp_path: Path) -> None:
    ws_dir = tmp_path / "studio_ws"
    app = create_studio_app(session_token="tok-123")
    headers = {"X-EWE-Token": "tok-123"}

    with TestClient(app) as client:
        # Init workspace
        r_init = client.post("/api/workspace/init", headers=headers, json={"path": str(ws_dir)})
        assert r_init.status_code == 200
        assert r_init.json()["open"] is True
        assert Workspace.lock_info(ws_dir)["locked"] is True

        # Operations catalog & single-op execution
        r_ops = client.get("/api/operations?query=dynamic_pressure", headers=headers)
        assert r_ops.status_code == 200
        assert r_ops.json()["operation_count"] >= 1

        r_exec = client.post(
            "/api/operations/aero.dynamic_pressure/execute",
            headers=headers,
            json={"inputs": {"density": 1.225, "velocity": 100.0}},
        )
        assert r_exec.status_code == 200
        assert math.isclose(r_exec.json()["outputs"]["dynamic_pressure"], 6125.0, rel_tol=1e-12)

        # Validate, plan, and run full aerospace workflow
        wf_dict = _aero_workflow_dict()
        r_val = client.post("/api/workflows/validate", headers=headers, json={"workflow": wf_dict})
        assert r_val.status_code == 200
        assert r_val.json()["valid"] is True

        r_run = client.post("/api/runs", headers=headers, json={"workflow": wf_dict})
        assert r_run.status_code == 200
        tracking_id = r_run.json()["tracking_id"]

        # Wait briefly for background run completion
        run_data = {}
        for _ in range(40):
            rr = client.get(f"/api/runs/{tracking_id}", headers=headers)
            assert rr.status_code == 200
            run_data = rr.json()
            if run_data.get("done"):
                break
            time.sleep(0.05)
        assert run_data["state"] == "SUCCEEDED"
        assert math.isclose(run_data["outputs"]["q"], 6125.0, rel_tol=1e-12)
        assert math.isclose(run_data["outputs"]["lift"], 61250.0, rel_tol=1e-12)
        assert math.isclose(run_data["outputs"]["drag"], 3675.0, rel_tol=1e-12)

        # SSE stream replay (rejects query ?token= and succeeds via headers/cookie)
        assert client.get(f"/api/runs/{tracking_id}/events/stream?token=tok-123").status_code == 401
        r_sse = client.get(f"/api/runs/{tracking_id}/events/stream", headers=headers)
        assert r_sse.status_code == 200
        assert "event: ewe" in r_sse.text
        assert "event: end" in r_sse.text

        # Artifacts, provenance, workspace verify
        r_arts = client.get("/api/artifacts", headers=headers)
        assert r_arts.status_code == 200
        arts = r_arts.json()["artifacts"]
        assert len(arts) >= 3
        first_art = arts[0]["artifact_id"]
        assert client.get(f"/api/artifacts/{first_art}/preview", headers=headers).status_code == 200
        assert (
            client.post(f"/api/artifacts/{first_art}/verify", headers=headers).json()["valid"]
            is True
        )

        actual_run_id = run_data["run_id"]
        assert client.get(f"/api/provenance/{actual_run_id}", headers=headers).status_code == 200
        assert client.post("/api/workspace/verify", headers=headers).json()["healthy"] is True


def test_phase4_closure_recovery_invalidates_changed_handler_code(tmp_path: Path) -> None:
    ws_dir = tmp_path / "ws_code_inv"
    reg1 = OperationRegistry()
    reg1.register(
        OperationSpec(
            operation_id="test.step",
            version="1.0.0",
            name="Step",
            category=OperationCategory.MATHEMATICS,
            inputs=(),
            outputs=(PortSpec(name="x", port_type=PortType.FLOAT),),
        ),
        lambda _i, _c: {"x": 10.0},
    )
    b = WorkflowBuilder("code_inv", "Code Inv")
    b.add_node("s", "test.step")
    b.declare_output("x", "s", "x")
    wf = b.build()

    with Workspace.init(ws_dir) as ws:
        from ewe.runtime.engine import execute_plan
        from ewe.sdk import WorkflowEngine
        from ewe.storage.run_persistence import RunPersistenceCoordinator

        eng1 = WorkflowEngine(registry=reg1, workspace=ws)
        plan1 = eng1.plan(wf)
        RunPersistenceCoordinator(ws).register_workflow_revision(wf, plan1.semantic_digest)
        r1 = execute_plan(plan1, workspace=ws)
        # Simulate interrupted state on r1
        ws.db.execute("UPDATE runs SET state = 'RUNNING' WHERE run_id = ?", (r1.run_id,))

        # Register changed implementation under same (id, version)
        reg2 = OperationRegistry()
        reg2.register(
            OperationSpec(
                operation_id="test.step",
                version="1.0.0",
                name="Step",
                category=OperationCategory.MATHEMATICS,
                inputs=(),
                outputs=(PortSpec(name="x", port_type=PortType.FLOAT),),
            ),
            lambda _i, _c: {"x": 20.0},
        )
        recovered = recover_run(ws, r1.run_id, reg2)
        # Must recompute using new implementation rather than reusing stale 10.0!
        assert recovered.outputs["x"] == 20.0


def test_studio_session_cookie_auth_lifecycle() -> None:
    app = create_studio_app(session_token="session-secret-xyz")
    with TestClient(app) as client:
        # Initially unauthenticated
        r_status = client.get("/api/auth/status")
        assert r_status.status_code == 200
        assert r_status.json() == {"authenticated": False}
        assert client.get("/api/info").status_code == 401

        # Reject query-parameter token even if valid
        assert client.get("/api/info?token=session-secret-xyz").status_code == 401

        # Incorrect token fails session initialization
        r_bad = client.post("/api/auth/session", json={"token": "wrong-token"})
        assert r_bad.status_code == 401
        assert "ewe_studio_session" not in client.cookies

        # Correct token initializes HttpOnly SameSite=Strict cookie session
        r_ok = client.post("/api/auth/session", json={"token": "session-secret-xyz"})
        assert r_ok.status_code == 200
        assert r_ok.json() == {"authenticated": True}
        set_cookie = r_ok.headers.get("set-cookie", "").lower()
        assert "httponly" in set_cookie
        assert "samesite=strict" in set_cookie

        # Subsequent requests succeed using cookie alone (no X-EWE-Token header)
        assert client.get("/api/auth/status").json() == {"authenticated": True}
        r_info = client.get("/api/info")
        assert r_info.status_code == 200
        assert r_info.json()["operation_count"] >= 131

        # Logout clears session cookie
        r_out = client.post("/api/auth/logout")
        assert r_out.status_code == 200
        assert r_out.json() == {"authenticated": False}
        assert client.get("/api/auth/status").json() == {"authenticated": False}
        assert client.get("/api/info").status_code == 401


def test_studio_launcher_scripts_no_url_tokens_and_restart_cleanup() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    for name in ("Launch EWE Studio.bat", "Launch EWE Studio Dev.bat"):
        text = (repo_root / name).read_text(encoding="utf-8")
        assert "?token=" not in text, f"{name} must not pass token in URL"
        assert "Stop EWE Studio.bat" in text
        assert "Get-NetTCPConnection -LocalPort 8420" in text
        assert "Get-Process -Id $procId" in text

    stop_text = (repo_root / "Stop EWE Studio.bat").read_text(encoding="utf-8")
    assert "session.token" in stop_text
    assert "Get-NetTCPConnection -LocalPort 8420" in stop_text


def test_studio_acceptance_validation_experiments_artifacts_and_cookie_sse(
    tmp_path: Path,
) -> None:
    ws_dir = tmp_path / "accept_ws"
    app = create_studio_app(session_token="accept-tok")

    with TestClient(app) as client:
        assert client.post("/api/auth/session", json={"token": "accept-tok"}).status_code == 200

        # 1. Cycle rejection via /api/workflows/validate
        cyclic_wf = {
            "workflow_id": "wf_cycle",
            "name": "Cycle",
            "schema_version": "1.0.0",
            "revision": 1,
            "nodes": [
                {
                    "node_id": "a",
                    "operation_id": "math.abs",
                    "operation_version": "1.0.0",
                    "display_name": "A",
                    "config": {},
                    "input_bindings": {},
                },
                {
                    "node_id": "b",
                    "operation_id": "math.abs",
                    "operation_version": "1.0.0",
                    "display_name": "B",
                    "config": {},
                    "input_bindings": {},
                },
            ],
            "edges": [
                {
                    "source_node": "a",
                    "source_port": "result",
                    "target_node": "b",
                    "target_port": "x",
                },
                {
                    "source_node": "b",
                    "source_port": "result",
                    "target_node": "a",
                    "target_port": "x",
                },
            ],
            "inputs": [],
            "outputs": [{"name": "out", "source_node": "b", "source_port": "result"}],
        }
        r_cyc = client.post("/api/workflows/validate", json={"workflow": cyclic_wf})
        assert r_cyc.status_code == 200
        assert r_cyc.json()["valid"] is False
        assert any(d["code"] == "GRAPH_CYCLE" for d in r_cyc.json()["diagnostics"])

        # 2. Parameter sweep experiment via /api/experiments/run
        wf_dict = _aero_workflow_dict()
        # Parameterize velocity as workflow input for sweep
        wf_dict["inputs"] = [
            {"name": "velocity", "port_type": "float", "required": True, "default_value": 100.0}
        ]
        wf_dict["nodes"][0]["input_bindings"]["velocity"] = {
            "kind": "workflow_input",
            "input_name": "velocity",
        }
        exp_def = {
            "experiment_id": "exp_accept",
            "name": "Velocity Sweep",
            "workflow": wf_dict,
            "parameters": [
                {"name": "velocity", "kind": "linear", "start": 50.0, "stop": 150.0, "count": 3}
            ],
            "combination_mode": "cartesian",
            "objective": {"output_name": "lift", "direction": "maximize"},
        }
        r_exp = client.post("/api/experiments/run", json={"experiment": exp_def})
        assert r_exp.status_code == 200
        exp_json = r_exp.json()
        assert len(exp_json["cases"]) == 3
        assert exp_json["best_observed_case"] is not None

        # 3. Workflow diff & result comparison
        wf_mod = dict(wf_dict, revision=2)
        assert (
            client.post(
                "/api/workflows/diff", json={"baseline": wf_dict, "modified": wf_mod}
            ).status_code
            == 200
        )
        r_cmp = client.post(
            "/api/results/compare",
            json={"baseline_outputs": {"lift": 61250.0}, "modified_outputs": {"lift": 70000.0}},
        )
        assert r_cmp.status_code == 200

        # 4. Workspace init, cookie-authenticated run + SSE, artifact preview, and read-only check
        assert client.post("/api/workspace/init", json={"path": str(ws_dir)}).status_code == 200
        r_run = client.post("/api/runs", json={"workflow": _aero_workflow_dict()})
        assert r_run.status_code == 200
        tid = r_run.json()["tracking_id"]
        for _ in range(40):
            rr = client.get(f"/api/runs/{tid}")
            if rr.json().get("done"):
                break
            time.sleep(0.05)
        # Cookie-only SSE stream (no header, no query param)
        r_sse = client.get(f"/api/runs/{tid}/events/stream")
        assert r_sse.status_code == 200

        # Path traversal on artifact preview rejected cleanly (400/404/422)
        r_trav = client.get("/api/artifacts/..%2F..%2Fetc%2Fpasswd/preview")
        assert r_trav.status_code in (400, 404, 422)

        # Read-only workspace rejects cache/run persistence writes or opens cleanly
        r_ro = client.post("/api/workspace/open", json={"path": str(ws_dir), "mode": "read_only"})
        assert r_ro.status_code == 200
        assert r_ro.json()["mode"] == "read_only"
        assert client.post("/api/workspace/verify").status_code == 200
