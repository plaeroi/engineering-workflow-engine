"""Queryable scientific provenance graph and reproducibility fingerprints."""

from __future__ import annotations

import json
from collections import deque
from typing import Any

from ewe.planning.canonical import sha256_canonical
from ewe.storage.workspace import Workspace


def compute_reproducibility_fingerprint(
    run_row: dict[str, Any],
    node_runs: list[dict[str, Any]],
) -> dict[str, str]:
    """Compute separated reproducibility identities for a persisted run.

    Note: Identical fingerprints record matching workflow, inputs, operation
    versions, and Python/platform metadata; they do not guarantee bitwise
    reproducibility across all hardware or native BLAS versions.
    """
    workflow_identity = str(run_row["semantic_digest"])
    input_identity = sha256_canonical(json.loads(str(run_row["inputs_json"])))
    environment_identity = sha256_canonical(
        {
            "runtime_version": run_row["runtime_version"],
            "python_version": run_row["python_version"],
            "platform_system": run_row["platform_system"],
            "platform_machine": run_row["platform_machine"],
            "operations": [
                {
                    "node_id": nr["node_id"],
                    "operation_id": nr["operation_id"],
                    "operation_version": nr["operation_version"],
                    "implementation_digest": nr["implementation_digest"],
                }
                for nr in sorted(node_runs, key=lambda r: str(r["node_id"]))
            ],
        }
    )
    result_identity = sha256_canonical(json.loads(str(run_row["outputs_json"])))
    execution_identity = str(run_row["run_id"])
    return {
        "workflow_identity": workflow_identity,
        "input_identity": input_identity,
        "environment_identity": environment_identity,
        "result_identity": result_identity,
        "execution_identity": execution_identity,
    }


class ProvenanceGraphQuery:
    """Bounded iterative provenance graph queries over a Workspace."""

    def __init__(self, workspace: Workspace) -> None:
        self._ws = workspace

    def ancestors(
        self,
        target_kind: str,
        target_id: str,
        *,
        max_depth: int = 32,
        max_nodes: int = 500,
    ) -> list[dict[str, Any]]:
        """Iteratively traverse incoming provenance edges up to max_depth/max_nodes."""
        visited: set[tuple[str, str]] = {(target_kind, target_id)}
        edges_out: list[dict[str, Any]] = []
        queue: deque[tuple[str, str, int]] = deque([(target_kind, target_id, 0)])
        while queue and len(visited) < max_nodes:
            kind, eid, depth = queue.popleft()
            if depth >= max_depth:
                continue
            rows = self._ws.db.query_all(
                "SELECT * FROM provenance_edges WHERE target_kind = ? AND target_id = ?",
                (kind, eid),
            )
            for r in rows:
                edges_out.append(dict(r))
                src = (str(r["source_kind"]), str(r["source_id"]))
                if src not in visited and len(visited) < max_nodes:
                    visited.add(src)
                    queue.append((src[0], src[1], depth + 1))
        return edges_out

    def descendants(
        self,
        source_kind: str,
        source_id: str,
        *,
        max_depth: int = 32,
        max_nodes: int = 500,
    ) -> list[dict[str, Any]]:
        """Iteratively traverse outgoing provenance edges up to max_depth/max_nodes."""
        visited: set[tuple[str, str]] = {(source_kind, source_id)}
        edges_out: list[dict[str, Any]] = []
        queue: deque[tuple[str, str, int]] = deque([(source_kind, source_id, 0)])
        while queue and len(visited) < max_nodes:
            kind, eid, depth = queue.popleft()
            if depth >= max_depth:
                continue
            rows = self._ws.db.query_all(
                "SELECT * FROM provenance_edges WHERE source_kind = ? AND source_id = ?",
                (kind, eid),
            )
            for r in rows:
                edges_out.append(dict(r))
                dst = (str(r["target_kind"]), str(r["target_id"]))
                if dst not in visited and len(visited) < max_nodes:
                    visited.add(dst)
                    queue.append((dst[0], dst[1], depth + 1))
        return edges_out

    def run_lineage(self, run_id: str) -> dict[str, Any]:
        """Return bounded provenance summary, fingerprints, and edges for a run."""
        run_row = self._ws.db.query_one("SELECT * FROM runs WHERE run_id = ?", (run_id,))
        if run_row is None:
            return {"found": False, "run_id": run_id}
        node_runs = [
            dict(r)
            for r in self._ws.db.query_all(
                "SELECT * FROM node_runs WHERE run_id = ? ORDER BY node_id ASC", (run_id,)
            )
        ]
        run_dict = dict(run_row)
        return {
            "found": True,
            "run_id": run_id,
            "workflow_id": run_dict["workflow_id"],
            "workflow_revision": run_dict["workflow_revision"],
            "state": run_dict["state"],
            "recovered_from_run_id": run_dict["recovered_from_run_id"],
            "fingerprints": compute_reproducibility_fingerprint(run_dict, node_runs),
            "ancestors": self.ancestors("run", run_id),
            "descendants": self.descendants("run", run_id),
        }
