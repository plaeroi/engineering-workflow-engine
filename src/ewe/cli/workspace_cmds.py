"""CLI handlers for workspace, runs, artifacts, experiments, provenance, storage, and bundles."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ewe.exceptions import EweError
from ewe.interchange.bundles import export_run_bundle, import_bundle, inspect_bundle
from ewe.provenance.queries import ProvenanceGraphQuery
from ewe.sdk import WorkflowEngine
from ewe.storage.contracts import WorkspaceAccessMode
from ewe.storage.retention import garbage_collect, storage_summary
from ewe.storage.run_persistence import RunPersistenceCoordinator
from ewe.storage.workspace import Workspace


def handle_workspace_cmd(args: argparse.Namespace) -> int:
    try:
        if args.ws_command == "init":
            with Workspace.init(args.path) as ws:
                payload = ws.manifest.model_dump(mode="json")
            if args.json:
                print(json.dumps(payload, indent=2))
            else:
                print(f"Initialized EWE workspace '{payload['workspace_id']}' at {args.path}")
            return 0
        if args.ws_command == "info":
            with Workspace.open(args.path, mode=WorkspaceAccessMode.READ_ONLY) as ws:
                summary = storage_summary(ws)
                payload = {"manifest": ws.manifest.model_dump(mode="json"), "storage": summary}
            print(json.dumps(payload, indent=2))
            return 0
        if args.ws_command == "verify":
            with Workspace.open(args.path, mode=WorkspaceAccessMode.READ_ONLY) as ws:
                report = ws.verify_integrity()
            print(json.dumps(report, indent=2))
            return 0 if report["healthy"] else 1
    except EweError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 2


def handle_runs_cmd(args: argparse.Namespace) -> int:
    try:
        if args.runs_command == "recover":
            with Workspace.open(args.workspace, mode=WorkspaceAccessMode.SINGLE_WRITER) as ws:
                eng = WorkflowEngine(workspace=ws)
                res = eng.recover_run(args.run_id)
                print(
                    json.dumps(
                        {
                            "recovered_run_id": res.run_id,
                            "state": res.state.value,
                            "outputs": res.outputs,
                        },
                        indent=2,
                    )
                )
                return 0 if res.state.value == "SUCCEEDED" else 1

        with Workspace.open(args.workspace, mode=WorkspaceAccessMode.READ_ONLY) as ws:
            pc = RunPersistenceCoordinator(ws)
            if args.runs_command == "list":
                print(json.dumps(pc.list_runs(), indent=2))
                return 0
            if args.runs_command == "inspect":
                run = pc.get_run(args.run_id)
                if run is None:
                    print(f"ERROR: Unknown run '{args.run_id}'.", file=sys.stderr)
                    return 1
                print(
                    json.dumps({"run": run, "node_runs": pc.get_node_runs(args.run_id)}, indent=2)
                )
                return 0
            if args.runs_command == "events":
                print(json.dumps(pc.get_run_events(args.run_id), indent=2))
                return 0
    except EweError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 2


def handle_artifacts_cmd(args: argparse.Namespace) -> int:
    try:
        with Workspace.open(args.workspace, mode=WorkspaceAccessMode.READ_ONLY) as ws:
            if args.art_command == "list":
                rows = ws.db.query_all(
                    "SELECT artifact_id, content_digest, category, byte_size, run_id, created_at_utc "
                    "FROM artifacts ORDER BY created_at_utc DESC LIMIT 200"
                )
                print(json.dumps([dict(r) for r in rows], indent=2))
                return 0
            if args.art_command == "inspect":
                meta = ws.get_artifact_metadata(args.artifact_id)
                print(json.dumps(meta.model_dump(mode="json"), indent=2))
                return 0
            if args.art_command == "verify":
                meta = ws.get_artifact_metadata(args.artifact_id)
                ok, size, err = ws.store.verify_digest(meta.content_digest)
                print(
                    json.dumps(
                        {
                            "artifact_id": meta.artifact_id,
                            "content_digest": meta.content_digest,
                            "valid": ok,
                            "byte_size": size,
                            "error": err,
                        },
                        indent=2,
                    )
                )
                return 0 if ok else 1
    except EweError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 2


def handle_experiments_ws_cmd(args: argparse.Namespace) -> int:
    try:
        if args.exps_command == "resume":
            with Workspace.open(args.workspace, mode=WorkspaceAccessMode.SINGLE_WRITER) as ws:
                res = WorkflowEngine(workspace=ws).resume_experiment(args.experiment_id)
                print(json.dumps(res.model_dump(mode="json"), indent=2))
                return 0 if res.failed_cases == 0 else 1
        with Workspace.open(args.workspace, mode=WorkspaceAccessMode.READ_ONLY) as ws:
            if args.exps_command == "list":
                rows = ws.db.query_all(
                    "SELECT experiment_id, name, workflow_id, total_cases, state, created_at_utc "
                    "FROM experiments ORDER BY created_at_utc DESC LIMIT 200"
                )
                print(json.dumps([dict(r) for r in rows], indent=2))
                return 0
            if args.exps_command == "inspect":
                row = ws.db.query_one(
                    "SELECT * FROM experiments WHERE experiment_id = ?", (args.experiment_id,)
                )
                if row is None:
                    print(f"ERROR: Unknown experiment '{args.experiment_id}'.", file=sys.stderr)
                    return 1
                cases = ws.db.query_all(
                    "SELECT * FROM experiment_cases WHERE experiment_id = ? ORDER BY case_index ASC",
                    (args.experiment_id,),
                )
                print(
                    json.dumps(
                        {"experiment": dict(row), "cases": [dict(c) for c in cases]}, indent=2
                    )
                )
                return 0
    except EweError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 2


def handle_provenance_cmd(args: argparse.Namespace) -> int:
    try:
        with Workspace.open(args.workspace, mode=WorkspaceAccessMode.READ_ONLY) as ws:
            lineage = ProvenanceGraphQuery(ws).run_lineage(args.run_id)
            if not lineage.get("found"):
                print(f"ERROR: Unknown run '{args.run_id}'.", file=sys.stderr)
                return 1
            text = json.dumps(lineage, indent=2)
            if args.prov_command == "export" and args.out:
                Path(args.out).write_text(text + "\n", encoding="utf-8")
            print(text)
            return 0
    except EweError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


def handle_storage_cmd(args: argparse.Namespace) -> int:
    try:
        if args.storage_command == "info":
            with Workspace.open(args.workspace, mode=WorkspaceAccessMode.READ_ONLY) as ws:
                print(json.dumps(storage_summary(ws), indent=2))
                return 0
        if args.storage_command == "gc":
            dry_run = args.dry_run or not args.confirm
            mode = WorkspaceAccessMode.READ_ONLY if dry_run else WorkspaceAccessMode.SINGLE_WRITER
            with Workspace.open(args.workspace, mode=mode) as ws:
                res = garbage_collect(ws, dry_run=dry_run, confirm=args.confirm)
                print(json.dumps(res, indent=2))
                return 0
    except EweError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 2


def handle_bundle_cmd(args: argparse.Namespace) -> int:
    try:
        if args.bundle_command == "inspect":
            print(json.dumps(inspect_bundle(args.bundle), indent=2))
            return 0
        if args.bundle_command == "export":
            with Workspace.open(args.workspace, mode=WorkspaceAccessMode.READ_ONLY) as ws:
                out = export_run_bundle(ws, args.run_id, args.out)
                print(json.dumps({"exported": str(out)}, indent=2))
                return 0
        if args.bundle_command == "import":
            with Workspace.open(args.workspace, mode=WorkspaceAccessMode.SINGLE_WRITER) as ws:
                res = import_bundle(ws, args.bundle)
                print(json.dumps(res, indent=2))
                return 0
    except EweError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 2
