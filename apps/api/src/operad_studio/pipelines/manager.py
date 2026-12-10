"""Parse, validate, and wire pipeline definitions against a block registry."""

from __future__ import annotations

import heapq
import json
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
from operad_studio.pipelines.validation import (
    IssueSeverity,
    IssueSide,
    ValidationIssue,
    ValidationReport,
)


class PipelineManager:
    """Turn pipeline definition data into a validated, ordered graph of blocks.

    Like :class:`~operad_studio.blocks.registry.BlockRegistry`, this holds no
    global state: construct it with a registry and pass it where it is needed.

    :meth:`parse` is the strict entry point used when a run starts: it raises
    the first :class:`~operad_studio.pipelines.errors.PipelineDefinitionError`.
    :meth:`validate` runs the same rules in draft mode and returns every issue
    found, so a UI can check a half-finished graph without starting a run.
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
            failure = PipelineDefinitionError(f"invalid pipeline definition: {error}")
            failure.issue = ValidationIssue(
                code="invalid_definition",
                message=str(failure),
            )
            raise failure from error
        return self._wire(definition)

    def validate(self, data: Mapping[str, Any]) -> ValidationReport:
        """Check a draft definition and report all issues, without raising.

        Missing required inputs are reported as warnings because they are the
        expected state while a user is still wiring a block. Every other rule
        is an error. A report is only ``valid`` when there are no issues at
        all; warnings still have to be resolved before the draft can run.
        """
        if not data.get("blocks"):
            return ValidationReport(
                valid=False,
                issues=(
                    ValidationIssue(
                        code="no_blocks",
                        message="Add at least one block before saving or running the pipeline.",
                    ),
                ),
            )
        try:
            definition = PipelineDefinition.model_validate(data)
        except ValidationError as error:
            return ValidationReport(
                valid=False,
                issues=(
                    ValidationIssue(
                        code="invalid_definition",
                        message=f"invalid pipeline definition: {error}",
                    ),
                ),
            )
        issues: list[ValidationIssue] = []
        self._wire(definition, issues=issues)
        return ValidationReport(valid=not issues, issues=tuple(issues))

    def _wire(
        self,
        definition: PipelineDefinition,
        *,
        issues: list[ValidationIssue] | None = None,
    ) -> WiredPipeline:
        instances: dict[str, BlockInstance] = {}
        for instance in definition.blocks:
            if instance.id in instances:
                _problem(
                    issues=issues,
                    error=DuplicateBlockInstanceError(
                        f"duplicate block instance id {instance.id!r}"
                    ),
                    code="duplicate_instance",
                    message=f"duplicate block instance id {instance.id!r}",
                    block=instance.id,
                )
                continue
            instances[instance.id] = instance

        definitions: dict[str, BlockDefinition] = {}
        for instance in instances.values():
            try:
                definitions[instance.id] = self._registry.get(instance.block)
            except RegistryUnknownBlockError:
                message = f"block instance {instance.id!r} uses unknown block {instance.block!r}"
                _problem(
                    issues=issues,
                    error=UnknownBlockError(message),
                    code="unknown_block",
                    message=message,
                    block=instance.id,
                )
                continue
            installed = definitions[instance.id]
            if (
                issues is not None
                and instance.block_version
                and instance.block_version != installed.version
            ):
                issues.append(
                    ValidationIssue(
                        code="block_version_changed",
                        severity="warning",
                        block=instance.id,
                        message=(
                            f"{installed.name} changed from {instance.block_version} to "
                            f"{installed.version}. Review its settings before running."
                        ),
                    )
                )
            _validate_config(instance, installed, issues)

        bindings: dict[str, dict[tuple[str, str | None], InputBinding]] = {
            instance.id: {} for instance in definition.blocks
        }
        successors: dict[str, set[str]] = {instance.id: set() for instance in definition.blocks}
        predecessors: dict[str, set[str]] = {instance.id: set() for instance in definition.blocks}

        for link in definition.links:
            source_id = link.source.block
            target_id = link.target.block
            if source_id not in instances:
                message = f"link source references unknown instance {source_id!r}"
                _problem(
                    issues=issues,
                    error=UnknownBlockError(message),
                    code="unknown_instance",
                    message=message,
                    block=source_id,
                )
                continue
            if target_id not in instances:
                message = f"link target references unknown instance {target_id!r}"
                _problem(
                    issues=issues,
                    error=UnknownBlockError(message),
                    code="unknown_instance",
                    message=message,
                    block=target_id,
                )
                continue
            if source_id not in definitions or target_id not in definitions:
                # The unknown block was already reported above.
                continue

            source_port = _find_port(
                definitions[source_id].outputs,
                link.source.port,
                source_id,
                "output",
                issues,
            )
            if source_port is None:
                continue
            if link.source.slot is not None:
                message = f"output {source_id}.{source_port.name} cannot reference a slot"
                _problem(
                    issues=issues,
                    error=PipelineDefinitionError(message),
                    code="unexpected_slot",
                    message=message,
                    block=source_id,
                    port=source_port.name,
                    side="output",
                )
                continue
            target_port = _find_port(
                definitions[target_id].inputs,
                link.target.port,
                target_id,
                "input",
                issues,
            )
            if target_port is None:
                continue

            slot = link.target.slot
            input_name = f"{target_id}.{target_port.name}"
            if target_port.repeatable != (slot is not None):
                detail = (
                    "requires a slot id" if target_port.repeatable else "cannot reference a slot"
                )
                message = f"input {input_name} {detail}"
                _problem(
                    issues=issues,
                    error=PipelineDefinitionError(message),
                    code="missing_slot" if target_port.repeatable else "unexpected_slot",
                    message=message,
                    block=target_id,
                    port=target_port.name,
                    side="input",
                )
                continue

            key = (target_port.name, slot)
            if key in bindings[target_id]:
                label = input_name if slot is None else f"{input_name} slot {slot!r}"
                message = f"input {label} has more than one incoming link"
                _problem(
                    issues=issues,
                    error=MultipleInputLinksError(message),
                    code="multiple_input_links",
                    message=message,
                    block=target_id,
                    port=target_port.name,
                    side="input",
                )
                continue

            if not any(
                is_compatible(source_port.data_type, target_type)
                for target_type in target_port.accepted_types
            ):
                expected_types = " or ".join(map(str, target_port.accepted_types))
                message = (
                    f"output {source_id}.{source_port.name} ({source_port.data_type}) is "
                    f"incompatible with input {target_id}.{target_port.name} "
                    f"({expected_types})"
                )
                _problem(
                    issues=issues,
                    error=IncompatiblePortTypeError(message),
                    code="incompatible_types",
                    message=message,
                    block=target_id,
                    port=target_port.name,
                    side="input",
                )
                # In draft mode, keep the binding so we don't also report the
                # input as missing; in strict mode _problem already raised.

            bindings[target_id][key] = InputBinding(block=source_id, port=source_port.name)
            predecessors[target_id].add(source_id)
            successors[source_id].add(target_id)

        fixed_inputs: dict[str, dict[str, InputBinding]] = {}
        repeatable_inputs: dict[str, dict[str, list[InputBinding]]] = {}
        for instance_id, block in definitions.items():
            fixed = fixed_inputs[instance_id] = {}
            groups = repeatable_inputs[instance_id] = {
                port.name: [] for port in block.inputs if port.repeatable
            }
            for (name, slot), binding in bindings[instance_id].items():
                if slot is None:
                    fixed[name] = binding
                else:
                    groups[name].append(binding)
            for port in block.inputs:
                if port.required and port.name not in fixed and not groups.get(port.name):
                    message = f"required input {instance_id}.{port.name} has no incoming link"
                    _problem(
                        issues=issues,
                        error=MissingRequiredInputError(message),
                        code="missing_required_input",
                        message=message,
                        severity="warning",
                        block=instance_id,
                        port=port.name,
                        side="input",
                    )

        order = _topological_order(list(predecessors), predecessors, successors, issues)
        steps = tuple(
            WiredBlock(
                id=instance_id,
                definition=definitions[instance_id],
                config=instances[instance_id].config,
                inputs=fixed_inputs[instance_id],
                repeatable_inputs={
                    name: tuple(group) for name, group in repeatable_inputs[instance_id].items()
                },
            )
            for instance_id in order
            if instance_id in definitions
        )
        return WiredPipeline(name=definition.name, steps=steps)


def _validate_config(
    instance: BlockInstance,
    definition: BlockDefinition,
    issues: list[ValidationIssue] | None,
) -> None:
    model = definition.config_model
    if model is None:
        return
    try:
        model.model_validate(instance.config)
    except ValidationError as error:
        for detail in error.errors(include_input=False, include_context=False):
            issue = ValidationIssue(
                code="invalid_block_config",
                message=detail["msg"],
                block=instance.id,
                field_path=detail["loc"] or None,
            )
            if issues is None:
                failure = PipelineDefinitionError(
                    f"invalid configuration for {instance.id!r}: {issue.message}"
                )
                failure.issue = issue
                raise failure from error
            issues.append(issue)
        return
    if issues is not None:
        # Draft validation warns about misspelled keys that would otherwise
        # be silently ignored; strict parsing stays tolerant so legacy
        # definitions with retired keys still run.
        for key in sorted(set(instance.config) - set(model.model_fields)):
            issues.append(
                ValidationIssue(
                    code="unknown_block_config_key",
                    message=f"unknown configuration key {key!r} will be ignored",
                    severity="warning",
                    block=instance.id,
                    field_path=(key,),
                )
            )


def _problem(
    *,
    issues: list[ValidationIssue] | None,
    error: PipelineDefinitionError,
    code: str,
    message: str,
    severity: IssueSeverity = "error",
    block: str | None = None,
    port: str | None = None,
    side: IssueSide | None = None,
) -> None:
    """Raise ``error`` in strict mode, or append a structured issue in draft mode."""
    if issues is None:
        error.issue = ValidationIssue(code=code, message=message, block=block, port=port, side=side)
        raise error
    issues.append(
        ValidationIssue(
            code=code,
            message=message,
            severity=severity,
            block=block,
            port=port,
            side=side,
        )
    )


def _find_port(
    ports: tuple[Port, ...],
    name: str,
    instance_id: str,
    side: IssueSide,
    issues: list[ValidationIssue] | None,
) -> Port | None:
    for port in ports:
        if port.name == name:
            return port
    message = f"unknown {side} port {name!r} on block {instance_id!r}"
    _problem(
        issues=issues,
        error=UnknownPortError(message),
        code="unknown_port",
        message=message,
        block=instance_id,
        port=name,
        side=side,
    )
    return None


def _topological_order(
    instance_ids: list[str],
    predecessors: dict[str, set[str]],
    successors: dict[str, set[str]],
    issues: list[ValidationIssue] | None = None,
) -> list[str]:
    """Order a DAG, breaking ties by instance id for reproducible runs."""
    indegree = {instance_id: len(predecessors[instance_id]) for instance_id in instance_ids}
    ready = [instance_id for instance_id, degree in indegree.items() if degree == 0]
    heapq.heapify(ready)
    order: list[str] = []
    while ready:
        instance_id = heapq.heappop(ready)
        order.append(instance_id)
        for successor in successors[instance_id]:
            indegree[successor] -= 1
            if indegree[successor] == 0:
                heapq.heappush(ready, successor)

    if len(order) != len(instance_ids):
        message = "pipeline links contain a cycle"
        _problem(
            issues=issues,
            error=CycleError(message),
            code="cycle",
            message=message,
        )
    return order
