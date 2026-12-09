"""Declarative contracts for blocks and their ports."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Any, Protocol

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    field_validator,
    model_validator,
)

from operad_studio.blocks.types import DataType

if TYPE_CHECKING:
    from operad_studio.blocks.context import BlockContext

_PORT_NAME = re.compile(r"^[a-z][a-z0-9_]*$")
_BLOCK_ID = re.compile(r"^[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*$")


def visible_when(
    *,
    clear_when_hidden: bool = False,
    required_when_visible: bool = False,
    **conditions: list[Any] | dict[str, list[Any]],
) -> dict[str, Any]:
    """Describe inspector dependencies without changing runtime validation.

    Each controlling setting must match one listed value. For a mapping
    setting, ``someValue`` matches any of its entries' values.
    """
    return {
        "x-visible-when": conditions,
        "x-clear-when-hidden": clear_when_hidden,
        "x-required-when-visible": required_when_visible,
    }


class Port(BaseModel):
    """One input or output of a block.

    ``required`` is what pipeline validation will check for inputs; every port
    carries it so definitions stay uniform. Input ports can accept additional
    types without changing the type of any output. A repeatable input receives
    a list of values in link order; ``required`` sets whether it can be empty.
    """

    model_config = ConfigDict(frozen=True)

    name: str = Field(pattern=_PORT_NAME.pattern)
    data_type: DataType
    required: bool = True
    alternative_types: tuple[DataType, ...] = ()
    repeatable: bool = Field(default=False, exclude_if=lambda value: not value)

    @property
    def accepted_types(self) -> tuple[DataType, ...]:
        return (self.data_type, *self.alternative_types)


class BlockDefinition(BaseModel):
    """Static description of a block, with no runtime state or logic."""

    model_config = ConfigDict(frozen=True)

    id: str = Field(pattern=_BLOCK_ID.pattern)
    name: str = Field(min_length=1)
    version: str = Field(min_length=1)
    description: str = ""
    category: str | None = Field(default=None, min_length=1)
    inputs: tuple[Port, ...] = ()
    outputs: tuple[Port, ...] = ()
    config_schema: dict[str, Any] = Field(
        default_factory=lambda: {"type": "object", "properties": {}}
    )
    _config_model: type[BaseModel] | None = PrivateAttr(default=None)

    @property
    def config_model(self) -> type[BaseModel] | None:
        return self._config_model

    @field_validator("category")
    @classmethod
    def _category_has_no_surrounding_whitespace(cls, category: str | None) -> str | None:
        if category is not None and (not category.strip() or category != category.strip()):
            raise ValueError("category must be non-empty and have no surrounding whitespace")
        return category

    @model_validator(mode="after")
    def _unique_port_names(self) -> BlockDefinition:
        if any(port.repeatable for port in self.outputs):
            raise ValueError("output ports cannot be repeatable")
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
        category: str | None = None,
        inputs: tuple[Port, ...] = (),
        outputs: tuple[Port, ...] = (),
        description: str = "",
    ) -> BlockDefinition:
        """Build a definition whose config schema is a Pydantic model's JSON Schema."""
        schema = config_model.model_json_schema()
        for field_name, field in config_model.model_fields.items():
            property_schema = schema.get("properties", {}).get(field_name)
            if property_schema is None or "default" in property_schema:
                continue
            if field.default_factory is list:
                property_schema["default"] = []
            elif field.default_factory is dict:
                property_schema["default"] = {}
        definition = cls(
            id=id,
            name=name,
            version=version,
            category=category,
            description=description,
            inputs=inputs,
            outputs=outputs,
            config_schema=schema,
        )
        definition._config_model = config_model
        return definition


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


BlockRunnerLike = (
    BlockRunner | LoggingBlockRunner | ContextualBlockRunner | ContextualLoggingBlockRunner
)
"""A runner with any of the optional log and context callbacks."""
