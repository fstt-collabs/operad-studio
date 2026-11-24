"""Data types carried by block ports.

A :class:`DataType` is a nominal kind (for example ``dataset`` or ``model``)
with type parameters for generic kinds (``list[number]``). Compatibility is
deliberately conservative: matching kinds with compatible parameters connect,
and ``any`` is a wildcard on either side.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, ValidationInfo, field_validator


class DataTypeKind(StrEnum):
    """Kinds a port can carry.

    ``dataset`` is tabular data, ``model`` is a fitted estimator, and
    ``artifact`` is a reference to persisted output, ``metrics`` is a named set
    of evaluation scores, and ``chart`` is a reference to a persisted plot.
    The remaining scalar and container kinds cover ordinary values passed
    between blocks.
    """

    ANY = "any"
    STRING = "string"
    NUMBER = "number"
    BOOLEAN = "boolean"
    LIST = "list"
    MAP = "map"
    DATASET = "dataset"
    MODEL = "model"
    ARTIFACT = "artifact"
    METRICS = "metrics"
    CHART = "chart"

    @property
    def arity(self) -> int:
        """Number of type parameters this kind takes."""
        match self:
            case DataTypeKind.LIST:
                return 1
            case DataTypeKind.MAP:
                return 2
            case _:
                return 0


class DataType(BaseModel):
    """A port data type: a kind plus zero or more type parameters."""

    model_config = ConfigDict(frozen=True, validate_default=True)

    kind: DataTypeKind
    parameters: tuple[DataType, ...] = ()

    @field_validator("parameters")
    @classmethod
    def _check_arity(
        cls, parameters: tuple[DataType, ...], info: ValidationInfo
    ) -> tuple[DataType, ...]:
        kind: DataTypeKind | None = info.data.get("kind")
        if kind is None:
            return parameters
        expected = kind.arity
        if len(parameters) != expected:
            raise ValueError(
                f"{kind.value} takes {expected} type parameter(s), got {len(parameters)}"
            )
        return parameters

    def __hash__(self) -> int:
        # Pydantic generates this at runtime for frozen models, but pyright
        # cannot infer it from `ConfigDict(frozen=True)`.
        return hash((self.kind, self.parameters))

    def __str__(self) -> str:
        if not self.parameters:
            return self.kind.value
        inner = ", ".join(str(parameter) for parameter in self.parameters)
        return f"{self.kind.value}[{inner}]"


ANY = DataType(kind=DataTypeKind.ANY)
STRING = DataType(kind=DataTypeKind.STRING)
NUMBER = DataType(kind=DataTypeKind.NUMBER)
BOOLEAN = DataType(kind=DataTypeKind.BOOLEAN)
DATASET = DataType(kind=DataTypeKind.DATASET)
MODEL = DataType(kind=DataTypeKind.MODEL)
ARTIFACT = DataType(kind=DataTypeKind.ARTIFACT)
METRICS = DataType(kind=DataTypeKind.METRICS)
CHART = DataType(kind=DataTypeKind.CHART)


def list_of(item: DataType) -> DataType:
    """Return the type of a list whose items have type ``item``."""
    return DataType(kind=DataTypeKind.LIST, parameters=(item,))


def map_of(key: DataType, value: DataType) -> DataType:
    """Return the type of a map with ``key`` and ``value`` types."""
    return DataType(kind=DataTypeKind.MAP, parameters=(key, value))


def is_compatible(source: DataType, target: DataType) -> bool:
    """Whether a ``source`` output can feed a ``target`` input.

    ``any`` matches anything on either side. Otherwise the kinds must match
    and generic parameters are checked pairwise. No implicit conversion or
    subtyping is assumed.
    """
    if source.kind is DataTypeKind.ANY or target.kind is DataTypeKind.ANY:
        return True
    if source.kind is not target.kind:
        return False
    if len(source.parameters) != len(target.parameters):
        return False
    return all(
        is_compatible(src, dst)
        for src, dst in zip(source.parameters, target.parameters, strict=True)
    )
