"""Application-only binding for a single fixed, non-cacheable external task."""

from ewe.models.workflow import WorkflowDefinition
from ewe.registry.contracts import (
    DeterminismLevel,
    OperationCategory,
    OperationHandler,
    OperationSpec,
    RegisteredOperation,
    SideEffectClass,
)
from ewe.registry.registry import OperationRegistry


class BoundExternalRegistry(OperationRegistry):
    """Bind trusted code to an exact immutable workflow, never to a document ID."""

    def __init__(
        self, workflow: WorkflowDefinition, spec: OperationSpec, handler: OperationHandler
    ) -> None:
        super().__init__()
        if (
            spec.category != OperationCategory.EXTERNAL_INTEGRATION
            or spec.side_effect != SideEffectClass.EXTERNAL_INTERACTION
            or spec.determinism != DeterminismLevel.NON_DETERMINISTIC
            or spec.inputs
            or spec.config_schema
            or len(workflow.nodes) != 1
            or workflow.edges
            or workflow.inputs
        ):
            raise ValueError("Expected one fixed external operation without inputs")
        node = workflow.nodes[0]
        if (
            (node.operation_id, node.operation_version) != (spec.operation_id, spec.version)
            or node.config
            or node.input_bindings
        ):
            raise ValueError("Task must match the bound operation without configuration")
        self.register(spec, handler)
        self._workflow = workflow
        self._bound = self.get(spec.operation_id, spec.version)

    def permits(self, workflow: WorkflowDefinition, operation: RegisteredOperation) -> bool:
        return workflow is self._workflow and operation is self._bound
