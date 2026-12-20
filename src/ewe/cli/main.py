"""Command-line interface for Engineering Workflow Engine (EWE)."""

from __future__ import annotations

import argparse
import json
import platform
import sys
from pathlib import Path
from typing import Any

from ewe.cli.workspace_cmds import (
    handle_artifacts_cmd,
    handle_bundle_cmd,
    handle_experiments_ws_cmd,
    handle_provenance_cmd,
    handle_runs_cmd,
    handle_storage_cmd,
    handle_workspace_cmd,
)
from ewe.contracts.immutability import thaw_value
from ewe.exceptions import EweError
from ewe.operations._helpers import has_optional_dependency
from ewe.operations.verification_matrix import run_verification_matrix
from ewe.registry.contracts import OperationCategory, OperationSpec
from ewe.runtime.cache import CACHE_FORMAT_VERSION
from ewe.runtime.experiments import ExperimentDefinition
from ewe.runtime.policies import CachePolicy, ExecutionMode, ExecutionPolicy
from ewe.runtime.states import WorkflowState
from ewe.sdk import WorkflowEngine
from ewe.storage.workspace import Workspace
from ewe.version import PROVENANCE_SCHEMA_VERSION, WORKFLOW_SCHEMA_VERSION, __version__


def _parse_input_assignments(items: list[str] | None) -> dict[str, Any]:
    inputs: dict[str, Any] = {}
    if not items:
        return inputs
    for raw in items:
        if "=" not in raw:
            raise ValueError(f"Invalid --input '{raw}': expected KEY=JSON_VALUE.")
        key, val_str = raw.split("=", 1)
        key = key.strip()
        if not key:
            raise ValueError(f"Invalid --input '{raw}': empty key.")
        try:
            inputs[key] = json.loads(val_str)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON value for --input '{key}': {exc.msg}") from exc
    return inputs


def _cmd_info(args: argparse.Namespace, engine: WorkflowEngine) -> int:
    info = {
        "name": "Engineering Workflow Engine (EWE)",
        "version": __version__,
        "workflow_schema_version": WORKFLOW_SCHEMA_VERSION,
        "provenance_schema_version": PROVENANCE_SCHEMA_VERSION,
        "python_version": platform.python_version(),
        "platform": f"{platform.system()} {platform.machine()}",
        "registered_operations": len(engine.registry.list_specs()),
    }
    if args.json:
        print(json.dumps(info, indent=2))
    else:
        print(f"Engineering Workflow Engine (EWE) v{info['version']}")
        print(f"Workflow Schema:   {info['workflow_schema_version']}")
        print(f"Provenance Schema: {info['provenance_schema_version']}")
        print(f"Python:            {info['python_version']}")
        print(f"Platform:          {info['platform']}")
        print(f"Operations:        {info['registered_operations']}")
    return 0


_DOMAIN_PREFIXES: dict[str, str] = {
    "aerospace": "aero.",
    "fluid": "fluid.",
    "fluid_mechanics": "fluid.",
    "thermodynamics": "thermo.",
    "statistics": "stats.",
    "numerical": "num.",
    "data": "data.",
    "data_processing": "data.",
    "verification": "verify.",
    "uncertainty": "uncertainty.",
    "visualization": "viz.",
}


def _filter_specs(
    engine: WorkflowEngine,
    *,
    category_arg: str | None = None,
    query: str | None = None,
) -> tuple[OperationSpec, ...]:
    cat: OperationCategory | None = None
    prefix: str | None = None
    if category_arg:
        low = category_arg.lower()
        if low in _DOMAIN_PREFIXES:
            prefix = _DOMAIN_PREFIXES[low]
        else:
            cat = OperationCategory(low)
    return engine.registry.search_specs(category=cat, operation_id_prefix=prefix, query=query)


