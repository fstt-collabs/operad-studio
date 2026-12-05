import assert from 'node:assert/strict'
import { test } from 'node:test'
import { CanvasHistory } from '../src/lib/canvas-history.ts'

test('undo and redo are unavailable before any edits', () => {
  const history = new CanvasHistory()
  const graph = { nodes: [], edges: [] }

  assert.equal(history.canUndo, false)
  assert.equal(history.canRedo, false)
  assert.equal(history.undo(graph), null)
  assert.equal(history.redo(graph), null)
})
