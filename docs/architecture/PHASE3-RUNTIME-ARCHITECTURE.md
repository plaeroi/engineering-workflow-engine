# EWE Phase 03 — Advanced Execution and Computational Experiment Runtime

**Version:** `0.3.0`

## 1. Execution Modes & Worker Backends

All three modes share the exact same `WorkflowDefinition`, `ExecutionPlan`, `resolve_node_inputs`, `validate_node_outputs`, `NodeState`/`WorkflowState` transitions, `ProvenanceRecord`, and `RuntimeMetrics`:

| Mode | Backend | Concurrency | Deadline & Cancellation |
| :--- | :--- | :--- | :--- |
| `sequential` | `SequentialWorkerBackend` | 1 node at a time | Cooperative between nodes; no forced interruption of running Python call |
| `thread` | `ThreadedWorkerBackend` | Bounded `ThreadPoolExecutor` (`max_concurrent_nodes`) | Cooperative; Python threads cannot be forcibly terminated; capacity is released only when thread finishes |
| `process` | `ProcessWorkerBackend` | Spawned child processes (`multiprocessing.get_context("spawn")`, `max_worker_processes`) | Real wall-clock deadline + `terminate()` -> grace wait -> `kill()` -> `join()` exit confirmation before releasing capacity |

## 2. Dependency-Aware Scheduler & Resource Admission

- `run_scheduled_plan` maintains `unresolved_deps` and a deterministic min-heap `ready_heap`.
- Downstream nodes are released as soon as all their own dependencies succeed (not waiting for unrelated nodes in a topological level).
- `ResourceBudget` accounts for `cpu_weight` and `estimated_memory_mb` across both single workflows and concurrent parameter-sweep cases (preventing nested worker multiplication).
- Memory limits in `ResourceBudget` are scheduling admission hints, not OS cgroup/hard RAM enforcement.
- In `process` mode, worker processes configure `OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, `MKL_NUM_THREADS`, `NUMEXPR_NUM_THREADS`, and `VECLIB_MAXIMUM_THREADS` before loading NumPy/SciPy.

## 3. Deterministic In-Memory Cache & Single-Flight

- `ComputationCache` caches only `PURE_COMPUTATION` + `DECLARED_DETERMINISTIC` operations whose outputs pass contract validation.
- Keys include `CACHE_FORMAT_VERSION`, `runtime_version`, `python_version`, `operation_id`, `operation_version`, implementation fingerprint, config, and inputs.
- Values are stored as canonical JSON (no `pickle`) with SHA-256 integrity digests and LRU eviction; reads return `copy.deepcopy` for mutable isolation.
- `get_or_compute_single_flight` deduplicates concurrent identical requests; cancelling one waiter does not cancel the leader for other waiters, and failed computations never poison the cache.

## 4. Parameter Sweeps, Sensitivity & Design-Space Exploration

- `ExperimentDefinition` supports `ValuesParameter`, `LinearRangeParameter`, `LogRangeParameter` in `CARTESIAN` or `PAIRED` mode, computing total cases before expansion and enforcing `max_cases` / `max_experiment_cases`.
- `run_experiment` shares a single `ResourceBudget` across concurrent cases, evaluates declarative `DesignConstraintSpec` and `ObjectiveSpec`, and reports `best_observed_case` (explicitly documented as the best sampled feasible case, not a proven global optimum).
- `run_local_sensitivity` computes local central/forward finite-difference sensitivities.

## 5. Deferred Capabilities (Honest Scope)

- Durable disk-backed caching and crash-recovery checkpoints (deferred to Phase 04 artifact/SQLite infrastructure).
- Conditional branching and subworkflows (deferred to avoid incompatible `1.0.0` workflow schema changes; planned for a future versioned schema).
- Distributed cluster execution, React Visual Studio (Phase 05), and external MCP/ESL adapters (Phase 06).
