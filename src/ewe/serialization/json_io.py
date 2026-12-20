"""Versioned, bounded, strict JSON serialization for EWE workflows."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from ewe.contracts.limits import DEFAULT_RESOURCE_LIMITS, ResourceLimits
from ewe.diagnostics.models import Diagnostic, ErrorCode
from ewe.exceptions import ResourceLimitError, SerializationError
from ewe.models.workflow import WorkflowDefinition
from ewe.version import WORKFLOW_SCHEMA_VERSION


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise SerializationError(
                f"Duplicate JSON key '{key}' is not permitted.",
                code=ErrorCode.INVALID_WORKFLOW,
                diagnostic=Diagnostic(
                    code=ErrorCode.INVALID_WORKFLOW,
                    message=f"Duplicate JSON key '{key}' is not permitted.",
                    field=key,
                ),
            )
        obj[key] = value
    return obj


def _reject_nonfinite_constant(constant: str) -> Any:
    raise SerializationError(
        f"Nonfinite JSON constant '{constant}' is not permitted.",
        code=ErrorCode.INVALID_INPUT,
        diagnostic=Diagnostic(
            code=ErrorCode.INVALID_INPUT,
            message=f"Nonfinite JSON constant '{constant}' is not permitted.",
        ),
    )


def load_workflow_json(
    raw_json: str | bytes,
    *,
    limits: ResourceLimits = DEFAULT_RESOURCE_LIMITS,
) -> WorkflowDefinition:
    """Parse and strictly validate a JSON workflow document."""
    raw_bytes = raw_json.encode("utf-8") if isinstance(raw_json, str) else raw_json
    if len(raw_bytes) > limits.max_serialized_bytes:
        raise ResourceLimitError(
            f"Workflow JSON size ({len(raw_bytes)} bytes) exceeds "
            f"max_serialized_bytes={limits.max_serialized_bytes}.",
            diagnostic=Diagnostic(
                code=ErrorCode.RESOURCE_LIMIT_EXCEEDED,
                message=(
                    f"Workflow JSON size ({len(raw_bytes)} bytes) exceeds "
                    f"max_serialized_bytes={limits.max_serialized_bytes}."
                ),
            ),
        )

    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SerializationError(
            "Workflow JSON must be valid UTF-8.",
            code=ErrorCode.INVALID_WORKFLOW,
        ) from exc

    try:
        parsed = json.loads(
            text,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_nonfinite_constant,
        )
    except SerializationError:
        raise
    except json.JSONDecodeError as exc:
        raise SerializationError(
            f"Malformed workflow JSON at line {exc.lineno}, column {exc.colno}.",
            code=ErrorCode.INVALID_WORKFLOW,
            diagnostic=Diagnostic(
                code=ErrorCode.INVALID_WORKFLOW,
                message=f"Malformed workflow JSON at line {exc.lineno}, column {exc.colno}.",
            ),
        ) from exc

    if not isinstance(parsed, dict):
        raise SerializationError(
            "Workflow JSON root must be a JSON object.",
            code=ErrorCode.INVALID_WORKFLOW,
        )

    schema_ver = parsed.get("schema_version")
    if schema_ver != WORKFLOW_SCHEMA_VERSION:
        raise SerializationError(
            f"Unsupported workflow schema_version '{schema_ver}'. "
            f"Expected '{WORKFLOW_SCHEMA_VERSION}'.",
            code=ErrorCode.INVALID_WORKFLOW,
            diagnostic=Diagnostic(
                code=ErrorCode.INVALID_WORKFLOW,
                message=(
                    f"Unsupported workflow schema_version '{schema_ver}'. "
                    f"Expected '{WORKFLOW_SCHEMA_VERSION}'."
                ),
                field="schema_version",
            ),
        )

    try:
        return WorkflowDefinition.model_validate(parsed)
    except ValidationError as exc:
        raise SerializationError(
            f"Workflow document failed schema validation: {exc.error_count()} error(s).",
            code=ErrorCode.INVALID_WORKFLOW,
            diagnostic=Diagnostic(
                code=ErrorCode.INVALID_WORKFLOW,
                message=f"Workflow document failed schema validation ({exc.error_count()} error(s)).",
            ),
        ) from exc


def load_workflow_file(
    path: str | Path,
    *,
    limits: ResourceLimits = DEFAULT_RESOURCE_LIMITS,
) -> WorkflowDefinition:
    """Read and validate a workflow JSON file with bounded size checking."""
    file_path = Path(path)
    if not file_path.is_file():
        raise SerializationError(
            f"Workflow file not found: '{file_path}'.",
            code=ErrorCode.INVALID_WORKFLOW,
        )
    size = file_path.stat().st_size
    if size > limits.max_serialized_bytes:
        raise ResourceLimitError(
            f"Workflow file '{file_path}' ({size} bytes) exceeds "
            f"max_serialized_bytes={limits.max_serialized_bytes}.",
        )
    return load_workflow_json(file_path.read_bytes(), limits=limits)


def dump_workflow_json(
    workflow: WorkflowDefinition,
    *,
    indent: int | None = 2,
    sort_keys: bool = True,
) -> str:
    """Serialize a WorkflowDefinition into deterministic JSON."""
    payload = workflow.model_dump(mode="json", exclude_none=True)
    return json.dumps(
        payload,
        indent=indent,
        sort_keys=sort_keys,
        ensure_ascii=False,
        allow_nan=False,
    )


def generate_workflow_json_schema() -> dict[str, Any]:
    """Generate JSON Schema directly from the authoritative WorkflowDefinition model."""
    return WorkflowDefinition.model_json_schema()
