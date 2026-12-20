"""Workflow revision structural diff and scientific result comparison."""

from __future__ import annotations

import math
from typing import Any

from ewe.contracts.immutability import thaw_value
from ewe.models.workflow import WorkflowDefinition


def diff_workflows(
    baseline: WorkflowDefinition,
    modified: WorkflowDefinition,
) -> dict[str, Any]:
    """Compute a structured machine-readable diff between two WorkflowDefinitions."""
    b_nodes = {n.node_id: n for n in baseline.nodes}
    m_nodes = {n.node_id: n for n in modified.nodes}

    added_nodes = sorted(set(m_nodes) - set(b_nodes))
    removed_nodes = sorted(set(b_nodes) - set(m_nodes))
    common_nodes = sorted(set(b_nodes) & set(m_nodes))

    modified_configs: list[dict[str, Any]] = []
    changed_op_versions: list[dict[str, Any]] = []
    for nid in common_nodes:
        bn, mn = b_nodes[nid], m_nodes[nid]
        if bn.operation_id != mn.operation_id or bn.operation_version != mn.operation_version:
            changed_op_versions.append(
                {
                    "node_id": nid,
                    "baseline": f"{bn.operation_id}@{bn.operation_version}",
                    "modified": f"{mn.operation_id}@{mn.operation_version}",
                }
            )
        b_cfg = thaw_value(bn.config)
        m_cfg = thaw_value(mn.config)
        b_bind = {k: v.model_dump(mode="json") for k, v in bn.input_bindings.items()}
        m_bind = {k: v.model_dump(mode="json") for k, v in mn.input_bindings.items()}
        if b_cfg != m_cfg or b_bind != m_bind:
            modified_configs.append(
                {
                    "node_id": nid,
                    "config_changed": b_cfg != m_cfg,
                    "bindings_changed": b_bind != m_bind,
                }
            )

    b_edges = {(e.source_node, e.source_port, e.target_node, e.target_port) for e in baseline.edges}
    m_edges = {(e.source_node, e.source_port, e.target_node, e.target_port) for e in modified.edges}

    from ewe.planning.canonical import compute_semantic_digest

    b_digest = compute_semantic_digest(baseline)
    m_digest = compute_semantic_digest(modified)
    visual_changed = baseline.visual != modified.visual

    return {
        "baseline_workflow_id": baseline.workflow_id,
        "modified_workflow_id": modified.workflow_id,
        "baseline_revision": baseline.revision,
        "modified_revision": modified.revision,
        "semantic_digest_changed": b_digest != m_digest,
        "visual_changed": visual_changed,
        "added_nodes": added_nodes,
        "removed_nodes": removed_nodes,
        "modified_node_configs": modified_configs,
        "changed_operation_versions": changed_op_versions,
        "added_edges": [
            {"source_node": e[0], "source_port": e[1], "target_node": e[2], "target_port": e[3]}
            for e in sorted(m_edges - b_edges)
        ],
        "removed_edges": [
            {"source_node": e[0], "source_port": e[1], "target_node": e[2], "target_port": e[3]}
            for e in sorted(b_edges - m_edges)
        ],
        "inputs_changed": [i.model_dump(mode="json") for i in baseline.inputs]
        != [i.model_dump(mode="json") for i in modified.inputs],
        "outputs_changed": [o.model_dump(mode="json") for o in baseline.outputs]
        != [o.model_dump(mode="json") for o in modified.outputs],
    }


def compare_results(
    baseline_outputs: dict[str, Any],
    modified_outputs: dict[str, Any],
    *,
    baseline_units: dict[str, str] | None = None,
    modified_units: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Compare compatible scientific outputs, reporting INSUFFICIENT_CONTEXT on unit conflicts."""
    b_units = baseline_units or {}
    m_units = modified_units or {}
    comparisons: dict[str, dict[str, Any]] = {}
    all_keys = sorted(set(baseline_outputs) | set(modified_outputs))

    for key in all_keys:
        if key not in baseline_outputs or key not in modified_outputs:
            comparisons[key] = {
                "status": "MISSING_IN_ONE",
                "in_baseline": key in baseline_outputs,
                "in_modified": key in modified_outputs,
            }
            continue

        bu = b_units.get(key)
        mu = m_units.get(key)
        if bu is not None and mu is not None and bu != mu:
            comparisons[key] = {
                "status": "INSUFFICIENT_CONTEXT",
                "reason": f"Unit mismatch ('{bu}' vs '{mu}') without ESL unit conversion.",
            }
            continue

        bv = baseline_outputs[key]
        mv = modified_outputs[key]
        if (
            not isinstance(bv, bool)
            and not isinstance(mv, bool)
            and isinstance(bv, int | float)
            and isinstance(mv, int | float)
        ):
            abs_diff = abs(float(mv) - float(bv))
            rel_diff = abs_diff / abs(float(bv)) if float(bv) != 0.0 else None
            comparisons[key] = {
                "status": "COMPARED",
                "type": "scalar",
                "baseline": float(bv),
                "modified": float(mv),
                "absolute_difference": abs_diff,
                "relative_difference": rel_diff,
            }
        elif isinstance(bv, list) and isinstance(mv, list) and len(bv) == len(mv):
            try:
                diffs = [abs(float(m) - float(b)) for b, m in zip(bv, mv, strict=True)]
                comparisons[key] = {
                    "status": "COMPARED",
                    "type": "array",
                    "length": len(diffs),
                    "l2_difference": math.hypot(*diffs),
                    "linf_difference": max(diffs) if diffs else 0.0,
                }
            except (TypeError, ValueError):
                comparisons[key] = {
                    "status": "EQUAL" if bv == mv else "DIFFERENT",
                    "type": "list",
                }
        else:
            comparisons[key] = {
                "status": "EQUAL" if bv == mv else "DIFFERENT",
                "type": type(bv).__name__,
            }

    return {"comparisons": comparisons}