def _cmd_operations_list(args: argparse.Namespace, engine: WorkflowEngine) -> int:
    try:
        specs = _filter_specs(engine, category_arg=args.category)
    except ValueError as exc:
        print(f"ERROR: Unknown category '{args.category}': {exc}", file=sys.stderr)
        return 2
    if args.json:
        payload = [
            {
                "operation_id": s.operation_id,
                "version": s.version,
                "name": s.name,
                "category": s.category.value,
                "side_effect": s.side_effect.value,
                "description": s.description,
            }
            for s in specs
        ]
        print(json.dumps(payload, indent=2))
    else:
        for s in specs:
            print(f"{s.operation_id}@{s.version} [{s.category.value}] - {s.name}")
    return 0


def _cmd_operations_describe(args: argparse.Namespace, engine: WorkflowEngine) -> int:
    versions = engine.registry.get_versions(args.operation_id)
    if not versions:
        print(f"ERROR: Unknown operation '{args.operation_id}'.", file=sys.stderr)
        return 1
    version = args.version or versions[-1]
    try:
        reg_op = engine.registry.get(args.operation_id, version)
    except EweError as exc:
        print(exc.diagnostics[0].format_compact(), file=sys.stderr)
        return 1

    spec = reg_op.spec
    dep_status = {dep: has_optional_dependency(dep) for dep in spec.optional_dependencies}
    if args.json:
        payload = {
            "operation_id": spec.operation_id,
            "version": spec.version,
            "available_versions": list(versions),
            "name": spec.name,
            "category": spec.category.value,
            "description": spec.description,
            "formula": spec.formula,
            "domain_description": spec.domain_description,
            "inputs": [p.model_dump(mode="json") for p in spec.inputs],
            "outputs": [p.model_dump(mode="json") for p in spec.outputs],
            "config_schema": thaw_value(spec.config_schema),
            "scientific_assumptions": list(spec.scientific_assumptions),
            "numerical_limitations": list(spec.numerical_limitations),
            "references": list(spec.references),
            "optional_dependencies": list(spec.optional_dependencies),
            "dependency_status": dep_status,
            "dependencies_available": all(dep_status.values()),
        }
        print(json.dumps(payload, indent=2))
    else:
        print(f"{spec.operation_id}@{spec.version} - {spec.name}")
        print(f"Category:    {spec.category.value}")
        print(f"Description: {spec.description}")
        if spec.formula:
            print(f"Formula:     {spec.formula}")
        if spec.domain_description:
            print(f"Domain:      {spec.domain_description}")
        print("Inputs:")
        for p in spec.inputs:
            unit = f" [{p.unit_hint}]" if p.unit_hint else ""
            req = "required" if p.required else "optional"
            print(f"  - {p.name}: {p.port_type.value}{unit} ({req})")
        print("Outputs:")
        for p in spec.outputs:
            unit = f" [{p.unit_hint}]" if p.unit_hint else ""
            print(f"  - {p.name}: {p.port_type.value}{unit}")
        if spec.scientific_assumptions:
            print("Assumptions:")
            for a in spec.scientific_assumptions:
                print(f"  * {a}")
        if dep_status:
            print(f"Optional Dependencies: {dep_status}")
    return 0


def _cmd_operations_search(args: argparse.Namespace, engine: WorkflowEngine) -> int:
    try:
        specs = _filter_specs(engine, category_arg=args.category, query=args.query)
    except ValueError as exc:
        print(f"ERROR: Unknown category '{args.category}': {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(
            json.dumps(
                [
                    {
                        "operation_id": s.operation_id,
                        "version": s.version,
                        "name": s.name,
                        "category": s.category.value,
                        "description": s.description,
                    }
                    for s in specs
                ],
                indent=2,
            )
        )
    else:
        for s in specs:
            print(f"{s.operation_id}@{s.version} [{s.category.value}] - {s.name}")
    return 0


def _cmd_operations_catalog(args: argparse.Namespace, engine: WorkflowEngine) -> int:
    catalog = engine.registry.export_catalog()
    print(json.dumps({"operation_count": len(catalog), "operations": catalog}, indent=2))
    return 0


