"""Engineering mathematics operation submodules."""

from ewe.operations.mathematics.matrix import register_matrix_math_operations
from ewe.operations.mathematics.scalar import register_scalar_math_operations
from ewe.operations.mathematics.vector import register_vector_math_operations
from ewe.registry.registry import OperationRegistry


def register_mathematics_operations(registry: OperationRegistry) -> None:
    """Register all scalar, vector, and matrix mathematics operations."""
    register_scalar_math_operations(registry)
    register_vector_math_operations(registry)
    register_matrix_math_operations(registry)


__all__ = [
    "register_mathematics_operations",
    "register_matrix_math_operations",
    "register_scalar_math_operations",
    "register_vector_math_operations",
]
