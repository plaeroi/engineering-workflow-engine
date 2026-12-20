# EWE Phase 01 Architecture

## 1. Authoritative Workflow Model (`ewe.models`)

`WorkflowDefinition` is an immutable Pydantic v2 model (`frozen=True`, `extra="forbid"`).
Visual presentation data (`WorkflowVisualMetadata`, node coordinates, viewport) is stored separately from semantic graph data and is excluded from `compute_semantic_digest()`.

## 2. Typed Port Contracts (`ewe.contracts`)

Phase 1 supports:
- `boolean`, `integer`, `float`, `string`, `json_object`, `bounded_array`
- `quantity` (`QuantityValue`), `dataset` (`DatasetDescriptor`), `artifact_ref` (`ArtifactReference`)

Validation rules:
- Missing inputs (`MISSING`) are distinguished from explicit `null` (`None`).
- Booleans are rejected for `integer`, `float`, and `bounded_array` elements.
- Strings are never silently parsed into numbers.
- Nonfinite floats (`NaN`, `Infinity`, `-Infinity`) are rejected everywhere.
- `QuantityValue` performs **structural validation only** in Phase 1; unit strings are not claimed to be physically valid until an ESL provider is integrated.

## 3. Operation Contracts & Registry (`ewe.registry`)

Operations are registered by trusted Python code with `(operation_id, version)`, `OperationCategory`, `SideEffectClass`, `DeterminismLevel`, `PortSpec` inputs/outputs, and optional Pydantic `config_model`.
Phase 1 enforces a **pure-computation policy**: only `SideEffectClass.PURE_COMPUTATION` operations are accepted for execution.

## 4. Graph Engine & Validation (`ewe.graph`, `ewe.validation`)

`WorkflowGraph` uses iterative algorithms (no unbounded recursion):
- Kahn's algorithm with min-heap lexicographical tie-breaking for deterministic topological ordering.
- Iterative 3-color DFS for cycle path reporting.
- Iterative BFS for ancestors, descendants, execution waves, and connected components.

`validate_workflow` checks schema version, resource bounds, graph acyclicity, operation resolution, pure side-effect policy, config schemas, port compatibility, single-connection input port rules, conflicting bindings, and required inputs.

## 5. Execution Planning (`ewe.planning`)

`compile_execution_plan` validates the workflow, binds each `PlannedNode` to the exact `RegisteredOperation` snapshot (preventing silent operation replacement between planning and execution), and computes a SHA-256 `semantic_digest` over canonical UTF-8 JSON (`canonical_json_bytes`).

## 6. Runtime Lifecycle & Provenance (`ewe.runtime`, `ewe.provenance`)

- Explicit `WorkflowState` and `NodeState` transition tables reject illegal transitions and protect terminal states.
- `EventCollector` emits monotonically sequenced `ExecutionEvent` records with UTC timestamps, bounded by `max_retained_events`.
- Elapsed durations are measured using `time.monotonic()`.
- `CancellationToken` provides cooperative cancellation between operation boundaries.
- Every run produces a `ProvenanceRecord` capturing workflow/plan/run IDs, semantic digest, input/output SHA-256 digests, Python/platform metadata, scientific assumptions, and final status without recording environment secrets.

## 7. Future Extension Boundaries (ESL & Open Engineering MCP)

EWE Phase 1 defines clean separation points without inventing private APIs for external projects:
- **ESL Boundary:** Future dimensional and reference-frame validators can hook into `are_ports_compatible` and `QuantityValue` validation without altering `WorkflowDefinition`.
- **Open Engineering MCP Boundary:** Future external application adapters can register as `OperationCategory.EXTERNAL_INTEGRATION` with `SideEffectClass.EXTERNAL_INTERACTION` once Phase 3/6 permission-aware execution policies are implemented.