def _cmd_workflow_validate(args: argparse.Namespace, engine: WorkflowEngine) -> int:
    try:
        workflow = engine.load_file(args.file)
    except EweError as exc:
        if args.json:
            print(
                json.dumps(
                    {
                        "valid": False,
                        "diagnostics": [d.model_dump(mode="json") for d in exc.diagnostics],
                    },
                    indent=2,
                )
            )
        else:
            for d in exc.diagnostics:
                print(d.format_compact(), file=sys.stderr)
        return 1

    result = engine.validate(workflow)
    if args.json:
        print(
            json.dumps(
                {
                    "valid": result.valid,
                    "workflow_id": workflow.workflow_id,
                    "diagnostics": [d.model_dump(mode="json") for d in result.diagnostics],
                },
                indent=2,
            )
        )
    else:
        if result.valid:
            print(
                f"VALID: workflow '{workflow.workflow_id}' "
                f"(nodes={len(workflow.nodes)}, edges={len(workflow.edges)})"
            )
        else:
            print(f"INVALID: workflow '{workflow.workflow_id}'", file=sys.stderr)
            for d in result.diagnostics:
                print(f"  {d.format_compact()}", file=sys.stderr)
    return 0 if result.valid else 1


def _cmd_workflow_plan(args: argparse.Namespace, engine: WorkflowEngine) -> int:
    try:
        workflow = engine.load_file(args.file)
        plan = engine.plan(workflow)
    except EweError as exc:
        if args.json:
            print(
                json.dumps(
                    {
                        "planned": False,
                        "diagnostics": [d.model_dump(mode="json") for d in exc.diagnostics],
                    },
                    indent=2,
                )
            )
        else:
            for d in exc.diagnostics:
                print(d.format_compact(), file=sys.stderr)
        return 1

    if args.json:
        print(
            json.dumps(
                {
                    "planned": True,
                    "plan_id": plan.plan_id,
                    "workflow_id": plan.workflow_id,
                    "workflow_revision": plan.workflow_revision,
                    "semantic_digest": plan.semantic_digest,
                    "execution_order": list(plan.execution_order),
                    "execution_groups": [list(g) for g in plan.execution_groups],
                },
                indent=2,
            )
        )
    else:
        print(f"Plan ID:         {plan.plan_id}")
        print(f"Workflow:        {plan.workflow_id} (rev {plan.workflow_revision})")
        print(f"Semantic Digest: {plan.semantic_digest}")
        print(f"Execution Order: {' -> '.join(plan.execution_order) or '(empty)'}")
    return 0


def _cmd_workflow_run(args: argparse.Namespace, engine: WorkflowEngine) -> int:
    try:
        inputs: dict[str, Any] = {}
        if args.inputs_file:
            raw_text = Path(args.inputs_file).read_text(encoding="utf-8")
            loaded = json.loads(raw_text)
            if not isinstance(loaded, dict):
                raise ValueError("--inputs-file must contain a JSON object.")
            inputs.update(loaded)
        inputs.update(_parse_input_assignments(args.input))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    try:
        mode = ExecutionMode(args.mode)
        workers = int(args.workers)
        policy = ExecutionPolicy(
            mode=mode,
            max_concurrent_nodes=workers,
            max_worker_processes=workers,
            cache_policy=CachePolicy.READ_WRITE if args.cache else CachePolicy.DISABLED,
        )
        workflow = engine.load_file(args.file)
        if args.workspace:
            with Workspace.open(args.workspace) as ws:
                ws_engine = WorkflowEngine(workspace=ws)
                result = ws_engine.run(workflow, inputs=inputs, policy=policy)
        else:
            result = engine.run(workflow, inputs=inputs, policy=policy)
    except EweError as exc:
        if args.json:
            print(
                json.dumps(
                    {
                        "state": WorkflowState.FAILED.value,
                        "diagnostics": [d.model_dump(mode="json") for d in exc.diagnostics],
                    },
                    indent=2,
                )
            )
        else:
            for d in exc.diagnostics:
                print(d.format_compact(), file=sys.stderr)
        return 1

    if args.json:
        print(
            json.dumps(
                {
                    "run_id": result.run_id,
                    "plan_id": result.plan_id,
                    "workflow_id": result.workflow_id,
                    "semantic_digest": result.semantic_digest,
                    "state": result.state.value,
                    "outputs": result.outputs,
                    "duration_seconds": result.duration_seconds,
                    "node_states": {nid: nr.state.value for nid, nr in result.node_results.items()},
                    "diagnostics": [d.model_dump(mode="json") for d in result.diagnostics],
                    "provenance": result.provenance.model_dump(mode="json"),
                },
                indent=2,
            )
        )
    else:
        print(f"Run ID:          {result.run_id}")
        print(f"Workflow:        {result.workflow_id} (rev {result.workflow_revision})")
        print(f"Semantic Digest: {result.semantic_digest}")
        print(f"State:           {result.state.value}")
        print(f"Duration:        {result.duration_seconds:.6f}s")
        if result.outputs:
            print("Outputs:")
            for k, v in result.outputs.items():
                print(f"  {k}: {v}")
        if result.diagnostics:
            print("Diagnostics:")
            for d in result.diagnostics:
                print(f"  {d.format_compact()}")

    return 0 if result.state == WorkflowState.SUCCEEDED else 1


