# Block definitions

This note records the contracts introduced for issue #4 and the runner contract added by [execution](execution.md) (#2). It is the base that pipeline definition/wiring (#5) builds on. The implementation lives in `operad_studio.blocks`.

## Contracts

A `BlockDefinition` is immutable metadata:

- `id` — stable dotted identifier, e.g. `source` or `builtin.source`.
- `name`, `version`, `description` — human-facing details.
- `inputs`, `outputs` — ordered `Port` tuples; names are unique within each side.
- `config_schema` — JSON Schema for the block's configuration. Build it from a Pydantic model with `BlockDefinition.from_config_model(...)` so validation and documentation come from one place.

A `Port` has a `name` (lowercase identifier), a `data_type`, and a `required` flag (default `true`). `required` is meant for inputs; pipeline validation will reject a definition that leaves a required input unconnected.

## Data types

`DataType` is a nominal `kind` with optional type parameters. Kinds: `any`, `string`, `number`, `boolean`, `dataset`, `model`, `artifact`, plus the containers `list[T]` and `map[K, V]` via `list_of(...)` and `map_of(...)`. Arity is validated, and the types are immutable and hashable.

`is_compatible(source, target)` decides whether an output may feed an input: `any` matches anything on either side; otherwise kinds must match and generic parameters are checked pairwise. There is no implicit conversion or subtyping yet — a block that expects a `model` does not accept an `artifact`.

This is intentionally narrow. Adding a kind, a conversion rule, or a subtype edge is a deliberate change to this one function, and #5 can use it directly for its "incompatible port type" check.

## Values on ports

`DataType` describes a kind; the concrete Python value for each kind is fixed in `operad_studio.blocks.values`. A `dataset` port carries a `Dataset` wrapping a pandas DataFrame, a `model` port carries a `Model` with a fitted estimator, and an `artifact` port carries an `ArtifactRef`. The `as_dataset` and `as_artifact` helpers return those values or raise a clear `TypeError`, so a real block never has to guess at the shape of an incoming value. Mock runners can still pass arbitrary values; a real block rejects anything else.

A dataset is always copied before a block changes it, so upstream values are never mutated. Both payloads implement `as_record()`: the [executor](execution.md#results) stores that compact summary on the run while the live objects keep flowing to downstream runners. This is the cross-block representation chosen for #35.

## Registry

`BlockRegistry` maps ids to definitions with `register`, `get`, `list` (sorted for stable discovery), and membership/length. Duplicate ids are rejected. It holds no global state: callers create one and pass it along, which keeps tests isolated and leaves room for plugin loading later.

`builtin_registry()` returns a fresh registry with three mock blocks (`source`, `transform`, `sink`) and nine real ones from `operad_studio.blocks.real` and `operad_studio.blocks.deep_learning`:

| Block id | What it does |
| --- | --- |
| `data.load_csv` | Reads a project data file as CSV into a `Dataset`. |
| `features.scale` | Standardizes numeric columns into a new `Dataset`. |
| `model.train` | Fits a linear regression and emits a `Model` plus a fitted model artifact. |
| `export.file` | Writes an artifact's bytes to a file under `<home>/outputs`. |
| `deep_learning.mlp_train` | Fits a feed-forward MLP on tabular data and emits a `Model` plus a PyTorch checkpoint artifact. |
| `deep_learning.mlp_predict` | Runs inference with a trained neural network and appends predictions as a new column on the `Dataset`. |
| `deep_learning.cnn_train` | Fits a 1D CNN on tabular or sequence data and emits a `Model` plus a PyTorch checkpoint artifact. |
| `deep_learning.transformer_train` | Fits a transformer encoder on tabular or sequence data and emits a `Model` plus a PyTorch checkpoint artifact. |
| `deep_learning.load_checkpoint` | Restores a trained neural network `Model` from a checkpoint artifact. |

The mocks keep exercising the contracts with trivial values. The real blocks use [block context](execution.md#runner-context) to read stored files and persist artifacts, and they compose into one end-to-end pipeline: `data.load_csv` → `features.scale` → `model.train` → `export.file`. `builtin_runner_registry()` carries the matching runners; a runner that declares `log` or `context` receives those services automatically.

The deep learning blocks in `operad_studio.blocks.deep_learning` extend this with PyTorch-backed architectures: MLP, 1D CNN, and Transformer models, alongside a checkpoint restoration block and unified inference. Training blocks accept regression and classification tasks, and checkpoint artifacts can be loaded with `torch.load` or `deep_learning.load_checkpoint` for inspection, downstream evaluation, or export.

These four are a thin reference layer, not a finished modeling library: each shows one use of the contracts in as few lines as practical. Implement actual blocks (a KMeans trainer, for example) by copying the pattern, not by extending these.

## Adding a block

Definitions and runners live side by side but stay separate: a definition is immutable metadata, while a runner holds the logic. See [how to add a block](how-to-add-a-block.md) for the full recipe, including registration, tests, and docs.

## HTTP catalog

The API builds one registry at startup and keeps it on `app.state.block_registry`. `GET /api/blocks` lists its definitions sorted by id, and `GET /api/blocks/{id}` returns one definition or `404`. Each entry is the full `BlockDefinition`: ports with their data types and `required` flags, plus the config JSON Schema, so a frontend can render block choices and configuration forms without duplicating that metadata. Starting a run validates against the same registry, so a block added to it is immediately visible in both places.

## Out of scope here

Loading a pipeline file and validating links is covered by the [pipeline manager](pipelines.md) (#5). Running blocks is covered by the [execution engine](execution.md) (#2); persisting artifacts is covered by the [artifact store](artifacts.md) (#3).
