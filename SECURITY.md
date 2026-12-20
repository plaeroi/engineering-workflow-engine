# Security Policy & Threat Model (Phase 01)

## Trust Boundaries

Phase 01 of Engineering Workflow Engine (EWE) is a **trusted local execution environment**:

- **Untrusted Data:** Declarative workflow JSON documents and workflow input payloads.
- **Trusted Code:** Python operation handlers registered in `OperationRegistry` by application code.

Same-process Python execution does **not** isolate malicious or buggy registered operation handlers. EWE does not claim enterprise security, sandbox isolation, or formal compliance.

## Implemented Controls (Phase 01)

1. **No Arbitrary Code Execution from Workflow Documents:** Workflow JSON may only reference registered `(operation_id, operation_version)` pairs. Import paths, shell commands, Python/JS source strings, and pickle payloads are never executed or deserialized.
2. **Pure-Computation Policy:** Phase 1 rejects operations whose `SideEffectClass` is not `PURE_COMPUTATION`.
3. **Strict JSON Parsing:** Rejects duplicate JSON keys, `NaN`/`Infinity` constants, malformed UTF-8, unsupported schema versions, and documents exceeding `max_serialized_bytes`.
4. **Strict Port & Numeric Validation:** Rejects `bool`-to-`int`/`float` coercion, `str`-to-number coercion, nonfinite floats, and payloads exceeding `max_payload_bytes` or `max_array_length`.
5. **Bounded Graph & Iterative Traversal:** Enforces `max_nodes`, `max_edges`, `max_graph_depth`, and `max_config_bytes`; uses iterative graph algorithms to prevent stack overflow from deep graphs.
6. **Operation Snapshot Binding:** Execution plans bind to exact `RegisteredOperation` snapshots to prevent silent handler substitution between planning and execution.
7. **Sanitized Diagnostics & Provenance:** Unhandled operation exceptions report only the exception class name in public events/diagnostics without raw stack traces. Provenance records store SHA-256 digests of inputs/outputs and never capture environment secrets or credentials.
8. **No Network Server or Dynamic Plugin Discovery:** Phase 1 exposes no HTTP server and performs no automatic plugin loading from untrusted directories.

## Known Limitations

- **Python Callables:** Registered operation handlers are trusted in-process Python callables. EWE binds execution plans to `RegisteredOperation` snapshots, but does not claim cryptographic integrity verification of Python function bytecode.
- **Cancellation:** Cooperative cancellation (`CancellationToken`) is checked between operation boundaries (and recorded if triggered while a node is running) and cannot forcibly interrupt an already-running synchronous Python, NumPy, or SciPy call.
- **Process-Isolated Workers:** `ProcessWorkerBackend` uses `multiprocessing.get_context("spawn")` and resolves operations exclusively from the trusted built-in `OperationRegistry`. Process separation provides execution containment and real OS process termination on deadline, **not** an OS security sandbox against malicious same-user code. Multiprocessing pipes internally serialize trusted control messages between parent and owned child processes.
- **Native Numerical Threads:** Process workers configure `OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, `MKL_NUM_THREADS`, `NUMEXPR_NUM_THREADS`, and `VECLIB_MAXIMUM_THREADS` before importing NumPy/SciPy to limit oversubscription, subject to host BLAS library support.
- **Root Finding:** Generic user-supplied expression strings are not evaluated (`eval`/`exec` are prohibited); `num.tabulated_root` operates strictly on numerical `(x, y)` arrays.
- **Storage & Archives:** `ContentAddressedStore` rejects symlinks/reparse points and path traversal; `inspect_bundle`/`import_bundle` reject absolute paths, `..` traversal, symlinks, duplicate archive entries, and ZIP expansion bombs, and never execute operations on import. SQLite WAL durability assumes a local filesystem rather than network/cloud-synced folders. Does not claim protection against malicious same-user filesystem modification or physical disk failure.
- **Visual Engineering Studio HTTP API (Phase 05):** Binds to `127.0.0.1` by default, requires per-session `X-EWE-Token` / `Authorization: Bearer` (or `?token=` for `EventSource` SSE), validates loopback `Host` and `Origin` headers to mitigate DNS rebinding and CSRF, enforces bounded JSON request body limits (`2 MiB` default), never executes arbitrary code or unrestricted filesystem browsing, and isolates `fastapi`/`uvicorn` behind the optional `[studio]` extra.

## Private disclosure on GitHub

Use **Security → Report a vulnerability** when available. If the option is unavailable, request a private contact without describing the issue publicly. Include affected versions, impact and a small synthetic reproduction. Remove credentials, local account names and proprietary model data.
