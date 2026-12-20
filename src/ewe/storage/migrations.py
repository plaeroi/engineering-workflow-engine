"""Versioned SQLite schema migrations for EWE metadata catalogs."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime

from ewe.diagnostics.models import ErrorCode
from ewe.exceptions import EweError
from ewe.version import DB_SCHEMA_VERSION

_SCHEMA_V1 = """
CREATE TABLE IF NOT EXISTS workspace_metadata (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    description TEXT NOT NULL,
    applied_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS workflows (
    workflow_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    created_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS workflow_revisions (
    workflow_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    schema_version TEXT NOT NULL,
    semantic_digest TEXT NOT NULL,
    definition_json TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    PRIMARY KEY (workflow_id, revision),
    FOREIGN KEY (workflow_id) REFERENCES workflows(workflow_id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS operation_identities (
    operation_id TEXT NOT NULL,
    operation_version TEXT NOT NULL,
    implementation_digest TEXT NOT NULL,
    spec_json TEXT NOT NULL,
    PRIMARY KEY (operation_id, operation_version, implementation_digest)
);

CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    workflow_id TEXT NOT NULL,
    workflow_revision INTEGER NOT NULL,
    semantic_digest TEXT NOT NULL,
    plan_id TEXT NOT NULL,
    execution_mode TEXT NOT NULL,
    policy_json TEXT NOT NULL,
    inputs_json TEXT NOT NULL,
    outputs_json TEXT NOT NULL DEFAULT '{}',
    state TEXT NOT NULL,
    runtime_version TEXT NOT NULL,
    python_version TEXT NOT NULL,
    platform_system TEXT NOT NULL,
    platform_machine TEXT NOT NULL,
    started_at_utc TEXT NOT NULL,
    completed_at_utc TEXT,
    duration_seconds REAL,
    recovered_from_run_id TEXT,
    diagnostics_json TEXT NOT NULL DEFAULT '[]',
    provenance_json TEXT NOT NULL DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_runs_workflow ON runs(workflow_id, workflow_revision);
CREATE INDEX IF NOT EXISTS idx_runs_state ON runs(state);

CREATE TABLE IF NOT EXISTS node_runs (
    run_id TEXT NOT NULL,
    node_id TEXT NOT NULL,
    operation_id TEXT NOT NULL,
    operation_version TEXT NOT NULL,
    implementation_digest TEXT NOT NULL,
    attempt INTEGER NOT NULL DEFAULT 1,
    worker_backend TEXT NOT NULL,
    state TEXT NOT NULL,
    cache_status TEXT NOT NULL DEFAULT 'miss',
    input_digests_json TEXT NOT NULL DEFAULT '{}',
    output_digests_json TEXT NOT NULL DEFAULT '{}',
    outputs_json TEXT NOT NULL DEFAULT '{}',
    diagnostics_json TEXT NOT NULL DEFAULT '[]',
    started_at_utc TEXT,
    completed_at_utc TEXT,
    duration_seconds REAL,
    PRIMARY KEY (run_id, node_id),
    FOREIGN KEY (run_id) REFERENCES runs(run_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS execution_events (
    run_id TEXT NOT NULL,
    sequence INTEGER NOT NULL,
    event_id TEXT NOT NULL UNIQUE,
    node_id TEXT,
    event_type TEXT NOT NULL,
    timestamp_utc TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    PRIMARY KEY (run_id, sequence),
    FOREIGN KEY (run_id) REFERENCES runs(run_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS artifacts (
    artifact_id TEXT PRIMARY KEY,
    content_digest TEXT NOT NULL,
    hash_algorithm TEXT NOT NULL,
    format_version TEXT NOT NULL,
    category TEXT NOT NULL,
    media_type TEXT NOT NULL,
    byte_size INTEGER NOT NULL,
    quantity_kind TEXT,
    unit TEXT,
    reference_frame TEXT,
    shape_json TEXT,
    dtype TEXT,
    producer_operation_id TEXT,
    producer_operation_version TEXT,
    run_id TEXT,
    node_id TEXT,
    scientific_metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at_utc TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_artifacts_digest ON artifacts(content_digest);
CREATE INDEX IF NOT EXISTS idx_artifacts_run ON artifacts(run_id);

CREATE TABLE IF NOT EXISTS artifact_references (
    ref_id INTEGER PRIMARY KEY AUTOINCREMENT,
    artifact_id TEXT NOT NULL,
    content_digest TEXT NOT NULL,
    owner_kind TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    FOREIGN KEY (artifact_id) REFERENCES artifacts(artifact_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_art_refs_digest ON artifact_references(content_digest);

CREATE TABLE IF NOT EXISTS cache_entries (
    cache_key TEXT PRIMARY KEY,
    operation_id TEXT NOT NULL,
    operation_version TEXT NOT NULL,
    implementation_digest TEXT NOT NULL,
    cache_format_version TEXT NOT NULL,
    python_version TEXT NOT NULL,
    output_artifact_id TEXT NOT NULL,
    output_content_digest TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    last_accessed_at_utc TEXT NOT NULL,
    hit_count INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (output_artifact_id) REFERENCES artifacts(artifact_id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS checkpoints (
    checkpoint_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    workflow_id TEXT NOT NULL,
    workflow_revision INTEGER NOT NULL,
    semantic_digest TEXT NOT NULL,
    checkpoint_format_version TEXT NOT NULL,
    python_version TEXT NOT NULL,
    completed_nodes_json TEXT NOT NULL,
    node_states_json TEXT NOT NULL,
    output_artifact_map_json TEXT NOT NULL,
    integrity_digest TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES runs(run_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_checkpoints_run ON checkpoints(run_id, created_at_utc);

CREATE TABLE IF NOT EXISTS experiments (
    experiment_id TEXT PRIMARY KEY,
    revision INTEGER NOT NULL DEFAULT 1,
    name TEXT NOT NULL,
    workflow_id TEXT NOT NULL,
    definition_json TEXT NOT NULL,
    total_cases INTEGER NOT NULL,
    state TEXT NOT NULL,
    summary_json TEXT NOT NULL DEFAULT '{}',
    created_at_utc TEXT NOT NULL,
    completed_at_utc TEXT
);

CREATE TABLE IF NOT EXISTS experiment_cases (
    experiment_id TEXT NOT NULL,
    case_index INTEGER NOT NULL,
    case_id TEXT NOT NULL,
    parameters_json TEXT NOT NULL,
    state TEXT NOT NULL,
    run_id TEXT,
    outputs_json TEXT NOT NULL DEFAULT '{}',
    feasible INTEGER,
    diagnostics_json TEXT NOT NULL DEFAULT '[]',
    duration_seconds REAL,
    PRIMARY KEY (experiment_id, case_index),
    FOREIGN KEY (experiment_id) REFERENCES experiments(experiment_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS provenance_edges (
    edge_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_kind TEXT NOT NULL,
    source_id TEXT NOT NULL,
    relation TEXT NOT NULL,
    target_kind TEXT NOT NULL,
    target_id TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at_utc TEXT NOT NULL,
    UNIQUE (source_kind, source_id, relation, target_kind, target_id)
);

CREATE INDEX IF NOT EXISTS idx_prov_src ON provenance_edges(source_kind, source_id);
CREATE INDEX IF NOT EXISTS idx_prov_dst ON provenance_edges(target_kind, target_id);
"""

MIGRATIONS: dict[int, tuple[str, str]] = {
    1: ("Initial Phase 04 metadata catalog schema", _SCHEMA_V1),
}


def get_current_schema_version(conn: sqlite3.Connection) -> int:
    """Return highest applied schema migration version, or 0 if uninitialized."""
    cur = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
    )
    if cur.fetchone() is None:
        return 0
    row = conn.execute("SELECT COALESCE(MAX(version), 0) FROM schema_migrations").fetchone()
    return int(row[0]) if row is not None else 0


def apply_migrations(conn: sqlite3.Connection) -> int:
    """Apply pending monotonic migrations transactionally; reject unsupported future versions."""
    current = get_current_schema_version(conn)
    if current > DB_SCHEMA_VERSION:
        raise EweError(
            f"Unsupported database schema version {current} (max supported: {DB_SCHEMA_VERSION}).",
            code=ErrorCode.INVALID_WORKFLOW,
        )

    for version in sorted(MIGRATIONS):
        if version <= current:
            continue
        description, sql = MIGRATIONS[version]
        try:
            with conn:
                conn.executescript(sql)
                conn.execute(
                    "INSERT INTO schema_migrations (version, description, applied_at_utc) "
                    "VALUES (?, ?, ?)",
                    (version, description, datetime.now(UTC).isoformat()),
                )
        except sqlite3.Error as exc:
            raise EweError(
                f"Database migration v{version} failed: {exc}",
                code=ErrorCode.INTERNAL_ERROR,
            ) from exc
    return get_current_schema_version(conn)
