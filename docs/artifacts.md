# Artifacts

Outputs that are files rather than in-memory values, such as a model fitted by a block, are stored locally. The implementation lives in `operad_studio.artifacts`. There is no HTTP endpoint or database table here; artifacts are plain files and JSON metadata under the app data directory.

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

The executor supplies the run and block through a [runner context](execution.md#runner-context): a runner declares `context` and calls `context.emit_artifact(data, kind=...)`, which uses the emitter bound to the current block and run. The reference is an ordinary value that flows along links like any other output. `model.train` emits a pickled estimator this way and returns both a `Model` payload and the artifact reference; `export.file` consumes that reference and writes the stored bytes to a file under `<home>/outputs`.

Plots and charts use the same mechanism: emit the encoded image bytes with `kind="plot"` and pass the resulting `ArtifactRef` through an `artifact` port. Consumers read the bytes with `context.read_artifact(ref)`.

Pickled estimators are trusted local data: the checksum below detects corruption, not forgery, so only unpickle artifacts your own studio produced.

## Metadata and reading

`ArtifactStore.write(data, *, kind, block, run)` returns an `ArtifactRef` with just an `id`. `get_metadata(ref)` returns an `ArtifactMetadata` with that `id`, the `kind`, the byte `size`, a SHA-256 `checksum`, and the producing `block` and `run`.

`read(ref)` returns the original bytes and checks their checksum first, so a modified file is detected. Both methods accept an `ArtifactRef` or a raw id string. A runner can call the same method through `context.read_artifact(ref)` (and inspect metadata via `context.get_artifact_metadata(ref)`), which is how `export.file` gets the bytes it writes. A missing artifact raises `ArtifactNotFoundError`; tampered bytes or invalid metadata raise `ArtifactIntegrityError`.

To reuse a persisted model or fitted transformer from an earlier run without retraining, `artifact.load` resolves an `artifact_id` (with optional `expected_kind` verification) into an `ArtifactRef` output, and `model.load` takes an `artifact` input port and deserializes it back into a `Model` value. Persisted models are pickled estimators and thus treated as trusted local data: only load artifacts produced by your own studio.

```python
ref = emit(b"trained model", kind="model")
assert store.read(ref) == b"trained model"
assert store.get_metadata(ref).run == "run-1"
```

## Out of scope here

The [database schema](database.md#run-and-artifact-schema) also has an `artifact_metadata` table. Pass a database session factory to write it alongside the JSON file:

```python
from operad_studio.api.db import SessionLocal
from operad_studio.artifacts import ArtifactStore

store = ArtifactStore(session_factory=SessionLocal)
ref = store.write(data, kind="model", block="trainer", run="run-1")
```

The row carries the same id, kind, size, checksum, and block. Its `run_id` is set only when that run is already persisted; otherwise it stays null, matching the [schema](database.md#run-and-artifact-schema). A standalone `ArtifactStore()` with no session factory remains file-only, and the app creates a database-backed store on startup. Run events and logs are [observable in memory](observability.md), and background execution is handled by the [run supervisor](runs.md).

Artifacts are run-scoped intermediates: `operad_studio.artifacts.cleanup.discard_run_artifacts()` removes the files and metadata rows of a run that was cancelled or whose worker crashed, while exported copies in `outputs/` or a project are left alone as user files. Leftovers from an interrupted write are swept at startup.
