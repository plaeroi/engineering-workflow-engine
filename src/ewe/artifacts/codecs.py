"""Safe, bounded, pickle-free artifact codecs (JSON, UTF-8 CSV, and optional NumPy)."""

from __future__ import annotations

import csv
import io
import json
from typing import Any

from ewe.contracts.immutability import thaw_value
from ewe.contracts.limits import DEFAULT_RESOURCE_LIMITS
from ewe.diagnostics.models import ErrorCode
from ewe.exceptions import ResourceLimitError, SerializationError
from ewe.planning.canonical import canonical_json_bytes
from ewe.serialization.json_io import _reject_duplicate_keys, _reject_nonfinite_constant


def encode_canonical_json(data: Any) -> bytes:
    """Encode JSON-compatible data deterministically without NaN/Infinity."""
    return canonical_json_bytes(thaw_value(data))


def decode_strict_json(raw: bytes, *, max_bytes: int = 33_554_432) -> Any:
    """Decode UTF-8 JSON rejecting duplicate keys, NaN/Infinity, and oversized payloads."""
    if len(raw) > max_bytes:
        raise ResourceLimitError(f"JSON artifact ({len(raw)} bytes) exceeds max_bytes={max_bytes}.")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SerializationError("Artifact JSON is not valid UTF-8.") from exc
    try:
        return json.loads(
            text,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_nonfinite_constant,
        )
    except SerializationError:
        raise
    except json.JSONDecodeError as exc:
        raise SerializationError(
            f"Malformed artifact JSON at line {exc.lineno}, column {exc.colno}."
        ) from exc


def encode_csv_dataset(columns: dict[str, list[Any]]) -> bytes:
    """Encode a columnar dataset to UTF-8 CSV, preserving missing values as empty cells."""
    if not columns:
        raise SerializationError("Cannot encode empty dataset columns to CSV.")
    col_names = list(columns.keys())
    row_count = len(columns[col_names[0]])
    for name in col_names:
        if len(columns[name]) != row_count:
            raise SerializationError(f"Column '{name}' length mismatch in CSV encoding.")

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(col_names)
    for r in range(row_count):
        row = ["" if columns[c][r] is None else str(columns[c][r]) for c in col_names]
        writer.writerow(row)
    return buf.getvalue().encode("utf-8")


def decode_csv_dataset(
    raw: bytes,
    *,
    max_bytes: int = 33_554_432,
    max_rows: int = DEFAULT_RESOURCE_LIMITS.max_dataset_rows,
    max_cols: int = DEFAULT_RESOURCE_LIMITS.max_dataset_columns,
) -> dict[str, list[Any]]:
    """Decode UTF-8 CSV into columns, preserving empty cells as None (never zero)."""
    if len(raw) > max_bytes:
        raise ResourceLimitError(f"CSV artifact ({len(raw)} bytes) exceeds max_bytes={max_bytes}.")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SerializationError("CSV artifact is not valid UTF-8.") from exc

    reader = csv.reader(io.StringIO(text))
    try:
        header = next(reader)
    except StopIteration as exc:
        raise SerializationError("CSV artifact has no header row.") from exc

    if not header or len(header) > max_cols:
        raise ResourceLimitError(f"CSV column count {len(header)} exceeds limit {max_cols}.")
    if len(set(header)) != len(header):
        raise SerializationError("Duplicate column names in CSV header.")

    columns: dict[str, list[Any]] = {col: [] for col in header}
    for row_idx, row in enumerate(reader):
        if row_idx >= max_rows:
            raise ResourceLimitError(f"CSV row count exceeds max_rows={max_rows}.")
        if len(row) != len(header):
            raise SerializationError(
                f"CSV row {row_idx + 1} has {len(row)} fields; expected {len(header)}."
            )
        for col, cell in zip(header, row, strict=True):
            columns[col].append(None if cell == "" else cell)
    return columns


def encode_npy_array(arr: Any) -> bytes:
    """Safely encode a numeric NumPy array to .npy bytes (rejects object/void dtypes)."""
    try:
        import numpy as np
    except ImportError as exc:
        raise SerializationError("NumPy .npy codec requires optional 'numpy' package.") from exc

    np_arr = np.asarray(arr)
    if np_arr.dtype.hasobject or np_arr.dtype.kind in ("O", "V"):
        raise SerializationError(
            f"Unsupported NumPy dtype '{np_arr.dtype}' (object/void arrays prohibited)."
        )
    buf = io.BytesIO()
    np.save(buf, np_arr, allow_pickle=False)
    return buf.getvalue()


def decode_npy_array(
    raw: bytes,
    *,
    max_bytes: int = 33_554_432,
    max_elements: int = DEFAULT_RESOURCE_LIMITS.max_matrix_elements,
) -> Any:
    """Safely decode .npy bytes with allow_pickle=False and pre-load shape/dtype validation."""
    if len(raw) > max_bytes:
        raise ResourceLimitError(f"NPY artifact ({len(raw)} bytes) exceeds max_bytes={max_bytes}.")
    try:
        import numpy as np
        from numpy.lib import format as np_format
    except ImportError as exc:
        raise SerializationError("NumPy .npy codec requires optional 'numpy' package.") from exc

    buf = io.BytesIO(raw)
    try:
        version = np_format.read_magic(buf)
        if version == (1, 0):
            shape, _fortran, dtype = np_format.read_array_header_1_0(buf)
        elif version in ((2, 0), (3, 0)):
            shape, _fortran, dtype = np_format.read_array_header_2_0(buf)
        else:
            raise ValueError(f"Unsupported .npy format version {version}.")
    except Exception as exc:
        raise SerializationError(f"Invalid .npy header: {exc}") from exc

    if dtype.hasobject or dtype.kind in ("O", "V"):
        raise SerializationError(
            f"Rejected unsafe NumPy dtype '{dtype}' in .npy artifact.",
            code=ErrorCode.INVALID_INPUT,
        )
    total_elems = 1
    for dim in shape:
        if dim < 0:
            raise SerializationError("Negative dimension in .npy header.")
        total_elems *= dim
        if total_elems > max_elements:
            raise ResourceLimitError(
                f"NPY array element count exceeds max_elements={max_elements}."
            )

    buf.seek(0)
    return np.load(buf, allow_pickle=False)
