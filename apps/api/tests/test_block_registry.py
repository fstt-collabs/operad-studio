from collections.abc import Mapping
from typing import Any

import pytest

from operad_studio.blocks.contracts import BlockDefinition
from operad_studio.blocks.registry import (
    BlockRegistry,
    BlockRunnerRegistry,
    DuplicateBlockError,
    DuplicateRunnerError,
    UnknownBlockError,
    UnknownRunnerError,
    builtin_registry,
    builtin_runner_registry,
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


def test_runner_registry_register_get_and_errors() -> None:
    def runner(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
        return {}

    registry = BlockRunnerRegistry()
    registry.register("source", runner)

    assert registry.get("source") is runner
    assert "source" in registry
    assert "sink" not in registry
    assert len(registry) == 1
    with pytest.raises(DuplicateRunnerError, match="already registered"):
        registry.register("source", runner)
    with pytest.raises(UnknownRunnerError, match="no runner registered"):
        registry.get("sink")


def test_builtin_runner_registry_is_populated() -> None:
    registry = builtin_runner_registry()

    assert all(block_id in registry for block_id in ("source", "transform", "sink"))
    assert len(registry) == 3
