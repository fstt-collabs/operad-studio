import pytest

from operad_studio.blocks.contracts import BlockDefinition
from operad_studio.blocks.registry import (
    BlockRegistry,
    DuplicateBlockError,
    UnknownBlockError,
    builtin_registry,
)


def _definition(block_id: str) -> BlockDefinition:
    return BlockDefinition(id=block_id, name=block_id, version="1.0.0")


def test_register_get_and_list() -> None:
    registry = BlockRegistry()
    second = _definition("b")
    first = _definition("a")
    registry.register(second)
    registry.register(first)

    assert registry.get("a") == first
    assert [block.id for block in registry.list()] == ["a", "b"]
    assert "a" in registry
    assert "missing" not in registry
    assert len(registry) == 2


def test_duplicate_and_unknown_ids() -> None:
    registry = BlockRegistry()
    registry.register(_definition("a"))

    with pytest.raises(DuplicateBlockError, match="already registered"):
        registry.register(_definition("a"))
    with pytest.raises(UnknownBlockError, match="unknown block"):
        registry.get("missing")


def test_registries_are_isolated() -> None:
    first = BlockRegistry()
    second = BlockRegistry()
    first.register(_definition("a"))

    assert len(first) == 1
    assert len(second) == 0


def test_builtin_registry_is_populated() -> None:
    registry = builtin_registry()

    assert [block.id for block in registry.list()] == ["sink", "source", "transform"]
    assert registry.get("source").name == "Source"
