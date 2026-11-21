"""Registry of block definitions available to a pipeline."""

from __future__ import annotations

from operad_studio.blocks.builtins import BUILTIN_BLOCKS
from operad_studio.blocks.contracts import BlockDefinition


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
    """Create a registry populated with the built-in mock blocks."""
    registry = BlockRegistry()
    for block in BUILTIN_BLOCKS:
        registry.register(block)
    return registry
