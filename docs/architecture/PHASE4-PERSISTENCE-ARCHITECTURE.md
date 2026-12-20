# EWE Phase 04 — Scientific Data, Artifact Infrastructure & Reproducibility

**Version:** `0.4.0`

## 1. Local Workspace & Ownership Model

- Workspaces are explicitly initialized (`Workspace.init`) or opened (`Workspace.open`) and are never created during ordinary package imports or in-memory workflow execution.
- Layout: `workspace.json`, `metadata.sqlite3`, `artifacts/sha256/<ab>/<cd>/<digest>`, `staging/`, `exports/`, `diagnostics/`.
- **Single-Writer Ownership:** `WorkspaceAccessMode.SINGLE_WRITER` acquires an exclusive `.writer.lock` file (`O_CREAT | O_EXCL`); `READ_ONLY` opens SQLite with `?mode=ro`.

## 2. Content-Addressed Artifact Store & Safe Codecs

- SHA-256 content-addressed storage (`ContentAddressedStore`) with streaming writes to `staging/`, `flush()` + `os.fsync()`, and atomic `os.replace` publication.
- Rejects symbolic links/reparse points and path traversal; refuses to overwrite corrupt existing content.
- Safe codecs (`ewe.artifacts.codecs`): canonical JSON, UTF-8 CSV (preserving missing cells as `None`, never `0.0`), and optional NumPy `.npy` with `allow_pickle=False` and pre-load shape/dtype validation (object/void dtypes prohibited).

## 3. SQLite Metadata Catalog & Consistency Protocol

- Versioned SQLite schema (`DB_SCHEMA_VERSION = 1`) with `PRAGMA foreign_keys = ON`, `PRAGMA journal_mode = WAL`, and `PRAGMA synchronous = FULL`.
- Note on network/synchronized drives (e.g., OneDrive/SMB): SQLite WAL mode is intended for local filesystems; network/sync drives may not preserve atomic locking or WAL semantics.
- **Two-Step Consistency Protocol:** CAS artifact bytes are staged, verified, and published *before* SQLite metadata rows are committed. Database and filesystem updates are NOT a single distributed transaction; interrupted writes leave recoverable unreferenced CAS files or staging files rather than committed metadata pointing to missing/corrupt data.

## 4. Durable Cache, Checkpoints & Crash Recovery

- `PersistentComputationCache` persists eligible pure deterministic operations with verifiable module/qualname identity (excluding lambdas and local closures) into CAS + `cache_entries`.
- `CheckpointManager` writes integrity-hashed `CheckpointRecord`s referencing CAS output artifacts without duplicating large payloads.
- `recover_run` verifies checkpoint integrity, semantic digest, Python version, operation implementation digests, and upstream-to-downstream dependency validity, creating a new linked recovery run (`recovered_from_run_id`) while preserving the original interrupted run as `FAILED`.

## 5. Provenance Graph, Revisions, Bundles & GC

- `ProvenanceGraphQuery` supports bounded iterative ancestor/descendant traversal and separated reproducibility fingerprints (`workflow_identity`, `input_identity`, `environment_identity`, `result_identity`, `execution_identity`).
- `diff_workflows` and `compare_results` compare revisions and scientific outputs (reporting `INSUFFICIENT_CONTEXT` on unit mismatches).
- `export_run_bundle` / `inspect_bundle` / `import_bundle` validate ZIP entries against path traversal, symlinks, duplicate entries, expansion-ratio bombs, and SHA-256 checksums without executing any operations on import.
- `garbage_collect` conservatively preserves all artifacts referenced in `artifacts` and requires `dry_run=False, confirm=True` for deletion.
