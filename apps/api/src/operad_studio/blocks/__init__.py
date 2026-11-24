"""Block contracts, port types, definitions, and runners.

Definitions describe *what* blocks are; runners describe *how* they execute.
Loading and wiring pipelines belong to :mod:`operad_studio.pipelines`.
"""

from operad_studio.blocks.contracts import (
    BlockDefinition,
    BlockRunner,
    CancellableBlockRunner,
    ContextualBlockRunner,
    ContextualLoggingBlockRunner,
    ExecutionMode,
    LoggingBlockRunner,
    Port,
)
from operad_studio.blocks.registry import (
    BlockRegistry,
    BlockRunnerLike,
    BlockRunnerRegistry,
    DuplicateBlockError,
    DuplicateRunnerError,
    UnknownBlockError,
    UnknownRunnerError,
    builtin_registry,
    builtin_runner_registry,
)
from operad_studio.blocks.types import (
    ANY,
    ARTIFACT,
    BOOLEAN,
    DATASET,
    METRICS,
    MODEL,
    NUMBER,
    STRING,
    DataType,
    DataTypeKind,
    is_compatible,
    list_of,
    map_of,
)
from operad_studio.blocks.values import (
    Dataset,
    Metrics,
    Model,
    as_artifact,
    as_dataset,
    as_metrics,
)

__all__ = [
    "ANY",
    "ARTIFACT",
    "BOOLEAN",
    "DATASET",
    "METRICS",
    "MODEL",
    "NUMBER",
    "STRING",
    "BlockDefinition",
    "BlockRegistry",
    "BlockRunner",
    "BlockRunnerLike",
    "BlockRunnerRegistry",
    "CancellableBlockRunner",
    "ContextualBlockRunner",
    "ContextualLoggingBlockRunner",
    "DataType",
    "DataTypeKind",
    "Dataset",
    "DuplicateBlockError",
    "DuplicateRunnerError",
    "ExecutionMode",
    "LoggingBlockRunner",
    "Metrics",
    "Model",
    "Port",
    "UnknownBlockError",
    "UnknownRunnerError",
    "as_artifact",
    "as_dataset",
    "as_metrics",
    "builtin_registry",
    "builtin_runner_registry",
    "is_compatible",
    "list_of",
    "map_of",
]
