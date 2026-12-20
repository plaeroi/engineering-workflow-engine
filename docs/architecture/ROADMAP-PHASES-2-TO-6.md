# EWE Future Roadmap (Phases 02–06 & R&D Candidates)

> **Important:** Nothing in this document is implemented in Phase 01 (`0.1.0`). These capabilities are planned for future phases after explicit authorization.

## Phase 02 — Scientific Operation Library
- Engineering mathematics, linear algebra, numerical integration, interpolation.
- Statistical analysis, regression, uncertainty propagation, numerical convergence.
- Atmospheric models, aerodynamics, thermodynamics, fluid mechanics, material properties.
- Dataset validation and optional ESL-powered physical semantics.
- Every operation will declare mathematical assumptions, domain bounds, and independent reference benchmarks.

## Phase 03 — Advanced Execution Runtime
- Bounded parallel execution over `execution_groups` and dependency-aware scheduling.
- Process-isolated workers, resource quotas, execution time budgets, and process-level cancellation.
- Explicit retry policies (strictly restricted to idempotent/pure operations; never automatic on uncertain external side effects).
- Content-addressed deterministic caching, parameter sweeps (Cartesian & paired), conditional execution, bounded iteration, subworkflows, checkpointing, and crash recovery.

## Phase 04 — Scientific Data and Artifact Infrastructure
- Versioned content-addressed artifact store for arrays, tabular datasets, plots, meshes, and simulation outputs.
- SQLite-backed local metadata catalog with atomic persistence and recovery semantics, keeping large binary/scientific artifacts separate from execution metadata.

## Phase 05 — Visual Engineering Studio
- React + TypeScript + Vite + React Flow/XYFlow + Three.js + Plotly.js + KaTeX frontend backed by a FastAPI server.
- The Python EWE runtime remains authoritative; the Studio consumes `ExecutionEvent` streams for real-time node state visualization without fabricating solver progress or contours.

## Phase 06 — Engineering Integrations
- Optional adapters for ESL, Open Engineering MCP, scientific Python libraries, OpenFOAM, CalculiX, Gmsh, FreeCAD, OpenMDAO, and SU2, each declaring supported versions, permissions, side-effect classes, and failure semantics.

## Long-Term R&D Candidates
- Physics-aware workflow compiler (ESL-backed).
- Scientific reproducibility fingerprint.
- Computational experiment designer.
- Engineering workflow debugger (upstream fault tracing).
- Adaptive scientific execution.
- Scientific provenance explorer and workflow comparison engine.
- Trust-bounded scientific operation marketplace.
