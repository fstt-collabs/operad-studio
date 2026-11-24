"""Declarative contracts for blocks and their ports."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, model_validator

from operad_studio.blocks.types import DataType

ExecutionMode = Literal["thread", "process"]
"""Where a block's runner executes: a worker thread or a worker process."""

if TYPE_CHECKING:
    from operad_studio.blocks.context import BlockContext

_PORT_NAME = re.compile(r"^[a-z][a-z0-9_]*$")
_BLOCK_ID = re.compile(r"^[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*$")


class Port(BaseModel):
    """One input or output of a block.

    ``required`` is what pipeline validation will check for inputs; every port
    carries it so definitions stay uniform.
    """

    model_config = ConfigDict(frozen=True)

    name: str = Field(pattern=_PORT_NAME.pattern)
    data_type: DataType
    required: bool = True


class BlockDefinition(BaseModel):
    """Static description of a block, with no runtime state or logic."""

    model_config = ConfigDict(frozen=True)

    id: str = Field(pattern=_BLOCK_ID.pattern)
    name: str = Field(min_length=1)
    version: str = Field(min_length=1)
    description: str = ""
    inputs: tuple[Port, ...] = ()
    outputs: tuple[Port, ...] = ()
    config_schema: dict[str, Any] = Field(
        default_factory=lambda: {"type": "object", "properties": {}}
    )
    execution: ExecutionMode = "thread"
    """Execution backend for this block; heavy, CPU-bound blocks use ``process``."""

    @model_validator(mode="after")
    def _unique_port_names(self) -> BlockDefinition:
        for field_name in ("inputs", "outputs"):
            names = [port.name for port in getattr(self, field_name)]
            if len(names) != len(set(names)):
                raise ValueError(f"{field_name} contain duplicate port names")
        return self

    @classmethod
    def from_config_model(
        cls,
        *,
        id: str,
        name: str,
        version: str,
        config_model: type[BaseModel],
        inputs: tuple[Port, ...] = (),
        outputs: tuple[Port, ...] = (),
        description: str = "",
        execution: ExecutionMode = "thread",
    ) -> BlockDefinition:
        """Build a definition whose config schema is a Pydantic model's JSON Schema."""
        return cls(
            id=id,
            name=name,
            version=version,
            description=description,
            inputs=inputs,
            outputs=outputs,
            config_schema=config_model.model_json_schema(),
            execution=execution,
        )


class BlockRunner(Protocol):
    """Runtime logic for one block id.

    A runner receives the instance config and the values of the inputs wired
    to it, and returns a mapping from output port name to value. Input
    resolution and result collection belong to the execution engine, so a
    runner only has to apply its block's logic.
    """

    def __call__(
        self, *, config: Mapping[str, Any], inputs: Mapping[str, Any]
    ) -> Mapping[str, Any]: ...


class LoggingBlockRunner(Protocol):
    """A runner that also accepts a log callback for its block.

    Declaring the keyword-only ``log`` parameter opts a runner into logging.
    The executor passes a callback bound to the block being run only to
    runners that declare it; other runners keep the simpler contract above.
    """

    def __call__(
        self,
        *,
        config: Mapping[str, Any],
        inputs: Mapping[str, Any],
        log: Callable[[str], None],
    ) -> Mapping[str, Any]: ...


class ContextualBlockRunner(Protocol):
    """A runner that needs the services and identity of its block instance.

    Declaring a keyword-only ``context`` parameter opts a runner into receiving
    a :class:`~operad_studio.blocks.context.BlockContext`, bound to the current
    run and block instance. Like ``log``, it is passed only to runners that
    declare it, so simple runners keep their one-line signature.
    """

    def __call__(
        self,
        *,
        config: Mapping[str, Any],
        inputs: Mapping[str, Any],
        context: BlockContext,
    ) -> Mapping[str, Any]: ...


class ContextualLoggingBlockRunner(Protocol):
    """A runner that wants both the block context and the log callback."""

    def __call__(
        self,
        *,
        config: Mapping[str, Any],
        inputs: Mapping[str, Any],
        context: BlockContext,
        log: Callable[[str], None],
    ) -> Mapping[str, Any]: ...


class CancellableBlockRunner(Protocol):
    """A runner that can check whether its run was cancelled.

    Thread-backed runners cannot be terminated, so a long-running one can opt
    into a ``should_cancel`` callback and return promptly. Process-backed
    blocks are terminated by the executor and do not need this.
    """

    def __call__(
        self,
        *,
        config: Mapping[str, Any],
        inputs: Mapping[str, Any],
        should_cancel: Callable[[], bool],
    ) -> Mapping[str, Any]: ...


BlockRunnerLike = (
    BlockRunner
    | LoggingBlockRunner
    | ContextualBlockRunner
    | ContextualLoggingBlockRunner
    | CancellableBlockRunner
)
"""A runner with any of the optional log, context, and cancellation callbacks."""
