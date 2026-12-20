"""Transactional SQLite metadata database wrapper."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from ewe.diagnostics.models import ErrorCode
from ewe.exceptions import EweError
from ewe.storage.migrations import apply_migrations, get_current_schema_version
from ewe.version import DB_SCHEMA_VERSION


class MetadataDatabase:
    """Parameterized SQLite metadata catalog with foreign keys and WAL durability."""

    def __init__(self, db_path: Path, *, read_only: bool = False) -> None:
        self._path = db_path
        self._read_only = read_only
        if read_only:
            uri = f"{db_path.resolve().as_uri()}?mode=ro"
            self._conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
        else:
            self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON;")
        if not read_only:
            self._conn.execute("PRAGMA journal_mode = WAL;")
            self._conn.execute("PRAGMA synchronous = FULL;")
            apply_migrations(self._conn)
        else:
            ver = get_current_schema_version(self._conn)
            if ver == 0 or ver > DB_SCHEMA_VERSION:
                self._conn.close()
                raise EweError(
                    f"Unsupported or uninitialized database schema version {ver}.",
                    code=ErrorCode.INVALID_WORKFLOW,
                )

    @property
    def path(self) -> Path:
        return self._path

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Execute a block inside an explicit SQLite transaction."""
        if self._read_only:
            raise EweError(
                "Cannot start write transaction on read-only workspace.",
                code=ErrorCode.INVALID_WORKFLOW,
            )
        try:
            self._conn.execute("BEGIN IMMEDIATE;")
            yield self._conn
            self._conn.commit()
        except BaseException:
            self._conn.rollback()
            raise

    def query_all(self, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        """Execute a parameterized SELECT query returning bounded rows."""
        return list(self._conn.execute(sql, params).fetchall())

    def query_one(self, sql: str, params: tuple[Any, ...] = ()) -> sqlite3.Row | None:
        """Execute a parameterized SELECT query returning one row or None."""
        row: sqlite3.Row | None = self._conn.execute(sql, params).fetchone()
        return row

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        """Execute a parameterized statement inside a transaction."""
        if self._read_only:
            raise EweError("Cannot write to read-only workspace.", code=ErrorCode.INVALID_WORKFLOW)
        with self.transaction() as conn:
            conn.execute(sql, params)

    def integrity_check(self) -> tuple[bool, list[str]]:
        """Run SQLite PRAGMA integrity_check and foreign_key_check."""
        errors: list[str] = []
        ic = self._conn.execute("PRAGMA integrity_check;").fetchall()
        for row in ic:
            val = str(row[0])
            if val.lower() != "ok":
                errors.append(f"SQLite integrity_check: {val}")
        fk = self._conn.execute("PRAGMA foreign_key_check;").fetchall()
        for row in fk:
            errors.append(f"Foreign key violation: {tuple(row)}")
        return len(errors) == 0, errors

    def backup_to(self, target_path: Path) -> None:
        """Create a consistent online backup using SQLite's documented backup API."""
        dst = sqlite3.connect(str(target_path))
        try:
            self._conn.backup(dst)
        finally:
            dst.close()

    def close(self) -> None:
        self._conn.close()
