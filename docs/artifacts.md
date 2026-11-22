# Artifacts

Issue #3 adds local storage for outputs that are files rather than in-memory values, such as a model fitted by a block. The implementation lives in `operad_studio.artifacts`. There is no HTTP endpoint or database table here; artifacts are plain files and JSON metadata under the app data directory.

## Storage

`ArtifactStore` writes to `get_paths().artifacts` by default (`<home>/data/artifacts`), or to a directory passed to its constructor. It holds no global state: create one and pass it to the blocks that need it. Each artifact gets a random 128-bit id, stored as:

- `objects/<id>` — the raw bytes.
- `metadata/<id>.json` — its metadata.

Directories are created on first write, so a fresh home needs no setup.

## Emitting an artifact

A block emits an artifact by writing its bytes and returning an `ArtifactRef` from an output port declared with the `artifact` data type. `ArtifactStore.emitter(block=..., run=...)` binds the producing block and run so a runner only has to supply bytes and a kind:

```python
from operad_studio.artifacts import ArtifactStore
from operad_studio.blocks import ARTIFACT, BlockDefinition, Port

store = ArtifactStore()
emit = store.emitter(block="trainer", run="run-1")

def train(*, config, inputs):
    return {"model": emit(b"...", kind="model")}

TRAIN = BlockDefinition(
    id="trainer",
    name="Trainer",
    version="0.1.0",
    outputs=(Port(name="model", data_type=ARTIFACT),),
)
```

The run and block are supplied by the caller because runners do not yet receive run context; execution is a single in-process call. The registry and executor do not need to change: the reference is an ordinary value that flows along links like any other output.

## Metadata and reading

`ArtifactStore.write(data, *, kind, block, run)` returns an `ArtifactRef` with just an `id`. `get_metadata(ref)` returns an `ArtifactMetadata` with that `id`, the `kind`, the byte `size`, a SHA-256 `checksum`, and the producing `block` and `run`.

`read(ref)` returns the original bytes and checks their checksum first, so a modified file is detected. Both methods accept an `ArtifactRef` or a raw id string. A missing artifact raises `ArtifactNotFoundError`; tampered bytes or invalid metadata raise `ArtifactIntegrityError`.

```python
ref = emit(b"trained model", kind="model")
assert store.read(ref) == b"trained model"
assert store.get_metadata(ref).run == "run-1"
```

## Out of scope here

The [database schema](database.md#run-and-artifact-schema) has an `artifact_metadata` table, but the store still writes only files and JSON; persisting metadata there is later work. Run events and logs are [observable in memory](observability.md), and background execution is handled by the [run supervisor](runs.md).
