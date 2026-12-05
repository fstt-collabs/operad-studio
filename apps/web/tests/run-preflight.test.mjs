import assert from 'node:assert/strict'
import { test } from 'node:test'
import { checkRun, INVALID_BLOCK_CONFIG } from '../src/lib/validation.ts'

const configError = {
  code: INVALID_BLOCK_CONFIG,
  severity: 'error',
  message: 'String should have at least 1 character',
  block: 'load',
  field_path: ['path'],
}

test('Save & run waits for validation of the corrected draft', async () => {
  const previous = { valid: false, issues: [configError] }
  assert.deepEqual(await checkRun(async () => previous, true), {
    kind: 'blocked', issues: [configError], saveDraft: true,
  })

  const response = Promise.withResolvers()
  let decision
  const pending = checkRun(() => response.promise, true).then((result) => {
    decision = result
  })
  await Promise.resolve()
  assert.equal(decision, undefined)
  response.resolve({ valid: true, issues: [] })
  await pending
  assert.deepEqual(decision, { kind: 'run' })
})

test('Run blocks an invalid draft without saving it', async () => {
  const decision = await checkRun(async () => ({ valid: false, issues: [configError] }), false)
  assert.deepEqual(decision, { kind: 'blocked', issues: [configError], saveDraft: false })
})
