import assert from 'node:assert/strict'
import { test } from 'node:test'
import { definitionToGraph, graphToDefinition, samePipelineGraph, uniquePipelineName } from '../src/lib/graph.ts'
import { parsePipelineDefinition, resolvePipelineResources, serializePipelineDefinition } from '../src/lib/import.ts'

const dataset = { kind: 'dataset' }
const model = { kind: 'model' }
const catalog = [
  {
    id: 'src', name: 'Source', version: '1', description: '', inputs: [],
    outputs: [{ name: 'data', data_type: dataset, required: true }],
  },
  {
    id: 'mid', name: 'Mid', version: '1', description: '',
    inputs: [{ name: 'data', data_type: dataset, required: true }],
    outputs: [
      { name: 'data', data_type: dataset, required: true },
      { name: 'model', data_type: model, required: true },
    ],
  },
  {
    id: 'pair', name: 'Pair', version: '1', description: '',
    inputs: [{ name: 'data', data_type: dataset, required: true }],
    outputs: [{ name: 'data', data_type: dataset, required: true }],
  },
  {
    id: 'sink', name: 'Sink', version: '1', description: '',
    inputs: [
      { name: 'data', data_type: dataset, required: true },
      { name: 'model', data_type: model, required: true },
    ],
    outputs: [],
  },
  {
    id: 'collect', name: 'Collect', version: '1', description: '',
    inputs: [{ name: 'items', data_type: dataset, required: true, repeatable: true }],
    outputs: [{ name: 'data', data_type: dataset, required: true }],
  },
]

const baseBlocks = [
  { id: 'a', block: 'src', config: {} },
  { id: 'b', block: 'mid', config: {} },
  { id: 'c', block: 'sink', config: {} },
]
const baseLinks = [
  { source: { block: 'a', port: 'data' }, target: { block: 'b', port: 'data' } },
  { source: { block: 'b', port: 'data' }, target: { block: 'c', port: 'data' } },
  { source: { block: 'b', port: 'model' }, target: { block: 'c', port: 'model' } },
]

test('samePipelineGraph ignores block and plain link order', () => {
  const left = { name: 'P', blocks: baseBlocks, links: baseLinks }
  const right = {
    name: 'P',
    blocks: [...baseBlocks].reverse(),
    links: [...baseLinks].reverse(),
  }
  assert.equal(samePipelineGraph(left, right), true)
})

test('samePipelineGraph keeps repeatable link order significant', () => {
  const blocks = [
    { id: 'a', block: 'src', config: {} },
    { id: 'b', block: 'src', config: {} },
    { id: 'join', block: 'collect', config: {} },
  ]
  const forward = [
    { source: { block: 'a', port: 'data' }, target: { block: 'join', port: 'items', slot: 'u1' } },
    { source: { block: 'b', port: 'data' }, target: { block: 'join', port: 'items', slot: 'u2' } },
  ]
  const swapped = [...forward].reverse()
  assert.equal(
    samePipelineGraph({ name: 'P', blocks, links: forward }, { name: 'P', blocks, links: swapped }),
    false,
  )
  assert.equal(
    samePipelineGraph({ name: 'P', blocks, links: forward }, { name: 'P', blocks, links: forward }),
    true,
  )
})

test('unknown blocks survive a canvas round-trip as placeholders', () => {
  const definition = {
    name: 'P',
    blocks: [
      { id: 'mystery', block: 'gone.block', config: { x: 1 }, position: { x: 0, y: 0 } },
      { id: 'end', block: 'sink', config: {}, position: { x: 300, y: 0 } },
    ],
    links: [
      { source: { block: 'mystery', port: 'data' }, target: { block: 'end', port: 'model' } },
    ],
  }
  const graph = definitionToGraph(definition, catalog)
  assert.deepEqual(graph.nodes.map((node) => node.id), ['mystery', 'end'])
  assert.equal(graph.nodes[0].data.definition.id, 'gone.block')
  assert.deepEqual(graph.nodes[0].data.definition.outputs.map((port) => port.name), ['data'])

  const roundTripped = graphToDefinition('P', graph.nodes, graph.edges)
  const kept = roundTripped.blocks.find((block) => block.id === 'mystery')
  assert.equal(kept.block, 'gone.block')
  assert.deepEqual(kept.config, { x: 1 })
  assert.equal(roundTripped.links.length, 1)
})

