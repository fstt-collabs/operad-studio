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

## Registry

`BlockRegistry` maps ids to definitions with `register`, `get`, `list` (sorted for stable discovery), and membership/length. Duplicate ids are rejected. It holds no global state: callers create one and pass it along, which keeps tests isolated and leaves room for plugin loading later.

`builtin_registry()` returns a fresh registry with the mock `source`, `transform`, and `sink` blocks. They declare ports and config schemas only — `source` produces a dataset, `transform` passes a dataset through, and `sink` consumes one.

## HTTP catalog

The API builds one registry at startup and keeps it on `app.state.block_registry`. `GET /api/blocks` lists its definitions sorted by id, and `GET /api/blocks/{id}` returns one definition or `404`. Each entry is the full `BlockDefinition`: ports with their data types and `required` flags, plus the config JSON Schema, so a frontend can render block choices and configuration forms without duplicating that metadata. Starting a run validates against the same registry, so a block added to it is immediately visible in both places.

## Out of scope here

Loading a pipeline file and validating links is covered by the [pipeline manager](pipelines.md) (#5). Running blocks is covered by the [execution engine](execution.md) (#2); persisting artifacts is covered by the [artifact store](artifacts.md) (#3).
