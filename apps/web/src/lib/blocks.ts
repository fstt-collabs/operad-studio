import type { BlockDefinition, DataType } from '../api/types'

export type SchemaValue = string | number | boolean | null

export type ConfigField = {
  type?: string
  title?: string
  description?: string
  default?: unknown
  enum?: SchemaValue[]
  const?: SchemaValue
  anyOf?: Array<{
    type?: string
    enum?: SchemaValue[]
    const?: SchemaValue
    minimum?: number
    maximum?: number
    exclusiveMinimum?: number
    exclusiveMaximum?: number
  }>
  items?: { type?: string; enum?: SchemaValue[] }
  additionalProperties?: ConfigField
  minimum?: number
  maximum?: number
  exclusiveMinimum?: number
  exclusiveMaximum?: number
  minLength?: number
  maxLength?: number
  pattern?: string
  minItems?: number
  minProperties?: number
}

export type ConfigSchema = {
  properties: Record<string, ConfigField>
  required: string[]
}

export type BlockGroup = {
  label: string
  blocks: BlockDefinition[]
}

export function getConfigSchema(definition: BlockDefinition): ConfigSchema {
  const schema = definition.config_schema
  const properties = schema.properties
  const required = schema.required
  return {
    properties: properties && typeof properties === 'object' && !Array.isArray(properties)
      ? properties as Record<string, ConfigField>
      : {},
    required: Array.isArray(required) ? required.filter((value): value is string => typeof value === 'string') : [],
  }
}

export function defaultConfig(definition: BlockDefinition): Record<string, unknown> {
  const schema = getConfigSchema(definition)
  return Object.fromEntries(Object.entries(schema.properties).flatMap(([key, field]) => {
    if ('default' in field) return [[key, field.default]]
    if (field.type === 'array') return [[key, []]]
    if (field.type === 'object') return [[key, {}]]
    if (field.type === 'boolean') return [[key, false]]
    if (field.enum?.length) return [[key, field.enum[0]]]
    if (schema.required.includes(key)) return [[key, field.type === 'number' || field.type === 'integer' ? undefined : '']]
    return []
  }))
}

export function groupBlocks(blocks: BlockDefinition[]): BlockGroup[] {
  const groups = new Map<string, BlockDefinition[]>()
  const add = (label: string, block: BlockDefinition) => {
    const current = groups.get(label) ?? []
    current.push(block)
    groups.set(label, current)
  }
  for (const block of blocks) {
    const prefix = block.id.split('.')[0]
    if (prefix === 'test' || ['source', 'transform', 'sink'].includes(block.id)) {
      add('Test', block)
    } else if (prefix === 'artifact' || block.id === 'model.load' || block.id === 'deep_learning.load_checkpoint') {
      add('Artifacts', block)
    } else if (prefix === 'eval') {
      add('Evaluation', block)
    } else if (prefix === 'viz') {
      add('Visualization', block)
    } else if (prefix === 'export') {
      add('Export', block)
    } else if (prefix === 'deep_learning') {
      add('Deep learning', block)
    } else if (prefix === 'model' && /predict|transform/.test(block.id)) {
      add('Inference', block)
    } else if (prefix === 'model') {
      add('Train', block)
    } else if (prefix === 'data') {
      add('Data input', block)
    } else if (prefix === 'features') {
      add('Prepare & transform', block)
    } else {
      add('Other', block)
    }
  }
  const order = [
    'Data input',
    'Prepare & transform',
    'Train',
    'Inference',
    'Evaluation',
    'Visualization',
    'Deep learning',
    'Artifacts',
    'Export',
    'Test',
    'Other',
  ]
  return order.flatMap((label) => {
    const entries = groups.get(label)
    return entries ? [{ label, blocks: entries }] : []
  })
}

export function formatType(type: DataType): string {
  const base = type.kind === 'list' || type.kind === 'map'
    ? `${type.kind}[${(type.parameters ?? []).map(formatType).join(', ')}]`
    : type.kind
  return base.replace('_', ' ')
}

export function areTypesCompatible(source: DataType, target: DataType): boolean {
  if (source.kind === 'any' || target.kind === 'any') return true
  if (source.kind !== target.kind) return false
  const sourceParameters = source.parameters ?? []
  const targetParameters = target.parameters ?? []
  if (sourceParameters.length !== targetParameters.length) return false
  return sourceParameters.every((parameter, index) => {
    const other = targetParameters[index]
    return other !== undefined && areTypesCompatible(parameter, other)
  })
}