def _cmd_operations_verify(args: argparse.Namespace, engine: WorkflowEngine) -> int:
    report = run_verification_matrix(engine.registry)
    if args.json:
        print(json.dumps(report.model_dump(mode="json"), indent=2))
    else:
        print(
            f"Operations Verified: {report.verified_count}/{report.total_operations} "
            f"(skipped_missing_dep={report.skipped_missing_dep_count}, "
            f"failed={report.failed_count}, untested={report.untested_count})"
        )
    return 0 if report.failed_count == 0 else 1


def _cmd_experiment_validate(args: argparse.Namespace, engine: WorkflowEngine) -> int:
    try:
        raw_text = Path(args.file).read_text(encoding="utf-8")
        exp = ExperimentDefinition.model_validate_json(raw_text)
        total_cases = engine.validate_experiment(exp)
    except (OSError, ValueError, EweError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(
            json.dumps(
                {
                    "valid": True,
                    "experiment_id": exp.experiment_id,
                    "total_cases": total_cases,
                },
                indent=2,
            )
        )
    else:
        print(f"VALID: experiment '{exp.experiment_id}' (total_cases={total_cases})")
    return 0


def _cmd_experiment_run(args: argparse.Namespace, engine: WorkflowEngine) -> int:
    try:
        raw_text = Path(args.file).read_text(encoding="utf-8")
        exp = ExperimentDefinition.model_validate_json(raw_text)
        mode = ExecutionMode(args.mode)
        workers = int(args.workers)
        policy = ExecutionPolicy(
            mode=mode,
            max_concurrent_nodes=workers,
            max_worker_processes=workers,
            cache_policy=CachePolicy.READ_WRITE if args.cache else CachePolicy.DISABLED,
        )
        res = engine.run_experiment(exp, policy=policy)
    except (OSError, ValueError, EweError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(res.model_dump(mode="json"), indent=2))
    else:
        print(f"Experiment: {res.experiment_id}")
        print(
            f"Cases:      {res.completed_cases}/{res.total_cases} "
            f"(succeeded={res.succeeded_cases}, failed={res.failed_cases}, cancelled={res.cancelled_cases})"
        )
        print(f"Duration:   {res.duration_seconds:.6f}s")
        if res.best_observed_case is not None:
            print(
                f"Best Case:  {res.best_observed_case.case_id} "
                f"params={res.best_observed_case.parameters}"
            )
    return 0 if res.failed_cases == 0 else 1


def _cmd_cache_info(args: argparse.Namespace, engine: WorkflowEngine) -> int:
    st = engine.cache_stats()
    payload = {
        "backend": "in_memory",
        "cache_format_version": CACHE_FORMAT_VERSION,
        "entries": st.entries,
        "max_entries": st.max_entries,
        "hits": st.hits,
        "misses": st.misses,
        "evictions": st.evictions,
        "corrupt_rejected": st.corrupt_rejected,
    }
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(
            f"Cache (in_memory v{CACHE_FORMAT_VERSION}): "
            f"entries={st.entries}/{st.max_entries}, hits={st.hits}, misses={st.misses}"
        )
    return 0


def _cmd_cache_clear(args: argparse.Namespace, engine: WorkflowEngine) -> int:
    removed = engine.clear_cache()
    if args.json:
        print(json.dumps({"cleared_entries": removed}, indent=2))
    else:
        print(f"Cleared {removed} EWE cache entries.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build the EWE CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="ewe",
        description="Engineering Workflow Engine (EWE) CLI.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    info_p = subparsers.add_parser("info", help="Show EWE runtime and environment info.")
    info_p.add_argument("--json", action="store_true", help="Output as JSON.")

    ops_p = subparsers.add_parser("operations", help="Inspect registered operations.")
    ops_sub = ops_p.add_subparsers(dest="ops_command", required=True)
    ops_list_p = ops_sub.add_parser("list", help="List registered operations.")
    ops_list_p.add_argument(
        "--category",
        default=None,
        help="Filter by operation category or domain (e.g., mathematics, aerospace, fluid, thermodynamics).",
    )
    ops_list_p.add_argument("--json", action="store_true", help="Output as JSON.")

    ops_desc_p = ops_sub.add_parser(
        "describe", help="Describe an operation's contracts and assumptions."
    )
    ops_desc_p.add_argument(
        "operation_id", help="Operation identifier (e.g., aero.dynamic_pressure)."
    )
    ops_desc_p.add_argument("--version", default=None, help="Specific operation version.")
    ops_desc_p.add_argument("--json", action="store_true", help="Output as JSON.")

    ops_search_p = ops_sub.add_parser("search", help="Search registered operations by keyword.")
    ops_search_p.add_argument("query", help="Search keyword.")
    ops_search_p.add_argument("--category", default=None, help="Optional category/domain filter.")
    ops_search_p.add_argument("--json", action="store_true", help="Output as JSON.")

    ops_cat_p = ops_sub.add_parser(
        "catalog", help="Export machine-readable operation catalog (JSON)."
    )
    ops_cat_p.add_argument("--json", action="store_true", help="Output as JSON (default).")

    ops_ver_p = ops_sub.add_parser(
        "verify", help="Run the systematic operation verification matrix."
    )
    ops_ver_p.add_argument("--json", action="store_true", help="Output as JSON.")

    wf_p = subparsers.add_parser("workflow", help="Validate, plan, and run workflows.")
    wf_sub = wf_p.add_subparsers(dest="wf_command", required=True)

    val_p = wf_sub.add_parser("validate", help="Validate a JSON workflow file.")
    val_p.add_argument("file", help="Path to workflow JSON file.")
    val_p.add_argument("--json", action="store_true", help="Output as JSON.")

    plan_p = wf_sub.add_parser("plan", help="Compile an execution plan for a workflow file.")
    plan_p.add_argument("file", help="Path to workflow JSON file.")
    plan_p.add_argument("--json", action="store_true", help="Output as JSON.")

    run_p = wf_sub.add_parser("run", help="Execute a JSON workflow file.")
    run_p.add_argument("file", help="Path to workflow JSON file.")
    run_p.add_argument(
        "--input",
        action="append",
        metavar="KEY=JSON",
        help="Workflow input assignment as JSON value (repeatable).",
    )
    run_p.add_argument(
        "--inputs-file",
        default=None,
        help="Path to a JSON object file containing workflow inputs.",
    )
    run_p.add_argument(
        "--mode",
        choices=[m.value for m in ExecutionMode],
        default=ExecutionMode.SEQUENTIAL.value,
        help="Execution backend mode.",
    )
    run_p.add_argument(
        "--workers",
        type=int,
        default=2,
        help="Maximum concurrent workers (thread/process modes).",
    )
    run_p.add_argument(
        "--cache",
        action="store_true",
        help="Enable deterministic result caching.",
    )
    run_p.add_argument(
        "--workspace",
        default=None,
        help="Optional EWE workspace path for durable run and artifact persistence.",
    )
    run_p.add_argument("--json", action="store_true", help="Output as JSON.")

    exp_p = subparsers.add_parser(
        "experiment", help="Validate and run parameter-sweep experiments."
    )
    exp_sub = exp_p.add_subparsers(dest="exp_command", required=True)
    exp_val_p = exp_sub.add_parser("validate", help="Validate an experiment JSON file.")
    exp_val_p.add_argument("file", help="Path to experiment JSON file.")
    exp_val_p.add_argument("--json", action="store_true", help="Output as JSON.")

    exp_run_p = exp_sub.add_parser("run", help="Run an experiment JSON file.")
    exp_run_p.add_argument("file", help="Path to experiment JSON file.")
    exp_run_p.add_argument(
        "--mode",
        choices=[m.value for m in ExecutionMode],
        default=ExecutionMode.SEQUENTIAL.value,
    )
    exp_run_p.add_argument("--workers", type=int, default=2)
    exp_run_p.add_argument("--cache", action="store_true")
    exp_run_p.add_argument("--json", action="store_true", help="Output as JSON.")

    cache_p = subparsers.add_parser("cache", help="Inspect or clear EWE in-memory cache.")
    cache_sub = cache_p.add_subparsers(dest="cache_command", required=True)
    cache_info_p = cache_sub.add_parser("info", help="Show cache info.")
    cache_info_p.add_argument("--json", action="store_true")
    cache_clear_p = cache_sub.add_parser("clear", help="Clear EWE cache entries.")
    cache_clear_p.add_argument("--json", action="store_true")

    ws_p = subparsers.add_parser("workspace", help="Initialize, inspect, and verify workspaces.")
    ws_sub = ws_p.add_subparsers(dest="ws_command", required=True)
    ws_init_p = ws_sub.add_parser("init", help="Initialize a new workspace.")
    ws_init_p.add_argument("path")
    ws_init_p.add_argument("--json", action="store_true")
    ws_info_p = ws_sub.add_parser("info", help="Show workspace summary.")
    ws_info_p.add_argument("path")
    ws_ver_p = ws_sub.add_parser("verify", help="Verify workspace DB & artifact integrity.")
    ws_ver_p.add_argument("path")

    runs_p = subparsers.add_parser("runs", help="Inspect and recover persisted runs.")
    runs_sub = runs_p.add_subparsers(dest="runs_command", required=True)
    for sub_name in ("list", "inspect", "events", "recover"):
        sp = runs_sub.add_parser(sub_name)
        if sub_name != "list":
            sp.add_argument("run_id")
        sp.add_argument("--workspace", required=True)

    art_p = subparsers.add_parser("artifacts", help="List, inspect, and verify CAS artifacts.")
    art_sub = art_p.add_subparsers(dest="art_command", required=True)
    for sub_name in ("list", "inspect", "verify"):
        sp = art_sub.add_parser(sub_name)
        if sub_name != "list":
            sp.add_argument("artifact_id")
        sp.add_argument("--workspace", required=True)

    exps_p = subparsers.add_parser(
        "experiments", help="List, inspect, and resume persisted experiments."
    )
    exps_sub = exps_p.add_subparsers(dest="exps_command", required=True)
    for sub_name in ("list", "inspect", "resume"):
        sp = exps_sub.add_parser(sub_name)
        if sub_name != "list":
            sp.add_argument("experiment_id")
        sp.add_argument("--workspace", required=True)

    prov_p = subparsers.add_parser("provenance", help="Inspect and export provenance lineage.")
    prov_sub = prov_p.add_subparsers(dest="prov_command", required=True)
    prov_ins = prov_sub.add_parser("inspect")
    prov_ins.add_argument("run_id")
    prov_ins.add_argument("--workspace", required=True)
    prov_exp = prov_sub.add_parser("export")
    prov_exp.add_argument("run_id")
    prov_exp.add_argument("--workspace", required=True)
    prov_exp.add_argument("--out", default=None)

    st_p = subparsers.add_parser("storage", help="Workspace storage info and conservative GC.")
    st_sub = st_p.add_subparsers(dest="storage_command", required=True)
    st_info = st_sub.add_parser("info")
    st_info.add_argument("--workspace", required=True)
    st_gc = st_sub.add_parser("gc")
    st_gc.add_argument("--workspace", required=True)
    st_gc.add_argument("--dry-run", action="store_true")
    st_gc.add_argument("--confirm", action="store_true")

    bnd_p = subparsers.add_parser("bundle", help="Export, inspect, and import portable bundles.")
    bnd_sub = bnd_p.add_subparsers(dest="bundle_command", required=True)
    bnd_exp = bnd_sub.add_parser("export")
    bnd_exp.add_argument("run_id")
    bnd_exp.add_argument("out")
    bnd_exp.add_argument("--workspace", required=True)
    bnd_ins = bnd_sub.add_parser("inspect")
    bnd_ins.add_argument("bundle")
    bnd_imp = bnd_sub.add_parser("import")
    bnd_imp.add_argument("bundle")
    bnd_imp.add_argument("--workspace", required=True)

    st_srv = subparsers.add_parser(
        "studio", help="Start the local EWE Visual Engineering Studio server."
    )
    st_srv.add_argument(
        "--host", default="127.0.0.1", help="Loopback bind host (default: 127.0.0.1)."
    )
    st_srv.add_argument("--port", type=int, default=8420, help="Port to bind (default: 8420).")
    st_srv.add_argument("--workspace", default=None, help="Optional workspace directory to open.")
    st_srv.add_argument("--no-browser", action="store_true", help="Do not open a browser window.")

    return parser


def _cmd_studio(args: argparse.Namespace) -> int:
    if args.host not in ("127.0.0.1", "localhost", "::1"):
        print("ERROR: EWE Studio refuses non-loopback host bindings by default.", file=sys.stderr)
        return 2
    try:
        import os

        import uvicorn

        from ewe.studio.app import create_studio_app
        from ewe.studio.security import generate_session_token
    except ImportError:
        print(
            "ERROR: Studio dependencies are not installed. "
            "Install with `pip install engineering-workflow-engine[studio]`.",
            file=sys.stderr,
        )
        return 2

    token = os.environ.get("EWE_STUDIO_TOKEN") or generate_session_token()
    app = create_studio_app(workspace_path=args.workspace, session_token=token)
    url = f"http://{args.host}:{args.port}/"
    print(f"EWE Studio listening on {url}")
    if not args.no_browser:
        import threading
        import webbrowser

        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Entry point for the `ewe` CLI."""
    parser = build_parser()
    args = parser.parse_args(argv)
    engine = WorkflowEngine()

    if args.command == "info":
        return _cmd_info(args, engine)
    if args.command == "operations":
        if args.ops_command == "list":
            return _cmd_operations_list(args, engine)
        if args.ops_command == "describe":
            return _cmd_operations_describe(args, engine)
        if args.ops_command == "search":
            return _cmd_operations_search(args, engine)
        if args.ops_command == "catalog":
            return _cmd_operations_catalog(args, engine)
        if args.ops_command == "verify":
            return _cmd_operations_verify(args, engine)
    if args.command == "experiment":
        if args.exp_command == "validate":
            return _cmd_experiment_validate(args, engine)
        if args.exp_command == "run":
            return _cmd_experiment_run(args, engine)
    if args.command == "cache":
        if args.cache_command == "info":
            return _cmd_cache_info(args, engine)
        if args.cache_command == "clear":
            return _cmd_cache_clear(args, engine)
    if args.command == "studio":
        return _cmd_studio(args)
    if args.command == "workspace":
        return handle_workspace_cmd(args)
    if args.command == "runs":
        return handle_runs_cmd(args)
    if args.command == "artifacts":
        return handle_artifacts_cmd(args)
    if args.command == "experiments":
        return handle_experiments_ws_cmd(args)
    if args.command == "provenance":
        return handle_provenance_cmd(args)
    if args.command == "storage":
        return handle_storage_cmd(args)
    if args.command == "bundle":
        return handle_bundle_cmd(args)
    if args.command == "workflow":
        if args.wf_command == "validate":
            return _cmd_workflow_validate(args, engine)
        if args.wf_command == "plan":
            return _cmd_workflow_plan(args, engine)
        if args.wf_command == "run":
            return _cmd_workflow_run(args, engine)

    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
