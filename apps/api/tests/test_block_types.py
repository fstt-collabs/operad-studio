import pytest
import torch
from pydantic import ValidationError

from operad_studio.blocks.types import (
    ANY,
    DATASET,
    MODEL,
    NUMBER,
    STRING,
    TENSOR_DATASET,
    DataType,
    DataTypeKind,
    is_compatible,
    list_of,
    map_of,
)
from operad_studio.blocks.values import TensorDataset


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


def test_tensor_dataset_port_and_record() -> None:
    assert DataType.model_validate({"kind": "tensor_dataset"}) == TENSOR_DATASET
    assert is_compatible(TENSOR_DATASET, TENSOR_DATASET)
    assert not is_compatible(TENSOR_DATASET, DATASET)
    assert not is_compatible(DATASET, TENSOR_DATASET)

    value = TensorDataset(
        features=torch.tensor([[1, 2], [3, 0]]),
        labels=("first", "second"),
        attention_mask=torch.tensor([[True, True], [True, False]]),
    )
    assert value.as_record() == {
        "kind": "tensor_dataset",
        "rows": 2,
        "features": {"shape": [2, 2], "dtype": "torch.int64"},
        "labeled": True,
        "attention_mask": {"shape": [2, 2], "dtype": "torch.bool"},
    }

    with pytest.raises(ValueError, match="align with feature rows"):
        TensorDataset(value.features, labels=("first",))
    with pytest.raises(ValueError, match="same shape"):
        TensorDataset(value.features, attention_mask=torch.ones(2, 1))
