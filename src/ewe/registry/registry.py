"""Trusted operation registry for EWE."""

from __future__ import annotations

import importlib.util
from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

from pydantic import BaseModel

from ewe.contracts.immutability import freeze_mapping, thaw_value
from ewe.contracts.limits import DEFAULT_RESOURCE_LIMITS, ResourceLimits
from ewe.contracts.ports import PortType
from ewe.diagnostics.models import Diagnostic, ErrorCode
from ewe.exceptions import RegistryError
from ewe.registry.contracts import (
    OperationCategory,
    OperationHandler,
    OperationSpec,
    RegisteredOperation,
)


class OperationRegistry:
    """Version-aware registry for trusted EWE operations.

    Only trusted application code may register handlers here. Workflow documents
    reference operations solely by (operation_id, operation_version).
    """

    def __init__(self, *, limits: ResourceLimits = DEFAULT_RESOURCE_LIMITS) -> None:
        self._limits = limits
        self._operations: dict[tuple[str, str], RegisteredOperation] = {}
        self._versions_by_id: dict[str, set[str]] = {}

    def register(
        self,
        spec: OperationSpec,
        handler: OperationHandler,
        *,
        config_model: type[BaseModel] | None = None,
    ) -> None:
        """Register a versioned operation and validate its port defaults."""
        key = (spec.operation_id, spec.version)
        if key in self._operations:
            raise RegistryError(
                f"Operation '{spec.operation_id}@{spec.version}' is already registered.",
                code=ErrorCode.INVALID_WORKFLOW,
                diagnostic=Diagnostic(
                    code=ErrorCode.INVALID_WORKFLOW,
                    message=f"Duplicate registration for '{spec.operation_id}@{spec.version}'.",
                ),
            )

        spec.validate_defaults(limits=self._limits)

        effective_spec = spec
        if config_model is not None and not spec.config_schema:
            effective_spec = spec.model_copy(
                update={"config_schema": freeze_mapping(config_model.model_json_schema())}
            )

        self._operations[key] = RegisteredOperation(
            spec=effective_spec,
            handler=handler,
            config_model=config_model,
        )
        self._versions_by_id.setdefault(spec.operation_id, set()).add(spec.version)

    def get(self, operation_id: str, version: str) -> RegisteredOperation:
        """Look up an exact (operation_id, version) pair."""
        key = (operation_id, version)
        if key in self._operations:
            return self._operations[key]
        if operation_id in self._versions_by_id:
            available = sorted(self._versions_by_id[operation_id])
            raise RegistryError(
                f"Operation '{operation_id}' does not support version '{version}'. "
                f"Available: {', '.join(available)}.",
                code=ErrorCode.UNSUPPORTED_OPERATION_VERSION,
                diagnostic=Diagnostic(
                    code=ErrorCode.UNSUPPORTED_OPERATION_VERSION,
                    message=(
                        f"Unsupported version '{version}' for operation '{operation_id}'. "
                        f"Available: {', '.join(available)}."
                    ),
                ),
            )
        raise RegistryError(
            f"Unknown operation '{operation_id}'.",
            code=ErrorCode.UNKNOWN_OPERATION,
            diagnostic=Diagnostic(
                code=ErrorCode.UNKNOWN_OPERATION,
                message=f"Unknown operation '{operation_id}'.",
            ),
        )

    def has_operation(self, operation_id: str, version: str | None = None) -> bool:
        """Return True if the operation (and optional version) is registered."""
        if version is None:
            return operation_id in self._versions_by_id
        return (operation_id, version) in self._operations

    def get_versions(self, operation_id: str) -> tuple[str, ...]:
        """Return sorted available versions for an operation identifier."""
        return tuple(sorted(self._versions_by_id.get(operation_id, set())))

    def list_specs(
        self,
        *,
        category: OperationCategory | None = None,
    ) -> tuple[OperationSpec, ...]:
        """Return deterministically sorted operation specifications."""
        specs = [
            entry.spec
            for _key, entry in sorted(self._operations.items())
            if category is None or entry.spec.category == category
        ]
        return tuple(specs)

    def search_specs(
        self,
        *,
        category: OperationCategory | None = None,
        query: str | None = None,
        operation_id_prefix: str | None = None,
        input_type: PortType | None = None,
        output_type: PortType | None = None,
    ) -> tuple[OperationSpec, ...]:
        """Search registered operations by category, keyword, id prefix, and port contracts."""
        q_lower = query.strip().lower() if query else None
        results: list[OperationSpec] = []
        for _key, entry in sorted(self._operations.items()):
            spec = entry.spec
            if category is not None and spec.category != category:
                continue
            if operation_id_prefix is not None and not spec.operation_id.startswith(
                operation_id_prefix
            ):
                continue
            if input_type is not None and not any(p.port_type == input_type for p in spec.inputs):
                continue
            if output_type is not None and not any(
                p.port_type == output_type for p in spec.outputs
            ):
                continue
            if q_lower is not None:
                haystack = " ".join(
                    (
                        spec.operation_id,
                        spec.name,
                        spec.description,
                        spec.formula,
                        spec.domain_description,
                        " ".join(spec.scientific_assumptions),
                    )
                ).lower()
                if q_lower not in haystack:
                    continue
            results.append(spec)
        return tuple(results)

    def export_catalog(self) -> list[dict[str, Any]]:
        """Export a machine-readable operation catalog with dependency availability."""
        catalog: list[dict[str, Any]] = []
        for spec in self.list_specs():
            dep_status = {
                dep: importlib.util.find_spec(dep) is not None for dep in spec.optional_dependencies
            }
            catalog.append(
                {
                    "operation_id": spec.operation_id,
                    "version": spec.version,
                    "name": spec.name,
                    "category": spec.category.value,
                    "description": spec.description,
                    "formula": spec.formula,
                    "domain_description": spec.domain_description,
                    "inputs": [p.model_dump(mode="json") for p in spec.inputs],
                    "outputs": [p.model_dump(mode="json") for p in spec.outputs],
                    "config_schema": thaw_value(spec.config_schema),
                    "determinism": spec.determinism.value,
                    "side_effect": spec.side_effect.value,
                    "scientific_assumptions": list(spec.scientific_assumptions),
                    "numerical_limitations": list(spec.numerical_limitations),
                    "references": list(spec.references),
                    "optional_dependencies": list(spec.optional_dependencies),
                    "dependencies_available": all(dep_status.values()),
                    "dependency_status": dep_status,
                }
            )
        return catalog

    def snapshot(self) -> Mapping[tuple[str, str], RegisteredOperation]:
        """Return an immutable snapshot of all registered operations."""
        return MappingProxyType(dict(self._operations))
