# Changelog

All notable changes to Engineering Workflow Engine (EWE) will be documented in this file.

## [0.5.0] - 2026-12-12

### Added — Phase 05 Visual Engineering Studio
- **FastAPI Studio Backend (`ewe.studio`):** Optional `[studio]` extra (`fastapi`, `uvicorn`) with loopback-only default binding, `X-EWE-Token` / Bearer / SSE `?token=` authentication, strict `Host`/`Origin` validation, bounded request body size, and SSE event streaming with replay & heartbeat.
- **9 Coordinated Visual Workspaces (`studio/`):** Overview Dashboard, Visual Workflow Designer (XYFlow), Scientific Operation Laboratory (KaTeX), Computational Experiments, Scientific Visualization Studio (2D Plotly + 3D Three.js), Live Execution Monitor, Artifact & Dataset Explorer, Provenance & Baseline Comparison, and Workspace/Settings.
- **Phase 4 Integrity Closure:** `compute_implementation_identity()` now hashes `co_code` and `co_consts` for reliable handler code-change invalidation across `node_runs`, persistent cache, and interrupted-run recovery.
- **CLI & Windows Launchers:** `ewe studio` CLI subcommand and `Launch EWE Studio.bat`, `Launch EWE Studio Dev.bat`, `Stop EWE Studio.bat`.

## [0.4.0] - 2026-12-12

### Added — Phase 04 Scientific Data, Artifact Infrastructure and Reproducibility
- **Local Workspace & Single-Writer Locking:** `Workspace.init`, `Workspace.open` (`READ_ONLY`, `SINGLE_WRITER` via exclusive `.writer.lock`), `StorageLimits`, and `verify_integrity()`.
- **Artifact Contracts & Safe Codecs:** `ArtifactMetadata`, `ArtifactCategory`, `ScientificDatasetSchema`, canonical JSON, UTF-8 CSV (preserving missing cells as `None`), and `.npy` with `allow_pickle=False` and pre-load header checks.
- **Content-Addressed Storage & SQLite Catalog:** `ContentAddressedStore` (SHA-256 staging + `os.fsync` + atomic `os.replace`), `MetadataDatabase` (WAL mode, `PRAGMA foreign_keys = ON`, `sqlite3.Connection.backup`), and versioned `apply_migrations`.
- **Durable Runs, Persistent Cache, Checkpoints & Recovery:** `RunPersistenceCoordinator`, `PersistentComputationCache`, `CheckpointManager`, `inspect_interrupted_runs`, and `recover_run` with upstream dependency invalidation.
- **Experiment Persistence, Provenance, Revisions & Bundles:** `run_persisted_experiment`, `resume_persisted_experiment`, `ProvenanceGraphQuery`, `compute_reproducibility_fingerprint`, `diff_workflows`, `compare_results`, `export_run_bundle`/`inspect_bundle`/`import_bundle`, and conservative `garbage_collect`.
- **SDK & CLI:** `WorkflowEngine(workspace=...)`, `ewe workspace`, `ewe runs`, `ewe artifacts`, `ewe experiments`, `ewe provenance`, `ewe storage`, and `ewe bundle` commands.

## [0.3.0] - 2026-12-12

### Added — Phase 03 Advanced Execution and Computational Experiment Runtime
- Deep recursive immutability (`freeze_value`), dependency-aware scheduler, `sequential`/`thread`/`process` backends, `ComputationCache` with single-flight, parameter sweeps, local sensitivity, and 131/131 verification matrix.

## [0.2.0] - 2026-12-12

### Added — Phase 02 Scientific Computation Intelligence
- Modular scientific operation library (131 operations), optional `[scientific]` extra, physics-aware `PortSpec` & `SemanticValidationProvider`, and Templates A–F.

## [0.1.0] - 2026-12-12

### Added — Phase 01 Foundational Workflow Runtime
- Authoritative `WorkflowDefinition`, `OperationRegistry`, `WorkflowGraph`, `ExecutionPlan`, sequential runtime, provenance, SDK, and CLI.
