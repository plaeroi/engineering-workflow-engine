# AGENTS.md — Repository Development Instructions

## Project Overview
Engineering Workflow Engine (`ewe`) is a local-first, typed, reproducible scientific and engineering workflow runtime in Python (`src/` layout, `pyproject.toml`, `uv`).

## Authoritative Architecture Rules
1. Maintain **one authoritative workflow model** (`ewe.models.WorkflowDefinition`) and **one authoritative runtime** (`ewe.runtime.execute_plan`). CLI and future UIs must delegate to `WorkflowEngine` / core runtime APIs.
2. Keep `WorkflowVisualMetadata` strictly separate from execution semantics and excluded from `compute_semantic_digest()`.
3. Never deserialize `pickle`, `eval`/`exec` workflow fields, or allow dynamic module imports from workflow JSON.
4. Keep graph algorithms iterative (no unbounded recursion).
5. Enforce strict port typing: never coerce `bool` to `int`/`float` or `str` to numbers, and reject nonfinite (`NaN`/`Inf`) values.
6. Do not claim dimensional/unit proof without an actual Engineering Semantic Layer (ESL) integration.

## Development Commands
```powershell
uv sync --dev
uv run ruff check .
uv run ruff format --check .
uv run mypy src
uv run pytest -q
```
