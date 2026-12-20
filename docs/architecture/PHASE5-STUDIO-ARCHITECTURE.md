# Phase 05 — Visual Engineering Studio Architecture

## Three-Layer Architecture

1. **Layer A — Scientific Core (`src/ewe/`)**
   Remains the sole authority for `WorkflowDefinition`, `OperationRegistry`, DAG validation, `ExecutionPlan`, `execute_plan`, `ComputationCache`, `ContentAddressedStore`, SQLite metadata, and `ProvenanceGraphQuery`. Core-only installations require only `pydantic`.

2. **Layer B — Local Application API (`src/ewe/studio/`)**
   Isolated behind `[project.optional-dependencies] studio = ["fastapi>=0.115,<1.0", "uvicorn>=0.32,<1.0"]`.
   - `security.py`: Loopback `Host`/`Origin` enforcement, constant-time `X-EWE-Token` / Bearer / SSE query-token verification, bounded request body middleware.
   - `manager.py`: Bounded `StudioRunManager` coordinating `WorkflowEngine`, background run threads, SSE event queues with sequence replay, and explicit `Workspace` lifecycle.
   - `app.py`: Typed FastAPI REST + SSE endpoints and optional static bundle serving from `src/ewe/studio/static`.

3. **Layer C — Interactive Frontend (`studio/`)**
   React 18 + TypeScript + Vite + Tailwind CSS + XYFlow + Plotly + Three.js (`@react-three/fiber` & `@react-three/drei`) + KaTeX.
   - Maps bidirectionally to `WorkflowDefinition` via `workflowToFlow` and `flowToWorkflow` while keeping `WorkflowVisualMetadata` strictly separate from `compute_semantic_digest()`.
   - Never fabricates scientific solver fields or silently recomputes authoritative results.
