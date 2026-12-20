"""Canonical JSON representation and SHA-256 semantic digest helpers.

Scope: Produces deterministic UTF-8 JSON bytes for EWE Python dicts/lists/primitives
using sorted object keys and compact separators with allow_nan=False. This is a
documented EWE-internal canonicalization and does not claim full RFC 8785 JCS
float-formatting compliance across arbitrary IEEE-754 edge cases.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from ewe.contracts.immutability import thaw_value
from ewe.models.workflow import WorkflowDefinition


def canonical_json_bytes(data: Any) -> bytes:
    """Serialize JSON-compatible data into deterministic compact UTF-8 bytes."""
    return json.dumps(
        data,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def sha256_canonical(data: Any) -> str:
    """Compute SHA-256 hex digest of canonical JSON bytes."""
    return hashlib.sha256(canonical_json_bytes(data)).hexdigest()


def semantic_workflow_payload(workflow: WorkflowDefinition) -> dict[str, Any]:
    """Extract the semantic, non-visual representation of a WorkflowDefinition."""
    sorted_nodes = sorted(
        (
            {
                "node_id": n.node_id,
                "operation_id": n.operation_id,
                "operation_version": n.operation_version,
                "display_name": n.display_name,
                "config": thaw_value(n.config),
                "input_bindings": {
                    k: v.model_dump(mode="json") for k, v in sorted(n.input_bindings.items())
                },
                "metadata": thaw_value(n.metadata),
            }
            for n in workflow.nodes
        ),
        key=lambda item: str(item["node_id"]),
    )

    sorted_edges = sorted(
        (e.model_dump(mode="json") for e in workflow.edges),
        key=lambda item: (
            str(item["source_node"]),
            str(item["source_port"]),
            str(item["target_node"]),
            str(item["target_port"]),
        ),
    )

    sorted_inputs = sorted(
        (i.model_dump(mode="json") for i in workflow.inputs),
        key=lambda item: str(item["name"]),
    )

    sorted_outputs = sorted(
        (o.model_dump(mode="json") for o in workflow.outputs),
        key=lambda item: str(item["name"]),
    )

    return {
        "workflow_id": workflow.workflow_id,
        "name": workflow.name,
        "description": workflow.description,
        "schema_version": workflow.schema_version,
        "revision": workflow.revision,
        "nodes": sorted_nodes,
        "edges": sorted_edges,
        "inputs": sorted_inputs,
        "outputs": sorted_outputs,
        "metadata": thaw_value(workflow.metadata),
        "tags": sorted(workflow.tags),
    }


def compute_semantic_digest(workflow: WorkflowDefinition) -> str:
    """Compute a deterministic SHA-256 digest of a workflow's execution semantics."""
    return sha256_canonical(semantic_workflow_payload(workflow))
