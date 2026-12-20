"""Security tests for Phase 4 storage, codecs, bundles, and GC."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest

from ewe import EweError, ResourceLimitError, SerializationError, Workspace
from ewe.artifacts.codecs import decode_csv_dataset, decode_npy_array
from ewe.interchange.bundles import inspect_bundle
from ewe.storage import garbage_collect, validate_sha256_digest


def test_reject_malformed_digest_and_traversal() -> None:
    for bad in ("../etc/passwd", "abc", "0" * 63 + "Z", "a/b/" + "0" * 60):
        with pytest.raises(SerializationError):
            validate_sha256_digest(bad)


def test_reject_unsafe_npy_object_dtype() -> None:
    import numpy as np

    buf = io.BytesIO()
    np.save(buf, np.array([{"a": 1}], dtype=object), allow_pickle=True)
    with pytest.raises(SerializationError):
        decode_npy_array(buf.getvalue())


def test_reject_oversized_csv() -> None:
    raw = b"a,b\n" + b"1,2\n" * 100
    with pytest.raises(ResourceLimitError):
        decode_csv_dataset(raw, max_rows=10)


def test_reject_malicious_zip_bundle_entries(tmp_path: Path) -> None:
    bad_zip = tmp_path / "traversal.zip"
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("../../evil.txt", "boom")
    with pytest.raises(SerializationError):
        inspect_bundle(bad_zip)

    dup_zip = tmp_path / "dup.zip"
    with zipfile.ZipFile(dup_zip, "w") as zf:
        zf.writestr("manifest.json", "{}")
        zf.writestr("manifest.json", "{}")
    with pytest.raises(SerializationError):
        inspect_bundle(dup_zip)


def test_gc_requires_explicit_confirm_and_sql_injection_safe(tmp_path: Path) -> None:
    with Workspace.init(tmp_path / "ws_sec") as ws:
        with pytest.raises(EweError):
            garbage_collect(ws, dry_run=False, confirm=False)

        # Parameterized SQL safely handles injection string
        row = ws.db.query_one(
            "SELECT * FROM runs WHERE run_id = ?",
            ("'; DROP TABLE runs; --",),
        )
        assert row is None
        assert ws.verify_integrity()["healthy"] is True
