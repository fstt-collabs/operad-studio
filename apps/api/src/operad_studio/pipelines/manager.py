"""Parse, validate, and wire pipeline definitions against a block registry."""

from __future__ import annotations

import json
from collections import deque
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from operad_studio.blocks.contracts import BlockDefinition, Port
from operad_studio.blocks.registry import (
    BlockRegistry,
)
from operad_studio.blocks.registry import (
    UnknownBlockError as RegistryUnknownBlockError,
)
from operad_studio.blocks.types import is_compatible
from operad_studio.pipelines.errors import (
    CycleError,
    DuplicateBlockInstanceError,
    IncompatiblePortTypeError,
    MissingRequiredInputError,
    MultipleInputLinksError,
    NonLinearPipelineError,
    PipelineDefinitionError,
    UnknownBlockError,
    UnknownPortError,
)
from operad_studio.pipelines.models import (
    BlockInstance,
    InputBinding,
    PipelineDefinition,
    WiredBlock,
    WiredPipeline,
)


class PipelineManager:
    """Turn pipeline definition data into a validated, ordered chain of blocks.

    Like :class:`~operad_studio.blocks.registry.BlockRegistry`, this holds no
    global state: construct it with a registry and pass it where it is needed.
    """

    def __init__(self, registry: BlockRegistry) -> None:
        self._registry = registry

    def load(self, path: str | Path) -> WiredPipeline:
        """Read a JSON definition file and return the wired pipeline."""
        source = Path(path)
        try:
            data = json.loads(source.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            raise PipelineDefinitionError(f"{source}: invalid JSON: {error}") from error
        return self.parse(data)

    def parse(self, data: Mapping[str, Any]) -> WiredPipeline:
        """Validate an in-memory definition and return the wired pipeline."""
        try:
            definition = PipelineDefinition.model_validate(data)
        except ValidationError as error:
            raise PipelineDefinitionError(f"invalid pipeline definition: {error}") from error
        return self._wire(definition)

    def _wire(self, definition: PipelineDefinition) -> WiredPipeline:
        instances: dict[str, BlockInstance] = {}
        for instance in definition.blocks:
            if instance.id in instances:
                raise DuplicateBlockInstanceError(f"duplicate block instance id {instance.id!r}")
            instances[instance.id] = instance

        definitions: dict[str, BlockDefinition] = {}
        for instance in definition.blocks:
            try:
                definitions[instance.id] = self._registry.get(instance.block)
            except RegistryUnknownBlockError as error:
                raise UnknownBlockError(
                    f"block instance {instance.id!r} uses unknown block {instance.block!r}"
                ) from error

        bindings: dict[str, dict[str, InputBinding]] = {
            instance.id: {} for instance in definition.blocks
        }
        successors: dict[str, str] = {}
        predecessors: dict[str, str] = {}

        for link in definition.links:
            source_id = link.source.block
            target_id = link.target.block
            if source_id not in instances:
                raise UnknownBlockError(f"link source references unknown instance {source_id!r}")
            if target_id not in instances:
                raise UnknownBlockError(f"link target references unknown instance {target_id!r}")

            source_port = _find_port(
                definitions[source_id].outputs, link.source.port, source_id, "output"
            )
            target_port = _find_port(
                definitions[target_id].inputs, link.target.port, target_id, "input"
            )

            if target_port.name in bindings[target_id]:
                raise MultipleInputLinksError(
                    f"input {target_id}.{target_port.name} has more than one incoming link"
                )
            if target_id in predecessors:
                raise NonLinearPipelineError(
                    f"block {target_id!r} has more than one upstream block"
                )
            if source_id in successors:
                raise NonLinearPipelineError(
                    f"block {source_id!r} has more than one downstream block"
                )

            if not is_compatible(source_port.data_type, target_port.data_type):
                raise IncompatiblePortTypeError(
                    f"output {source_id}.{source_port.name} ({source_port.data_type}) is "
                    f"incompatible with input {target_id}.{target_port.name} "
                    f"({target_port.data_type})"
                )

            bindings[target_id][target_port.name] = InputBinding(
                block=source_id, port=source_port.name
            )
            predecessors[target_id] = source_id
            successors[source_id] = target_id

        for instance in definition.blocks:
            for port in definitions[instance.id].inputs:
                if port.required and port.name not in bindings[instance.id]:
                    raise MissingRequiredInputError(
                        f"required input {instance.id}.{port.name} has no incoming link"
                    )

        order = _topological_order(
            [instance.id for instance in definition.blocks], predecessors, successors
        )
        steps = tuple(
            WiredBlock(
                id=instance_id,
                definition=definitions[instance_id],
                config=instances[instance_id].config,
                inputs=bindings[instance_id],
            )
            for instance_id in order
        )
        return WiredPipeline(name=definition.name, steps=steps)


def _find_port(ports: tuple[Port, ...], name: str, instance_id: str, side: str) -> Port:
    for port in ports:
        if port.name == name:
            return port
    raise UnknownPortError(f"unknown {side} port {name!r} on block {instance_id!r}")


def _topological_order(
    instance_ids: list[str], predecessors: dict[str, str], successors: dict[str, str]
) -> list[str]:
    indegree = {instance_id: 0 for instance_id in instance_ids}
    for target_id in predecessors:
        indegree[target_id] += 1

    ready = deque(sorted(instance_id for instance_id, degree in indegree.items() if degree == 0))
    order: list[str] = []
    while ready:
        instance_id = ready.popleft()
        order.append(instance_id)
        successor = successors.get(instance_id)
        if successor is not None:
            indegree[successor] -= 1
            if indegree[successor] == 0:
                ready.append(successor)

    if len(order) != len(instance_ids):
        raise CycleError("pipeline links contain a cycle")
    return order
