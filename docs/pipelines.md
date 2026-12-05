# Pipeline definitions

The pipeline manager turns a JSON definition into a validated, ordered DAG of blocks using the contracts from [blocks](blocks.md). There is no execution logic here; that belongs to the [execution engine](execution.md). The implementation lives in `operad_studio.pipelines`.

## Format

A definition is a JSON object with a `name`, a non-empty list of `blocks`, and a list of `links`:

```json
{
  "name": "example",
  "blocks": [
    { "id": "load", "block": "source", "config": { "path": "in.csv" } },
    { "id": "scale", "block": "transform", "config": { "strategy": "scale" } },
    { "id": "save", "block": "sink", "config": { "path": "out.csv" } }
  ],
  "links": [
    { "source": { "block": "load", "port": "data" },
      "target": { "block": "scale", "port": "data" } },
    { "source": { "block": "scale", "port": "data" },
      "target": { "block": "save", "port": "data" } }
  ]
}
```

- `blocks[].id` is a per-pipeline identifier (lowercase identifier, e.g. `load`).
- `blocks[].block` is a **block id** from the registry (e.g. `source`, or a dotted id such as `builtin.source`).
- `blocks[].config` is a JSON object passed through to the block. It defaults to `{}`.
- `blocks[].position` is an optional `{ "x": <number>, "y": <number> }` canvas coordinate used by the editor. It has no effect on execution; definitions without positions are laid out automatically.
- A link names an output port on one instance (`source`) and an input port on another (`target`), each as `{ "block": <instance id>, "port": <name> }`. A link into a repeatable input also carries a `slot` on the target: `{ "block": <instance id>, "port": <name>, "slot": <id> }`. Slot ids contain letters, numbers, underscores, or hyphens and are unique per input port.

## Validation

`PipelineManager` resolves a definition against a `BlockRegistry` and rejects invalid input with a `PipelineDefinitionError` subclass whose message names the offending instance and port:

| Error | Meaning |
| --- | --- |
| `DuplicateBlockInstanceError` | Two instances share the same `id`. |
| `UnknownBlockError` | A block id or link endpoint is not known. |
| `UnknownPortError` | A link names a port the block does not declare. |
| `MissingRequiredInputError` | A required input has no incoming link. |
| `MultipleInputLinksError` | More than one link feeds the same input port, or the same slot of a repeatable input. |
| `IncompatiblePortTypeError` | `is_compatible()` rejects the output/input types. |
| `CycleError` | The links contain a cycle, so no execution order exists. |

Fan-in and fan-out are allowed: one output can feed several inputs, and one block can take inputs from several upstream blocks. A non-repeatable input port accepts only one link. A repeatable input accepts any number, one per slot, and keeps them in definition link order; adding, removing, or reordering links does not affect the slot ids of the others. A repeatable link without a slot, or a slot on a non-repeatable input, is rejected (`missing_slot` and `unexpected_slot` in a draft report).

## Validating a draft

`PipelineManager.validate(data)` runs the same rules without raising and returns a `ValidationReport`:

```json
{
  "valid": false,
  "issues": [
    {
      "code": "unknown_port",
      "message": "unknown input port 'wrong' on block 'save'",
      "severity": "error",
      "block": "save",
      "port": "wrong",
      "side": "input"
    }
  ]
}
```

Every issue is reported, not just the first. Missing required inputs use severity `warning` because an unconnected input is expected while a user is still wiring a block; all other issues are `error`. `valid` is true only when there are no issues at all. A UI can call `POST /api/pipelines/validate` with the draft graph on every change (debounced) and highlight `block`, `port`, and `side` directly; the request accepts empty names and empty block lists so a blank canvas gets a structured `invalid_definition` issue instead of an HTTP error. The endpoint does not store anything or start a run.

Config values are carried through as data. Validating them against the block's `config_schema` needs a JSON Schema validator and is not done here; the manager checks only that config is a JSON object.

## Wiring output

`load(path)` reads a JSON file; `parse(mapping)` validates an in-memory definition. Both return a `WiredPipeline`:

- `name` — the definition name.
- `steps` — block instances in **execution order** (topologically sorted). Ties are broken by instance id, so a graph with several independent roots or branches always gets the same order. With no links, isolated blocks come first in id order.
- Each `WiredBlock` has its `id`, the registered `definition`, its `config`, `inputs` (a mapping from input port name to `InputBinding(block, port)` describing the upstream output that feeds it), and `repeatable_inputs` (a mapping from repeatable input port name to an ordered tuple of `InputBinding`s).

```python
from operad_studio.blocks import builtin_registry
from operad_studio.pipelines import PipelineManager

pipeline = PipelineManager(builtin_registry()).load("pipeline.json")
for step in pipeline.steps:
    print(step.id, step.definition.id, step.inputs)
```

## Persistence

A definition can be stored under a project in `app.db` instead of a JSON file. `POST /api/projects/{project_id}/pipelines` accepts a `name` and a `definition`, `GET /api/projects/{project_id}/pipelines` lists a project's pipelines, and `GET /api/pipelines/{pipeline_id}` returns the stored definition. `operad_studio.api.pipeline_store.PipelineStore` is the writer; the manager still validates the definition only when a run starts. See [projects](projects.md#pipelines) and the [database schema](database.md#pipeline-schema).

`PipelineManager.load(path)` remains available for local JSON files. `POST /api/runs` takes a stored pipeline id, loads its definition, and starts a [background run](runs.md#starting-a-run); a request body carrying a whole definition is not accepted.

## Editing in the workspace

Undo and redo cover canvas additions, deletions, connections, moves, layout, and block settings. Removing a block and its attached links counts as one edit. Use the canvas controls or Ctrl/Cmd+Z and Ctrl/Cmd+Shift+Z. Each open canvas keeps up to 100 edits. Opening another pipeline or opening a copy starts a fresh history. A new edit after Undo replaces the pending Redo sequence.

Column fields offer suggestions when a connected dataset's columns can be determined. The picker names the upstream file and the field still accepts typed values.

The Chromium regression suite starts the built app with a temporary home and SQLite database. Run the following commands from `apps/web` with Node and uv installed.

```sh
npm ci
npx playwright install chromium
npm run test:browser
```

Set `OPERAD_BROWSER_TEST_PORT` if the default loopback port, 4178, is in use.

## Out of scope here

Running blocks is covered by the [execution engine](execution.md). Storing artifacts is covered by the [artifact store](artifacts.md), and starting runs over HTTP by the [run supervisor](runs.md).
