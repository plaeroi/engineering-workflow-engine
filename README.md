# Engineering Workflow Engine (EWE)

Engineers automating repeatable analyses can start with this **experimental preview**. Build typed engineering workflows, validate dependencies and track execution failures in a local DAG runtime.

[Release notes](RELEASE_NOTES.md) · [Wider ecosystem and tested integrations](ECOSYSTEM.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Apache-2.0 license](LICENSE)

## First run and checks

From a clean checkout with Python 3.14 in an activated virtual environment with uv available, run the following commands. Use a fresh working directory for examples that write results.

~~~shell
uv sync --dev
uv run ewe workflow validate examples/example_b_aerospace_forces.json
uv run pytest -q
~~~

Registered handlers run trusted Python. Scientific operations and Studio use optional dependencies. Structural compatibility alone cannot establish physical correctness.

**Version:** `0.5.0` (Phase 05 — Visual Engineering Studio)

Engineering Workflow Engine (EWE) is a local-first, typed, reproducible scientific and engineering workflow runtime. It provides a single authoritative workflow model and execution engine shared across a Python SDK, versioned JSON workflow documents, and a local CLI.

## Implemented in 0.5.0

- **Immutable Workflow Domain Model:** `WorkflowDefinition`, `WorkflowNode`, `WorkflowEdge`, `WorkflowInputDecl`, `WorkflowOutputDecl`, with visual coordinates separated from execution semantics.
- **Strict Typed Port Contracts:** `boolean`, `integer`, `float`, `string`, `json_object`, `bounded_array`, `quantity`, `dataset`, and `artifact_ref` — rejecting `NaN`/`Infinity`, `bool`-to-number coercion, and `str`-to-number coercion.
- **Modular Scientific Operation Library:** Engineering mathematics (scalar, vector, matrix), numerical methods, statistical intelligence, ISA standard atmosphere, aerodynamics, isentropic compressible flow, fluid mechanics, thermodynamics & heat transfer, data processing, numerical verification, standalone uncertainty propagation, and visualization data descriptors.
- **Physics-Aware Contracts & Discovery:** `PortSpec` physical metadata, `SemanticValidationProvider` interface (`StandaloneStructuralSemanticProvider`), and `ewe operations describe` / `search` / `catalog`.
- **Optional Scientific Dependencies:** Core runtime requires only `pydantic`; NumPy/SciPy operations are isolated behind the `[scientific]` extra with lazy imports.
- **Iterative DAG Engine & Validator:** Deterministic Kahn's topological sorting, cycle detection with cycle path reporting, execution waves, and contract validation.
- **Deterministic Execution Planning:** Immutable `ExecutionPlan` bound to exact operation snapshots with SHA-256 semantic digests.
- **Bounded Concurrent Runtime:** `sequential`, `thread`, and Windows/Linux spawn `process` execution modes sharing one dependency-aware scheduler, `ResourceBudget`, `ExecutionPolicy`, `RetryPolicy`, and `TimeoutPolicy`.
- **Deterministic In-Memory Cache:** SHA-256 keyed, JSON-serialized `ComputationCache` with integrity verification, LRU eviction, and single-flight deduplication.
- **Computational Experiments:** Parameter sweeps (`values`, `linear`, `log`, `cartesian`, `paired`), shared-budget concurrent case execution, local finite-difference sensitivity, and declarative design-space exploration.
- **Durable Workspaces, CAS & SQLite Catalog:** Explicit `Workspace` with SHA-256 content-addressed artifact store, versioned SQLite metadata catalog, persistent computation cache, execution checkpoints, and interrupted-run recovery.
- **Provenance, Revisions & Portable Bundles:** Queryable provenance graph, reproducibility fingerprints, workflow revision diffs, scientific result comparison, and checksum-verified ZIP experiment/run bundles.
- **Versioned JSON Serialization:** Strict parsing rejecting duplicate keys, nonfinite constants, and oversized payloads, plus generated JSON Schema ([schemas/workflow-v1.schema.json](schemas/workflow-v1.schema.json)).
- **Visual Engineering Studio (Phase 05):** Optional `[studio]` FastAPI backend (`src/ewe/studio/`) and React + TypeScript + XYFlow + Plotly + Three.js + KaTeX frontend (`studio/`) providing Overview Dashboard, Visual Workflow Designer, Operation Lab, Computational Experiments, 2D/3D Scientific Visualization Studio, Live SSE Execution Monitor, Artifact & Dataset Explorer, Provenance & Comparison, and Workspace/Settings — plus Windows launchers (`Launch EWE Studio.bat`, `Launch EWE Studio Dev.bat`, `Stop EWE Studio.bat`).
- **Python SDK & `ewe` CLI:** Unified validation, planning, execution, and `ewe studio` server launch.