function parse(definition) {
  return parsePipelineDefinition(JSON.stringify(definition), catalog)
}

function pipe(blocks, links) {
  return { name: 'P', blocks, links }
}

test('import accepts a valid definition with repeatable slots', () => {
  const parsed = parse(pipe(
    [
      { id: 'a', block: 'src', config: {} },
      { id: 'b', block: 'src', config: {} },
      { id: 'join', block: 'collect', config: {} },
    ],
    [
      { source: { block: 'a', port: 'data' }, target: { block: 'join', port: 'items', slot: 'u1' } },
      { source: { block: 'b', port: 'data' }, target: { block: 'join', port: 'items', slot: 'u2' } },
    ],
  ))
  assert.equal(parsed.links.length, 2)
})

test('import rejects duplicate, self, cyclic, incompatible, and crowded links', () => {
  const src = { id: 'a', block: 'src', config: {} }
  const src2 = { id: 'a2', block: 'src', config: {} }
  const mid = { id: 'b', block: 'mid', config: {} }
  const link = (source, target) => ({ source, target })

  assert.throws(
    () => parse(pipe([src, mid], [
      link({ block: 'a', port: 'data' }, { block: 'b', port: 'data' }),
      link({ block: 'a', port: 'data' }, { block: 'b', port: 'data' }),
    ])),
    /duplicates/,
  )
  assert.throws(
    () => parse(pipe([mid], [link({ block: 'b', port: 'data' }, { block: 'b', port: 'data' })])),
    /to itself/,
  )
  assert.throws(
    () => parse(pipe([src, src2, mid], [
      link({ block: 'a', port: 'data' }, { block: 'b', port: 'data' }),
      link({ block: 'a2', port: 'data' }, { block: 'b', port: 'data' }),
    ])),
    /second link/,
  )
  assert.throws(
    () => parse(pipe([src, { id: 'c', block: 'sink', config: {} }], [
      link({ block: 'a', port: 'data' }, { block: 'c', port: 'model' }),
    ])),
    /incompatible/,
  )
  assert.throws(
    () => parse(pipe(
      [
        { id: 'p1', block: 'pair', config: {} },
        { id: 'p2', block: 'pair', config: {} },
      ],
      [
        link({ block: 'p1', port: 'data' }, { block: 'p2', port: 'data' }),
        link({ block: 'p2', port: 'data' }, { block: 'p1', port: 'data' }),
      ],
    )),
    /cycle/,
  )
})

test('versioned pipeline transfer retains the recorded block version and canvas positions', () => {
  const definition = pipe([
    { id: 'source', block: 'src', block_version: 'old', config: {}, position: { x: 10, y: 35 } },
    { id: 'target', block: 'mid', config: {} },
  ], [{ source: { block: 'source', port: 'data' }, target: { block: 'target', port: 'data' } }])
  const text = serializePipelineDefinition(definition)
  const restored = parsePipelineDefinition(text, catalog)
  const graph = definitionToGraph(restored, catalog)
  const exported = graphToDefinition(restored.name, graph.nodes, graph.edges)
  assert.deepEqual(exported.blocks[0], definition.blocks[0])
  assert.equal(exported.blocks[1].block_version, null)
  assert.throws(() => parsePipelineDefinition(text.replace('"version": 1', '"version": 3'), catalog), /Unsupported pipeline format version 3/)
})

test('import catches API-incompatible IDs and duplicate names stay within the limit', () => {
  assert.throws(() => parse(pipe([{ id: 'Load-1', block: 'src', config: {} }], [])), /lowercase letter/)
  const name = 'n'.repeat(100)
  const next = uniquePipelineName([name], name)
  assert.equal(next.length, 100)
  assert.match(next, / 2$/)
})

test('standalone import identifies missing resources by block', () => {
  const definition = pipe([
    { id: 'first', block: 'src', config: { file_id: 'included' } },
    { id: 'second', block: 'src', config: { file_id: 'outside', artifact_id: 'outside' } },
  ], [])
  const { definition: imported, warnings } = resolvePipelineResources(definition, { data_files: [{ id: 'included' }], artifacts: [] })
  assert.equal(warnings.length, 2)
  assert.ok(warnings.every((warning) => warning.startsWith('second:')))
  assert.deepEqual(imported.blocks.map(({ config }) => config), [{ file_id: 'included' }, {}])
})
