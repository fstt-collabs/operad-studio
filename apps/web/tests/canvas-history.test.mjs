import assert from 'node:assert/strict'
import { test } from 'node:test'
import { beforeCanvasMove, CanvasHistory, captureCanvasPositions, withoutCanvasSelection } from '../src/lib/canvas-history.ts'

test('undo and redo are unavailable before any edits', () => {
  const history = new CanvasHistory()
  const graph = { nodes: [], edges: [] }

  assert.equal(history.canUndo, false)
  assert.equal(history.canRedo, false)
  assert.equal(history.undo(graph), null)
  assert.equal(history.redo(graph), null)
})

test('undo and redo restore adjacent graph states in order', () => {
  const history = new CanvasHistory()
  const first = { nodes: [], edges: [] }
  const second = { nodes: ['source'], edges: [] }
  const third = { nodes: ['source', 'output'], edges: ['source-output'] }
  history.record(first)
  history.record(second)

  assert.equal(history.canUndo, true)
  assert.equal(history.undo(third), second)
  assert.equal(history.undo(second), first)
  assert.equal(history.canUndo, false)
  assert.equal(history.canRedo, true)
  assert.equal(history.redo(first), second)
  assert.equal(history.redo(second), third)
  assert.equal(history.canRedo, false)
})

test('recording an edit after undo replaces the redo path', () => {
  const history = new CanvasHistory()
  const original = { nodes: ['source'], edges: [] }
  const added = { nodes: ['source', 'output'], edges: [] }
  const removed = { nodes: [], edges: [] }
  history.record(original)
  assert.equal(history.undo(added), original)
  history.record(original)

  assert.equal(history.redo(removed), null)
  assert.equal(history.undo(removed), original)
  assert.equal(history.redo(original), removed)
})

test('old edits are evicted and loading a document clears both directions', () => {
  const history = new CanvasHistory()
  for (let index = 0; index < 101; index += 1) history.record({ index })

  let current = { index: 101 }
  for (let index = 100; index >= 1; index -= 1) {
    current = history.undo(current)
    assert.deepEqual(current, { index })
  }
  assert.equal(history.undo(current), null)
  assert.equal(history.redo(current).index, 2)

  history.clear()
  assert.equal(history.canUndo, false)
  assert.equal(history.canRedo, false)
})

test('clearing visual selection preserves unaffected elements and saved references', () => {
  const source = { id: 'source', selected: true }
  const output = { id: 'output' }
  const edge = { id: 'link', selected: true }
  const graph = { nodes: [source, output], edges: [edge] }
  const cleared = withoutCanvasSelection(graph)

  assert.equal(cleared.nodes[0].selected, false)
  assert.equal(cleared.nodes[1], output)
  assert.equal(cleared.edges[0].selected, false)
  assert.equal(source.selected, true)
  assert.equal(edge.selected, true)
  assert.equal(withoutCanvasSelection(cleared), cleared)
})

test('a drag undo restores coordinates and preserves current config and connections', () => {
  const source = { id: 'source', position: { x: 10, y: 20 } }
  const positions = captureCanvasPositions([source])
  assert.equal(beforeCanvasMove({ nodes: [source], edges: [] }, positions), null)

  const config = { strategy: 'mean' }
  const moved = { ...source, data: { config }, position: { x: 40, y: 70 }, dragging: true }
  const newNode = { id: 'output', position: { x: 200, y: 20 } }
  const edges = [{ id: 'new-link' }]
  const previous = beforeCanvasMove({ nodes: [moved, newNode], edges }, positions)

  assert.deepEqual(previous.nodes[0].position, source.position)
  assert.equal(previous.nodes[0].dragging, false)
  assert.equal(previous.nodes[0].data.config, config)
  assert.equal(previous.nodes[1].position, newNode.position)
  assert.equal(previous.edges, edges)
  assert.deepEqual(moved.position, { x: 40, y: 70 })
})
