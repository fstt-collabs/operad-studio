import assert from 'node:assert/strict'
import { test } from 'node:test'
import { sameJsonValue } from '../src/lib/json.ts'

test('config equality ignores key insertion order and preserves array order', () => {
  const original = { targets: ['energy', 'hours'], options: { min: 0, max: 10 } }
  assert.equal(sameJsonValue(original, { options: { max: 10, min: 0 }, targets: ['energy', 'hours'] }), true)
  assert.equal(sameJsonValue(original, { ...original, targets: ['hours', 'energy'] }), false)
  assert.equal(sameJsonValue(original, { ...original, options: { min: 0, max: 9 } }), false)
  assert.equal(sameJsonValue(undefined, null), false)
})
