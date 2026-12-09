import assert from 'node:assert/strict'
import { test } from 'node:test'
import { configValue, defaultConfig, getConfigSchema, isConfigFieldVisible, updateBlockConfig } from '../src/lib/blocks.ts'

test('omitted settings display declared defaults without changing a saved config', () => {
  const schema = {
    properties: {
      kernel: { default: 'rbf' },
      random_state: { default: 23 },
      enabled: { default: true },
    },
    required: [],
  }
  const saved = { random_state: null, enabled: false }
  assert.equal(configValue(schema, saved, 'kernel'), 'rbf')
  assert.equal(configValue(schema, saved, 'random_state'), null)
  assert.equal(configValue(schema, saved, 'enabled'), false)
  assert.deepEqual(saved, { random_state: null, enabled: false })
})

test('new configurations skip hidden settings and do not invent required choices', () => {
  const definition = {
    config_schema: {
      properties: {
        kernel: { default: 'rbf' },
        degree: { default: 3, 'x-visible-when': { kernel: ['poly'] } },
        target: { enum: ['a', 'b'] },
      },
      required: ['target'],
    },
  }
  const schema = getConfigSchema(definition)
  assert.deepEqual(defaultConfig(definition), { kernel: 'rbf' })
  assert.equal(isConfigFieldVisible(schema, {}, 'degree'), false)
  assert.equal(isConfigFieldVisible(schema, { kernel: 'poly' }, 'degree'), true)
  assert.equal(configValue(schema, { kernel: 'poly' }, 'degree'), 3)
})

test('switching modes preserves inactive settings unless the schema calls for clearing them', () => {
  const schema = {
    properties: {
      shuffle: { default: true },
      seed: { default: null, 'x-visible-when': { shuffle: [true] } },
      stratify: { default: '', 'x-visible-when': { shuffle: [true] }, 'x-clear-when-hidden': true },
    },
    required: [],
  }
  const original = { seed: 7, stratify: 'label' }
  const updated = updateBlockConfig(schema, original, 'shuffle', false)
  assert.deepEqual(updated, { seed: 7, shuffle: false })
  assert.deepEqual(original, { seed: 7, stratify: 'label' })
  assert.equal(isConfigFieldVisible(schema, updated, 'seed'), false)
})

test('visibility can depend on mapping entries and a connected input type', () => {
  const schema = {
    properties: {
      format: {
        default: null,
        'x-visible-when': { columns: { someValue: ['datetime'] } },
        'x-clear-when-hidden': true,
      },
      target: { 'x-input-types': { data: ['dataset'] } },
    },
    required: [],
  }
  const config = { columns: { date: 'datetime' }, format: '%Y-%m-%d' }
  assert.equal(isConfigFieldVisible(schema, config, 'format'), true)
  assert.deepEqual(updateBlockConfig(schema, config, 'columns', { date: 'string' }), {
    columns: { date: 'string' },
  })
  assert.equal(isConfigFieldVisible(schema, config, 'target'), true)
  assert.equal(isConfigFieldVisible(schema, config, 'target', new Map([['data', 'tensor_dataset']])), false)
})
