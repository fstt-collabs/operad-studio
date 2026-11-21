import pytest
from pydantic import ValidationError

from operad_studio.blocks.types import (
    ANY,
    DATASET,
    MODEL,
    NUMBER,
    STRING,
    DataType,
    DataTypeKind,
    is_compatible,
    list_of,
    map_of,
)


def test_generic_kinds_enforce_arity() -> None:
    with pytest.raises(ValidationError, match="takes 1 type parameter"):
        DataType(kind=DataTypeKind.LIST)
    with pytest.raises(ValidationError, match="takes 0 type parameter"):
        DataType(kind=DataTypeKind.DATASET, parameters=(NUMBER,))

    assert list_of(NUMBER).parameters == (NUMBER,)
    assert map_of(STRING, NUMBER).parameters == (STRING, NUMBER)


def test_string_form() -> None:
    assert str(DATASET) == "dataset"
    assert str(list_of(NUMBER)) == "list[number]"
    assert str(map_of(STRING, list_of(DATASET))) == "map[string, list[dataset]]"


def test_compatibility() -> None:
    assert is_compatible(DATASET, DATASET)
    assert not is_compatible(DATASET, MODEL)
    assert is_compatible(ANY, DATASET)
    assert is_compatible(DATASET, ANY)
    assert is_compatible(list_of(DATASET), list_of(ANY))
    assert not is_compatible(list_of(DATASET), list_of(MODEL))
    assert not is_compatible(list_of(NUMBER), map_of(STRING, NUMBER))
    assert is_compatible(map_of(ANY, NUMBER), map_of(STRING, ANY))
    assert not is_compatible(list_of(list_of(DATASET)), list_of(list_of(MODEL)))


def test_types_are_immutable_and_hashable() -> None:
    value = list_of(NUMBER)
    with pytest.raises(ValidationError):
        value.kind = DataTypeKind.MODEL
    assert len({value, list_of(NUMBER), DATASET}) == 2
