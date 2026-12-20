"""Unit and integration tests for semantic validation boundary, discovery, CLI, and templates."""

from __future__ import annotations

from pathlib import Path

from ewe import (
    PortSpec,
    PortType,
    QuantityValue,
    SemanticValidationOutcome,
    StandaloneStructuralSemanticProvider,
    WorkflowEngine,
    WorkflowState,
)
from ewe.cli.main import main as cli_main


def test_standalone_semantic_provider_outcomes() -> None:
    provider = StandaloneStructuralSemanticProvider()

    # No physical hints -> NOT_APPLICABLE
    p_plain_a = PortSpec(name="a", port_type=PortType.FLOAT)
    p_plain_b = PortSpec(name="b", port_type=PortType.FLOAT)
    r_na = provider.validate_port_connection(p_plain_a, p_plain_b)
    assert r_na.outcome == SemanticValidationOutcome.NOT_APPLICABLE

    # Unit hints present without ESL -> INSUFFICIENT_CONTEXT (never PASS!)
    p_pa = PortSpec(name="p1", port_type=PortType.FLOAT, unit_hint="Pa")
    p_kpa = PortSpec(name="p2", port_type=PortType.FLOAT, unit_hint="kPa")
    r_ic = provider.validate_port_connection(p_pa, p_kpa)
    assert r_ic.outcome == SemanticValidationOutcome.INSUFFICIENT_CONTEXT

    # Conflicting quantity_kind -> FAIL
    p_len = PortSpec(name="l", port_type=PortType.FLOAT, quantity_kind="length")
    p_mass = PortSpec(name="m", port_type=PortType.FLOAT, quantity_kind="mass")
    r_fail = provider.validate_port_connection(p_len, p_mass)
    assert r_fail.outcome == SemanticValidationOutcome.FAIL

    # Quantity validation & unit conversion without ESL -> INSUFFICIENT_CONTEXT
    q = QuantityValue(value=10.0, unit="m/s", quantity_kind="speed")
    rq = provider.validate_quantity(q, PortSpec(name="v", port_type=PortType.FLOAT))
    assert rq.outcome == SemanticValidationOutcome.INSUFFICIENT_CONTEXT

    conv_rep, conv_val = provider.convert_unit(10.0, "m/s", "km/h")
    assert conv_rep.outcome == SemanticValidationOutcome.INSUFFICIENT_CONTEXT
    assert conv_val is None


def test_operation_discovery_and_cli() -> None:
    engine = WorkflowEngine()
    aero_ops = engine.registry.search_specs(operation_id_prefix="aero.")
    assert len(aero_ops) >= 15

    atm_ops = engine.registry.search_specs(query="atmosphere")
    assert any(op.operation_id == "aero.standard_atmosphere" for op in atm_ops)

    catalog = engine.registry.export_catalog()
    assert len(catalog) == len(engine.registry.list_specs())
    assert all("dependencies_available" in item for item in catalog)

    assert cli_main(["operations", "list", "--category", "aerospace"]) == 0
    assert cli_main(["operations", "describe", "aero.dynamic_pressure", "--json"]) == 0
    assert cli_main(["operations", "search", "atmosphere"]) == 0
    assert cli_main(["operations", "catalog"]) == 0


def test_all_scientific_workflow_templates_execute() -> None:
    templates_dir = Path(__file__).resolve().parents[2] / "examples" / "templates"
    engine = WorkflowEngine()
    template_files = sorted(templates_dir.glob("template_*.json"))
    assert len(template_files) == 6
    for path in template_files:
        wf = engine.load_file(path)
        res = engine.run(wf)
        assert res.state == WorkflowState.SUCCEEDED, f"{path.name} failed: {res.diagnostics}"
