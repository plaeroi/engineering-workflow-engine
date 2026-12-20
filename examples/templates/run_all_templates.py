"""Run all Phase 2 scientific workflow templates (A-F) via the EWE Python SDK."""

from __future__ import annotations

from pathlib import Path

from ewe import WorkflowEngine, WorkflowState


def main() -> None:
    templates_dir = Path(__file__).resolve().parent
    engine = WorkflowEngine()
    for path in sorted(templates_dir.glob("template_*.json")):
        wf = engine.load_file(path)
        res = engine.run(wf)
        assert res.state == WorkflowState.SUCCEEDED, f"{path.name} failed: {res.diagnostics}"
        print(f"{path.name}: {res.state.value} -> {res.outputs}")


if __name__ == "__main__":
    main()
