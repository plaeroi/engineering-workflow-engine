"""Checkpoint creation and integrity verification."""

from __future__ import annotations

import json
import platform
import uuid
from datetime import UTC, datetime

from ewe.planning.canonical import sha256_canonical
from ewe.runtime.checkpoints.models import CheckpointRecord
from ewe.storage.workspace import Workspace
from ewe.version import CHECKPOINT_FORMAT_VERSION


def compute_checkpoint_digest(
    *,
    run_id: str,
    workflow_id: str,
    workflow_revision: int,
    semantic_digest: str,
    python_version: str,
    completed_nodes: tuple[str, ...],
    node_states: dict[str, str],
    output_artifact_map: dict[str, str],
) -> str:
    """Compute SHA-256 integrity digest over checkpoint contents."""
    return sha256_canonical(
        {
            "checkpoint_format_version": CHECKPOINT_FORMAT_VERSION,
            "run_id": run_id,
            "workflow_id": workflow_id,
            "workflow_revision": workflow_revision,
            "semantic_digest": semantic_digest,
            "python_version": python_version,
            "completed_nodes": list(completed_nodes),
            "node_states": node_states,
            "output_artifact_map": output_artifact_map,
        }
    )


class CheckpointManager:
    """Manages versioned execution checkpoints in a Workspace."""

    def __init__(self, workspace: Workspace) -> None:
        self._ws = workspace

    def create_checkpoint(
        self,
        *,
        run_id: str,
        workflow_id: str,
        workflow_revision: int,
        semantic_digest: str,
        completed_nodes: tuple[str, ...],
        node_states: dict[str, str],
        output_artifact_map: dict[str, str],
    ) -> CheckpointRecord:
        """Create and atomically commit a new CheckpointRecord without overwriting prior ones."""
        cp_id = f"chk-{uuid.uuid4().hex}"
        py_ver = platform.python_version()
        now = datetime.now(UTC)
        digest = compute_checkpoint_digest(
            run_id=run_id,
            workflow_id=workflow_id,
            workflow_revision=workflow_revision,
            semantic_digest=semantic_digest,
            python_version=py_ver,
            completed_nodes=completed_nodes,
            node_states=node_states,
            output_artifact_map=output_artifact_map,
        )
        cp = CheckpointRecord(
            checkpoint_id=cp_id,
            run_id=run_id,
            workflow_id=workflow_id,
            workflow_revision=workflow_revision,
            semantic_digest=semantic_digest,
            python_version=py_ver,
            completed_nodes=completed_nodes,
            node_states=node_states,
            output_artifact_map=output_artifact_map,
            integrity_digest=digest,
            created_at_utc=now,
        )
        self._ws.db.execute(
            """
            INSERT INTO checkpoints (
                checkpoint_id, run_id, workflow_id, workflow_revision,
                semantic_digest, checkpoint_format_version, python_version,
                completed_nodes_json, node_states_json, output_artifact_map_json,
                integrity_digest, created_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                cp.checkpoint_id,
                cp.run_id,
                cp.workflow_id,
                cp.workflow_revision,
                cp.semantic_digest,
                cp.checkpoint_format_version,
                cp.python_version,
                json.dumps(list(cp.completed_nodes)),
                json.dumps(cp.node_states),
                json.dumps(cp.output_artifact_map),
                cp.integrity_digest,
                cp.created_at_utc.isoformat(),
            ),
        )
        return cp

    def get_latest_checkpoint(self, run_id: str) -> CheckpointRecord | None:
        """Return the most recent CheckpointRecord for a run_id, if any."""
        row = self._ws.db.query_one(
            "SELECT * FROM checkpoints WHERE run_id = ? ORDER BY created_at_utc DESC LIMIT 1",
            (run_id,),
        )
        if row is None:
            return None
        return CheckpointRecord(
            checkpoint_id=row["checkpoint_id"],
            run_id=row["run_id"],
            workflow_id=row["workflow_id"],
            workflow_revision=int(row["workflow_revision"]),
            semantic_digest=row["semantic_digest"],
            checkpoint_format_version=row["checkpoint_format_version"],
            python_version=row["python_version"],
            completed_nodes=tuple(json.loads(row["completed_nodes_json"])),
            node_states=json.loads(row["node_states_json"]),
            output_artifact_map=json.loads(row["output_artifact_map_json"]),
            integrity_digest=row["integrity_digest"],
            created_at_utc=datetime.fromisoformat(row["created_at_utc"]),
        )

    def verify_checkpoint(self, cp: CheckpointRecord) -> tuple[bool, list[str]]:
        """Verify checkpoint integrity digest and all referenced output artifacts."""
        errors: list[str] = []
        if cp.checkpoint_format_version != CHECKPOINT_FORMAT_VERSION:
            errors.append(
                f"Unsupported checkpoint_format_version '{cp.checkpoint_format_version}'."
            )
        expected = compute_checkpoint_digest(
            run_id=cp.run_id,
            workflow_id=cp.workflow_id,
            workflow_revision=cp.workflow_revision,
            semantic_digest=cp.semantic_digest,
            python_version=cp.python_version,
            completed_nodes=cp.completed_nodes,
            node_states=cp.node_states,
            output_artifact_map=cp.output_artifact_map,
        )
        if expected != cp.integrity_digest:
            errors.append("Checkpoint integrity_digest mismatch.")
        for nid in cp.completed_nodes:
            art_id = cp.output_artifact_map.get(nid)
            if art_id is None:
                errors.append(f"Missing output artifact mapping for completed node '{nid}'.")
                continue
            try:
                meta = self._ws.get_artifact_metadata(art_id)
                ok, _sz, err = self._ws.store.verify_digest(meta.content_digest)
                if not ok:
                    errors.append(f"Node '{nid}' artifact '{art_id}' invalid: {err}")
            except Exception as exc:
                errors.append(f"Node '{nid}' artifact '{art_id}' lookup failed: {exc}")
        return len(errors) == 0, errors
