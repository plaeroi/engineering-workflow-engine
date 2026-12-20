"""Transactional run, node-run, event-journal, and provenance persistence."""

from __future__ import annotations

import json
import platform
from datetime import UTC, datetime
from typing import Any

from ewe.artifacts.models import ArtifactCategory
from ewe.contracts.immutability import thaw_value
from ewe.diagnostics.models import Diagnostic
from ewe.models.workflow import WorkflowDefinition
from ewe.planning.canonical import sha256_canonical
from ewe.planning.planner import ExecutionPlan
from ewe.provenance.models import digest_port_values
from ewe.runtime.events import ExecutionEvent
from ewe.runtime.policies import ExecutionPolicy
from ewe.runtime.states import NodeState, WorkflowState
from ewe.serialization.json_io import dump_workflow_json
from ewe.storage.workspace import Workspace
from ewe.version import __version__


class RunPersistenceCoordinator:
    """Persists workflow revisions, runs, node runs, events, and provenance edges."""

    def __init__(self, workspace: Workspace) -> None:
        self._ws = workspace

    def register_workflow_revision(
        self, workflow: WorkflowDefinition, semantic_digest: str
    ) -> None:
        """Persist an immutable workflow revision if not already recorded."""
        now = datetime.now(UTC).isoformat()
        with self._ws.db.transaction() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO workflows (workflow_id, name, description, created_at_utc)
                VALUES (?, ?, ?, ?)
                """,
                (workflow.workflow_id, workflow.name, workflow.description, now),
            )
            existing = conn.execute(
                "SELECT semantic_digest FROM workflow_revisions "
                "WHERE workflow_id = ? AND revision = ?",
                (workflow.workflow_id, workflow.revision),
            ).fetchone()
            if existing is None:
                conn.execute(
                    """
                    INSERT INTO workflow_revisions (
                        workflow_id, revision, schema_version, semantic_digest,
                        definition_json, created_at_utc
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        workflow.workflow_id,
                        workflow.revision,
                        workflow.schema_version,
                        semantic_digest,
                        dump_workflow_json(workflow),
                        now,
                    ),
                )

    def begin_run(
        self,
        *,
        run_id: str,
        plan: ExecutionPlan,
        inputs: dict[str, Any],
        policy: ExecutionPolicy,
        started_at_utc: datetime,
        recovered_from_run_id: str | None = None,
    ) -> None:
        """Insert a durable run record in RUNNING state and initial provenance edge."""
        now = started_at_utc.isoformat()
        with self._ws.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO runs (
                    run_id, workflow_id, workflow_revision, semantic_digest,
                    plan_id, execution_mode, policy_json, inputs_json,
                    state, runtime_version, python_version, platform_system,
                    platform_machine, started_at_utc, recovered_from_run_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    plan.workflow_id,
                    plan.workflow_revision,
                    plan.semantic_digest,
                    plan.plan_id,
                    policy.mode.value,
                    json.dumps(policy.model_dump(mode="json")),
                    json.dumps(thaw_value(inputs)),
                    WorkflowState.RUNNING.value,
                    __version__,
                    platform.python_version(),
                    platform.system(),
                    platform.machine(),
                    now,
                    recovered_from_run_id,
                ),
            )
            self._add_prov_edge(
                conn,
                "workflow_revision",
                f"{plan.workflow_id}@{plan.workflow_revision}",
                "produced_run",
                "run",
                run_id,
            )
            if recovered_from_run_id is not None:
                self._add_prov_edge(
                    conn,
                    "run",
                    run_id,
                    "recovered_from",
                    "run",
                    recovered_from_run_id,
                )

    def record_node_committed(
        self,
        *,
        run_id: str,
        node_id: str,
        operation_id: str,
        operation_version: str,
        spec_dict: dict[str, Any],
        state: NodeState,
        worker_backend: str,
        resolved_inputs: dict[str, Any],
        outputs: dict[str, Any],
        diagnostics: tuple[Diagnostic, ...],
        started_at_utc: datetime | None,
        completed_at_utc: datetime | None,
        duration_seconds: float | None,
        cache_status: str = "miss",
        attempt: int = 1,
        implementation_digest: str | None = None,
    ) -> str | None:
        """Persist node outputs as a CAS artifact and commit node_runs + provenance edges."""
        impl_digest = implementation_digest or sha256_canonical(spec_dict)
        artifact_id: str | None = None
        if state == NodeState.SUCCEEDED:
            art = self._ws.store_json_artifact(
                outputs,
                category=ArtifactCategory.EXECUTION_MANIFEST,
                producer_operation_id=operation_id,
                producer_operation_version=operation_version,
                run_id=run_id,
                node_id=node_id,
                owner_kind="node_run",
                owner_id=f"{run_id}:{node_id}",
            )
            artifact_id = art.artifact_id

        with self._ws.db.transaction() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO operation_identities (
                    operation_id, operation_version, implementation_digest, spec_json
                ) VALUES (?, ?, ?, ?)
                """,
                (operation_id, operation_version, impl_digest, json.dumps(spec_dict)),
            )
            conn.execute(
                """
                INSERT INTO node_runs (
                    run_id, node_id, operation_id, operation_version, implementation_digest,
                    attempt, worker_backend, state, cache_status, input_digests_json,
                    output_digests_json, outputs_json, diagnostics_json,
                    started_at_utc, completed_at_utc, duration_seconds
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id, node_id) DO UPDATE SET
                    state = excluded.state,
                    attempt = excluded.attempt,
                    cache_status = excluded.cache_status,
                    output_digests_json = excluded.output_digests_json,
                    outputs_json = excluded.outputs_json,
                    diagnostics_json = excluded.diagnostics_json,
                    completed_at_utc = excluded.completed_at_utc,
                    duration_seconds = excluded.duration_seconds
                """,
                (
                    run_id,
                    node_id,
                    operation_id,
                    operation_version,
                    impl_digest,
                    attempt,
                    worker_backend,
                    state.value,
                    cache_status,
                    json.dumps(digest_port_values(resolved_inputs) if resolved_inputs else {}),
                    json.dumps(digest_port_values(outputs) if outputs else {}),
                    json.dumps(thaw_value(outputs)),
                    json.dumps([d.model_dump(mode="json") for d in diagnostics]),
                    started_at_utc.isoformat() if started_at_utc else None,
                    completed_at_utc.isoformat() if completed_at_utc else None,
                    duration_seconds,
                ),
            )
            op_node_key = f"{run_id}:{node_id}"
            self._add_prov_edge(conn, "run", run_id, "executed_node", "node_run", op_node_key)
            if artifact_id is not None:
                self._add_prov_edge(
                    conn, "node_run", op_node_key, "produced_artifact", "artifact", artifact_id
                )
        return artifact_id

    def record_event(self, event: ExecutionEvent) -> None:
        """Persist a structured execution event idempotently."""
        with self._ws.db.transaction() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO execution_events (
                    run_id, sequence, event_id, node_id, event_type, timestamp_utc, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.run_id,
                    event.sequence,
                    event.event_id,
                    event.node_id,
                    event.event_type.value,
                    event.timestamp_utc.isoformat(),
                    json.dumps(thaw_value(event.payload)),
                ),
            )

    def finalize_run(
        self,
        *,
        run_id: str,
        state: WorkflowState,
        outputs: dict[str, Any],
        completed_at_utc: datetime,
        duration_seconds: float,
        diagnostics: tuple[Diagnostic, ...],
        provenance_json: str,
    ) -> None:
        """Commit terminal run state (never overwriting an already-terminal run)."""
        with self._ws.db.transaction() as conn:
            row = conn.execute("SELECT state FROM runs WHERE run_id = ?", (run_id,)).fetchone()
            if row is not None and row["state"] in ("SUCCEEDED", "FAILED", "CANCELLED"):
                return
            conn.execute(
                """
                UPDATE runs
                SET state = ?, outputs_json = ?, completed_at_utc = ?,
                    duration_seconds = ?, diagnostics_json = ?, provenance_json = ?
                WHERE run_id = ?
                """,
                (
                    state.value,
                    json.dumps(thaw_value(outputs)),
                    completed_at_utc.isoformat(),
                    duration_seconds,
                    json.dumps([d.model_dump(mode="json") for d in diagnostics]),
                    provenance_json,
                    run_id,
                ),
            )

    def _add_prov_edge(
        self,
        conn: Any,
        src_kind: str,
        src_id: str,
        relation: str,
        dst_kind: str,
        dst_id: str,
    ) -> None:
        conn.execute(
            """
            INSERT OR IGNORE INTO provenance_edges (
                source_kind, source_id, relation, target_kind, target_id, metadata_json, created_at_utc
            ) VALUES (?, ?, ?, ?, ?, '{}', ?)
            """,
            (src_kind, src_id, relation, dst_kind, dst_id, datetime.now(UTC).isoformat()),
        )

    def list_runs(
        self,
        *,
        limit: int = 50,
        workflow_id: str | None = None,
        state: str | None = None,
    ) -> list[dict[str, Any]]:
        """Query persisted run summaries with bounded limit."""
        capped = min(max(1, limit), self._ws.manifest.storage_limits.max_query_limit)
        clauses: list[str] = []
        params: list[Any] = []
        if workflow_id is not None:
            clauses.append("workflow_id = ?")
            params.append(workflow_id)
        if state is not None:
            clauses.append("state = ?")
            params.append(state)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(capped)
        rows = self._ws.db.query_all(
            f"SELECT run_id, workflow_id, workflow_revision, semantic_digest, execution_mode, "
            f"state, started_at_utc, completed_at_utc, duration_seconds, recovered_from_run_id "
            f"FROM runs {where} ORDER BY started_at_utc DESC LIMIT ?",
            tuple(params),
        )
        return [dict(r) for r in rows]

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        """Retrieve a full persisted run record by run_id."""
        row = self._ws.db.query_one("SELECT * FROM runs WHERE run_id = ?", (run_id,))
        return dict(row) if row is not None else None

    def get_node_runs(self, run_id: str) -> list[dict[str, Any]]:
        """Retrieve all node_runs for a run_id."""
        rows = self._ws.db.query_all(
            "SELECT * FROM node_runs WHERE run_id = ? ORDER BY node_id ASC",
            (run_id,),
        )
        return [dict(r) for r in rows]

    def get_run_events(
        self,
        run_id: str,
        *,
        after_sequence: int = 0,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        """Query paginated execution events for a run after a given sequence number."""
        capped = min(max(1, limit), self._ws.manifest.storage_limits.max_query_limit)
        rows = self._ws.db.query_all(
            "SELECT * FROM execution_events WHERE run_id = ? AND sequence > ? "
            "ORDER BY sequence ASC LIMIT ?",
            (run_id, after_sequence, capped),
        )
        return [dict(r) for r in rows]
