"""Block contracts, port types, and the block registry.

This package describes *what* blocks are. Loading, wiring, and running them
belong to separate parts of the pipeline core.
"""

from operad_studio.blocks.contracts import BlockDefinition, Port
from operad_studio.blocks.registry import (
    BlockRegistry,
    DuplicateBlockError,
    UnknownBlockError,
    builtin_registry,
)
from operad_studio.blocks.types import (
    ANY,
    ARTIFACT,
    BOOLEAN,
    DATASET,
    MODEL,
    NUMBER,
    STRING,
    DataType,
    DataTypeKind,
    is_compatible,
    list_of,
    map_of,
)

__all__ = [
    "ANY",
    "ARTIFACT",
    "BOOLEAN",
    "DATASET",
    "MODEL",
    "NUMBER",
    "STRING",
    "BlockDefinition",
    "BlockRegistry",
    "DataType",
    "DataTypeKind",
    "DuplicateBlockError",
    "Port",
    "UnknownBlockError",
    "builtin_registry",
    "is_compatible",
    "list_of",
    "map_of",
]
