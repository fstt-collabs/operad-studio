"""Registry of block definitions available to a pipeline."""

from __future__ import annotations

import inspect
from inspect import Parameter

from operad_studio.blocks.artifacts import ARTIFACT_BLOCKS, ARTIFACT_RUNNERS
from operad_studio.blocks.builtins import BUILTIN_BLOCKS, BUILTIN_RUNNERS
from operad_studio.blocks.comparison import COMPARE_MODELS, run_compare_models
from operad_studio.blocks.contracts import BlockDefinition, BlockRunnerLike
from operad_studio.blocks.dataset import DATASET_BLOCKS, DATASET_RUNNERS
from operad_studio.blocks.deep_learning import DEEP_LEARNING_BLOCKS, DEEP_LEARNING_RUNNERS
from operad_studio.blocks.deep_learning_data import (
    DEEP_LEARNING_DATA_BLOCKS,
    DEEP_LEARNING_DATA_RUNNERS,
)
from operad_studio.blocks.diagnostics import DIAGNOSTIC_BLOCKS, DIAGNOSTIC_RUNNERS
from operad_studio.blocks.evaluation import EVAL_BLOCKS, EVAL_RUNNERS
from operad_studio.blocks.fitted_preprocessing import FIT_SCALER, run_fit_scaler
from operad_studio.blocks.inference import INFERENCE_BLOCKS, INFERENCE_RUNNERS
from operad_studio.blocks.preprocessing import PREPROCESSING_BLOCKS, PREPROCESSING_RUNNERS
from operad_studio.blocks.real import REAL_BLOCKS, REAL_RUNNERS
from operad_studio.blocks.supervised import SUPERVISED_BLOCKS, SUPERVISED_RUNNERS
from operad_studio.blocks.unsupervised import UNSUPERVISED_BLOCKS, UNSUPERVISED_RUNNERS
from operad_studio.blocks.visualization import VIZ_BLOCKS, VIZ_RUNNERS


class UnknownBlockError(KeyError):
    """Raised when a block id is not registered."""


class DuplicateBlockError(ValueError):
    """Raised when a block id is registered twice."""


class BlockRegistry:
    """In-memory block definitions keyed by id.

    Registries hold no global state: create one and pass it to the code that
    needs it. Plugin loading can add more definitions through ``register``
    without changing this API.
    """

    def __init__(self) -> None:
        self._blocks: dict[str, BlockDefinition] = {}

    def register(self, block: BlockDefinition) -> None:
        """Add a block definition; reject a second definition with the same id."""
        if block.id in self._blocks:
            raise DuplicateBlockError(f"block {block.id!r} is already registered")
        self._blocks[block.id] = block

    def get(self, block_id: str) -> BlockDefinition:
        """Return the block definition for ``block_id``."""
        try:
            return self._blocks[block_id]
        except KeyError:
            raise UnknownBlockError(f"unknown block {block_id!r}") from None

    def list(self) -> tuple[BlockDefinition, ...]:
        """Return all definitions, sorted by id for stable discovery."""
        return tuple(self._blocks[block_id] for block_id in sorted(self._blocks))

    def __contains__(self, block_id: object) -> bool:
        return block_id in self._blocks

    def __len__(self) -> int:
        return len(self._blocks)


def builtin_registry() -> BlockRegistry:
    """Create a registry with the mock and real built-in blocks."""
    registry = BlockRegistry()
    for block in (
        *BUILTIN_BLOCKS,
        *REAL_BLOCKS,
        *DATASET_BLOCKS,
        *PREPROCESSING_BLOCKS,
        FIT_SCALER,
        *DEEP_LEARNING_BLOCKS,
        *DEEP_LEARNING_DATA_BLOCKS,
        *VIZ_BLOCKS,
        *DIAGNOSTIC_BLOCKS,
        *ARTIFACT_BLOCKS,
        *EVAL_BLOCKS,
        COMPARE_MODELS,
        *SUPERVISED_BLOCKS,
        *UNSUPERVISED_BLOCKS,
        *INFERENCE_BLOCKS,
    ):
        registry.register(block)
    return registry


class DuplicateRunnerError(ValueError):
    """Raised when a runner is registered twice for the same block id."""


class UnknownRunnerError(KeyError):
    """Raised when no runner is registered for a block id."""


class BlockRunnerRegistry:
    """In-memory runners keyed by block id.

    Runners are kept next to, but separate from, block definitions: a
    definition stays immutable metadata while this registry holds the logic
    the execution engine calls. Registries hold no global state.
    """

    def __init__(self) -> None:
        self._runners: dict[str, BlockRunnerLike] = {}
        self._logging: set[str] = set()
        self._contextual: set[str] = set()

    def register(self, block_id: str, runner: BlockRunnerLike) -> None:
        """Add a runner; reject a second one for the same block id.

        A runner that declares a keyword-capable ``log`` parameter receives a
        log callback, and one that declares ``context`` receives the block
        context. Both are opt-in so simple runners keep their signature.
        """
        if block_id in self._runners:
            raise DuplicateRunnerError(f"runner for block {block_id!r} is already registered")
        self._runners[block_id] = runner
        if _accepts(runner, "log"):
            self._logging.add(block_id)
        if _accepts(runner, "context"):
            self._contextual.add(block_id)

    def get(self, block_id: str) -> BlockRunnerLike:
        """Return the runner for ``block_id``."""
        try:
            return self._runners[block_id]
        except KeyError:
            raise UnknownRunnerError(f"no runner registered for block {block_id!r}") from None

    def accepts_log(self, block_id: str) -> bool:
        """Whether the runner for ``block_id`` declares a ``log`` callback."""
        return block_id in self._logging

    def accepts_context(self, block_id: str) -> bool:
        """Whether the runner for ``block_id`` declares a ``context`` parameter."""
        return block_id in self._contextual

    def __contains__(self, block_id: object) -> bool:
        return block_id in self._runners

    def __len__(self) -> int:
        return len(self._runners)


def builtin_runner_registry() -> BlockRunnerRegistry:
    """Create a registry with runners for the mock and real built-in blocks."""
    registry = BlockRunnerRegistry()
    for block_id, runner in {
        **BUILTIN_RUNNERS,
        **REAL_RUNNERS,
        **DATASET_RUNNERS,
        **PREPROCESSING_RUNNERS,
        FIT_SCALER.id: run_fit_scaler,
        **DEEP_LEARNING_RUNNERS,
        **DEEP_LEARNING_DATA_RUNNERS,
        **VIZ_RUNNERS,
        **DIAGNOSTIC_RUNNERS,
        **ARTIFACT_RUNNERS,
        **EVAL_RUNNERS,
        COMPARE_MODELS.id: run_compare_models,
        **SUPERVISED_RUNNERS,
        **UNSUPERVISED_RUNNERS,
        **INFERENCE_RUNNERS,
    }.items():
        registry.register(block_id, runner)
    return registry


def _accepts(runner: BlockRunnerLike, name: str) -> bool:
    """Check whether ``runner`` declares a keyword-capable parameter ``name``."""
    try:
        parameter = inspect.signature(runner).parameters.get(name)
    except (TypeError, ValueError):  # some callables have no inspectable signature
        return False
    if parameter is None:
        return False
    if parameter.kind is Parameter.POSITIONAL_ONLY:
        raise ValueError(f"a runner's {name!r} parameter must be passable by keyword")
    return True