## Optional and experimental capabilities

Install `.[scientific]` for NumPy and SciPy operations or `.[studio]` for the local Studio backend. For frontend development use Node 24 and run `npm ci`, `npm test` and `npm run build` in `studio`. Building replaces the generated static directory. Use a disposable checkout when testing.

The experimental [ESL length provider](docs/esl-length.md) requires ESL 0.8.0 and its dependencies. Call it explicitly before submitting a workflow. The [external task interface](docs/external-task.md) accepts a handler bound by trusted host code.

## Planned and unsupported

Generic MCP, OpenFOAM, CalculiX, Gmsh and FreeCAD adapters remain planned. Arbitrary workflow code execution, automatic dimensional conversion across all operations and hostile plugin isolation are unsupported. Earlier phase roadmaps describe development history.

## Installation

```bash
# Core + development tools + optional scientific dependencies (NumPy, SciPy)
uv sync --dev

# Or install core with optional scientific extra via pip
pip install -e ".[scientific]"
```

## Quick-Start (Python SDK)

```python
from ewe import PortType, WorkflowBuilder, WorkflowEngine

builder = WorkflowBuilder("aero_quick", "Quick Aerodynamic Lift")
builder.declare_input("density", PortType.FLOAT, unit_hint="kg/m^3")
builder.declare_input("velocity", PortType.FLOAT, unit_hint="m/s")

builder.add_node("q", "aero.dynamic_pressure")
builder.bind_workflow_input("q", "density", "density")
builder.bind_workflow_input("q", "velocity", "velocity")

builder.add_node("lift", "aero.lift_force")
builder.connect("q", "dynamic_pressure", "lift", "dynamic_pressure")
builder.bind_literal("lift", "reference_area", 20.0)
builder.bind_literal("lift", "lift_coefficient", 0.5)

builder.declare_output("lift_force_n", "lift", "lift_force")

engine = WorkflowEngine()
result = engine.run(builder.build(), inputs={"density": 1.225, "velocity": 100.0})
print(result.state.value, result.outputs)
# SUCCEEDED {'lift_force_n': 61250.0}
```

## CLI Usage

```bash
ewe --version
ewe info
ewe operations list
ewe operations list --category aerospace
ewe operations describe aero.dynamic_pressure
ewe operations search atmosphere
ewe workflow validate examples/example_b_aerospace_forces.json
ewe workflow plan examples/example_b_aerospace_forces.json
ewe workflow run examples/example_b_aerospace_forces.json --mode thread --workers 4
ewe workflow run examples/example_b_aerospace_forces.json --mode process --workers 2
ewe experiment validate examples/experiments/experiment_a_velocity_sweep.json
ewe experiment run examples/experiments/experiment_a_velocity_sweep.json --mode thread --workers 4
ewe operations verify
ewe cache info
```

## Scientific & Security Limitations

- **Units:** Default port checks are structural. Optional length checks do not transform coordinate frames.
- **Security:** This release uses a trusted local execution environment. Workflow JSON is untrusted data; registered operation handlers are trusted same-process Python code. See [SECURITY.md](SECURITY.md).
- **Cancellation:** Cooperative cancellation takes effect between operations and cannot interrupt an already-running synchronous numerical function.

## Documentation & Licensing

- [Architecture Decision Record (ADR-001)](docs/architecture/ADR-001-ewe-niche-and-differentiation.md)
- [Phase 01 Architecture](docs/architecture/PHASE1-ARCHITECTURE.md)
Owner-controlled source is licensed under the [Apache License 2.0](LICENSE) (SPDX-License-Identifier: Apache-2.0). Third-party materials retain their own terms. See [Studio notices](THIRD_PARTY_NOTICES.txt).

## Public preview

Experimental local release. Release checks used Windows with Python 3.14. Other platforms depend on the tested configurations for each component. Registered Python operations are trusted. Scientific operations and Studio require their documented extras.

After installing development dependencies, run `python -m pytest` from the repository root. See [license](LICENSE), [contributing](CONTRIBUTING.md) and [security reporting](SECURITY.md).
