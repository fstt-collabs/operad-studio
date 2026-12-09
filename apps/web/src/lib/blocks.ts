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
  'x-visible-when'?: Record<string, SchemaValue[] | { someValue: SchemaValue[] }>
  'x-clear-when-hidden'?: boolean
  'x-required-when-visible'?: boolean
  'x-input-types'?: Record<string, string[]>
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
  const defaults = Object.fromEntries(Object.entries(schema.properties).flatMap(([key, field]) =>
    'default' in field ? [[key, structuredClone(field.default)]] : []))
  return Object.fromEntries(Object.entries(defaults).filter(([key]) =>
    isConfigFieldVisible(schema, defaults, key)))
}

export function configValue(schema: ConfigSchema, config: Record<string, unknown>, key: string): unknown {
  return Object.hasOwn(config, key) && config[key] !== undefined ? config[key] : schema.properties[key]?.default
}

export function isConfigFieldVisible(
  schema: ConfigSchema,
  config: Record<string, unknown>,
  key: string,
  inputTypes?: ReadonlyMap<string, string>,
): boolean {
  const field = schema.properties[key]
  return Object.entries(field?.['x-visible-when'] ?? {}).every(([controller, match]) => {
    const value = configValue(schema, config, controller)
    if (Array.isArray(match)) return match.some((item) => item === value)
    return value !== null && typeof value === 'object'
      && Object.values(value).some((entry) => match.someValue.some((item) => item === entry))
  }) && Object.entries(field?.['x-input-types'] ?? {}).every(([port, types]) => {
    const inputType = inputTypes?.get(port)
    return inputType === undefined || types.includes(inputType)
  })
}

export function updateBlockConfig(
  schema: ConfigSchema,
  config: Record<string, unknown>,
  key: string,
  value: unknown,
): Record<string, unknown> {
  const next = { ...config }
  if (value === undefined) delete next[key]
  else next[key] = value
  for (const [field, rule] of Object.entries(schema.properties)) {
    if (rule['x-clear-when-hidden'] && Object.hasOwn(rule['x-visible-when'] ?? {}, key)
      && !isConfigFieldVisible(schema, next, field)) delete next[field]
  }
  return next
}

export function groupBlocks(blocks: BlockDefinition[]): BlockGroup[] {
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
  const groups = new Map<string, BlockDefinition[]>()
  const add = (label: string, block: BlockDefinition) => {
    const current = groups.get(label) ?? []
    current.push(block)
    groups.set(label, current)
  }
  for (const block of blocks) {
    const category = block.category && order.includes(block.category) ? block.category : 'Other'
    add(category, block)
  }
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
