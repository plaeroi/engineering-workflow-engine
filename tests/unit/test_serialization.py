"""Unit tests for JSON workflow serialization and semantic digest stability."""

from __future__ import annotations

from pathlib import Path

import pytest

from ewe import (
    NodePosition,
    ResourceLimitError,
    ResourceLimits,
    SerializationError,
    WorkflowBuilder,
    WorkflowVisualMetadata,
    compute_semantic_digest,
)
from ewe.serialization import dump_workflow_json, load_workflow_json


def test_round_trip_and_digest_invariant_to_visual_positions() -> None:
    b1 = WorkflowBuilder("wf_ser", "Serialization Test")
    b1.add_node("c1", "core.constant_scalar", config={"value": 5.0}, position=(10.0, 20.0))
    b1.declare_output("out", "c1", "value")
    wf1 = b1.build()

    wf2 = wf1.model_copy(
        update={
            "visual": WorkflowVisualMetadata(node_positions={"c1": NodePosition(x=999.0, y=-420.0)})
        }
    )
    assert compute_semantic_digest(wf1) == compute_semantic_digest(wf2)

    raw = dump_workflow_json(wf1)
    reloaded = load_workflow_json(raw)
    assert reloaded == wf1
    assert compute_semantic_digest(reloaded) == compute_semantic_digest(wf1)


def test_reject_malformed_duplicate_keys_nonfinite_and_unsupported_version() -> None:
    with pytest.raises(SerializationError):
        load_workflow_json("{bad json")

    dup_keys = '{"workflow_id": "a", "workflow_id": "b", "name": "x", "schema_version": "1.0.0"}'
    with pytest.raises(SerializationError):
        load_workflow_json(dup_keys)

    nan_json = (
        '{"workflow_id": "a", "name": "x", "schema_version": "1.0.0", "metadata": {"v": NaN}}'
    )
    with pytest.raises(SerializationError):
        load_workflow_json(nan_json)

    inf_json = (
        '{"workflow_id": "a", "name": "x", "schema_version": "1.0.0", "metadata": {"v": Infinity}}'
    )
    with pytest.raises(SerializationError):
        load_workflow_json(inf_json)

    bad_ver = '{"workflow_id": "a", "name": "x", "schema_version": "9.9.9"}'
    with pytest.raises(SerializationError):
        load_workflow_json(bad_ver)


def test_reject_oversized_workflow_json() -> None:
    limits = ResourceLimits(max_serialized_bytes=256)
    huge = '{"workflow_id": "a", "name": "' + ("x" * 500) + '", "schema_version": "1.0.0"}'
    with pytest.raises(ResourceLimitError):
        load_workflow_json(huge, limits=limits)


def test_example_json_files_load_cleanly() -> None:
    examples_dir = Path(__file__).resolve().parents[2] / "examples"
    for name in (
        "example_a_math_pipeline.json",
        "example_b_aerospace_forces.json",
        "example_c_failure_propagation.json",
    ):
        wf = load_workflow_json((examples_dir / name).read_text(encoding="utf-8"))
        assert wf.workflow_id
