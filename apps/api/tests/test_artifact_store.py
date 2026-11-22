import hashlib
import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from operad_studio.artifacts import (
    ArtifactIntegrityError,
    ArtifactMetadata,
    ArtifactNotFoundError,
    ArtifactRef,
    ArtifactStore,
)
from operad_studio.blocks import (
    ARTIFACT,
    NUMBER,
    BlockDefinition,
    BlockRegistry,
    BlockRunnerRegistry,
    Port,
)
from operad_studio.paths import get_paths
from operad_studio.pipelines import PipelineExecutor, PipelineManager, RunStatus


def test_write_records_metadata_and_returns_reference(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path)

    ref = store.write(b"model bytes", kind="model", block="train", run="run-1")

    assert re.fullmatch(r"[0-9a-f]{32}", ref.id)
    assert store.get_metadata(ref) == ArtifactMetadata(
        id=ref.id,
        kind="model",
        size=11,
        checksum=hashlib.sha256(b"model bytes").hexdigest(),
        block="train",
        run="run-1",
    )
    assert (tmp_path / "objects" / ref.id).read_bytes() == b"model bytes"
    assert (tmp_path / "metadata" / f"{ref.id}.json").is_file()


def test_read_returns_the_original_bytes(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path)
    payload = b"\x00binary\xffpayload"

    ref = store.write(payload, kind="dataset", block="load", run="run-2")

    assert store.read(ref) == payload
    assert store.read(ref.id) == payload


def test_emitter_binds_block_and_run(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path)
    emit = store.emitter(block="trainer", run="run-3")

    first = emit(b"one", kind="model")
    second = emit(b"two", kind="model")

    assert first.id != second.id
    assert store.read(first) == b"one"
    assert (store.get_metadata(first).block, store.get_metadata(first).run) == (
        "trainer",
        "run-3",
    )
    assert (store.get_metadata(second).block, store.get_metadata(second).run) == (
        "trainer",
        "run-3",
    )


def test_unknown_artifact_is_reported(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path)

    with pytest.raises(ArtifactNotFoundError):
        store.read("0" * 32)
    with pytest.raises(ArtifactNotFoundError):
        store.get_metadata("../../etc/passwd")


def test_tampered_bytes_are_rejected(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path)
    ref = store.write(b"original", kind="model", block="train", run="run-4")
    (tmp_path / "objects" / ref.id).write_bytes(b"tampered")

    with pytest.raises(ArtifactIntegrityError, match="checksum"):
        store.read(ref)


def test_missing_object_is_reported(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path)
    ref = store.write(b"gone", kind="model", block="train", run="run-5")
    (tmp_path / "objects" / ref.id).unlink()

    with pytest.raises(ArtifactNotFoundError):
        store.read(ref)


def test_corrupt_metadata_is_rejected(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path)
    ref = store.write(b"data", kind="model", block="train", run="run-6")
    (tmp_path / "metadata" / f"{ref.id}.json").write_text(
        json.dumps({"id": ref.id}), encoding="utf-8"
    )

    with pytest.raises(ArtifactIntegrityError, match="invalid metadata"):
        store.get_metadata(ref)


def test_metadata_for_another_artifact_is_rejected(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path)
    ref = store.write(b"data", kind="model", block="train", run="run-6")
    other = ArtifactMetadata(
        id="f" * 32,
        kind="model",
        size=4,
        checksum=hashlib.sha256(b"data").hexdigest(),
        block="train",
        run="run-6",
    )
    (tmp_path / "metadata" / f"{ref.id}.json").write_text(other.model_dump_json(), encoding="utf-8")

    with pytest.raises(ArtifactIntegrityError, match="metadata for"):
        store.get_metadata(ref)


def test_default_root_is_the_app_artifact_directory() -> None:
    store = ArtifactStore()
    assert store.root == get_paths().artifacts

    ref = store.write(b"data", kind="model", block="train", run="run-7")

    assert store.read(ref) == b"data"


def test_artifact_reference_travels_through_a_pipeline(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path)
    payload = b"trained model"
    emit = store.emitter(block="trainer", run="run-8")

    def train(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
        return {"model": emit(payload, kind="model")}

    def inspect(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
        ref = inputs["model"]
        assert isinstance(ref, ArtifactRef)
        return {"size": len(store.read(ref))}

    trainer = BlockDefinition(
        id="trainer",
        name="Trainer",
        version="1.0.0",
        outputs=(Port(name="model", data_type=ARTIFACT),),
    )
    inspector = BlockDefinition(
        id="inspector",
        name="Inspector",
        version="1.0.0",
        inputs=(Port(name="model", data_type=ARTIFACT),),
        outputs=(Port(name="size", data_type=NUMBER),),
    )
    registry = BlockRegistry()
    registry.register(trainer)
    registry.register(inspector)
    runners = BlockRunnerRegistry()
    runners.register("trainer", train)
    runners.register("inspector", inspect)

    pipeline = PipelineManager(registry).parse(
        {
            "name": "artifact flow",
            "blocks": [{"id": "train", "block": "trainer"}, {"id": "check", "block": "inspector"}],
            "links": [
                {
                    "source": {"block": "train", "port": "model"},
                    "target": {"block": "check", "port": "model"},
                }
            ],
        }
    )
    run = PipelineExecutor(runners).run(pipeline)

    assert run.status is RunStatus.SUCCEEDED
    assert run.results[1].outputs == {"size": len(payload)}
    ref = run.results[0].outputs["model"]
    assert isinstance(ref, ArtifactRef)
    assert store.get_metadata(ref).run == "run-8"
