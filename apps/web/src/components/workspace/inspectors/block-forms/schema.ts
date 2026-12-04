import type { ConfigField, SchemaValue } from '@/lib/blocks'

export const NONE_VALUE = '__none__'

export type FieldKind =
  | 'file'
  | 'artifact'
  | 'enum'
  | 'boolean'
  | 'integer'
  | 'number'
  | 'text'
  | 'union'
  | 'array'
  | 'object'

export type FieldSpec = {
  key: string
  label: string
  description?: string
  required: boolean
  kind: FieldKind
  nullable: boolean
  enumValues?: SchemaValue[]
  choices?: SchemaValue[]
  numericText: boolean
  booleanText: boolean
  default?: unknown
  min?: number
  max?: number
  step?: number
  minLength?: number
  pattern?: string
  minItems?: number
  itemsEnum?: SchemaValue[]
  itemsType?: string
  additionalProperties?: ConfigField
  minProperties?: number
  raw: ConfigField
}

type Variant = NonNullable<ConfigField['anyOf']>[number]
  & Pick<ConfigField, 'minLength' | 'pattern' | 'minItems' | 'minProperties'>

function isNull(value: Variant | ConfigField): boolean {
  return value.type === 'null'
}

function isNumeric(type: string | undefined): boolean {
  return type === 'integer' || type === 'number'
}

function bounds(spec: FieldSpec, fields: Array<Variant | ConfigField>): void {
  for (const field of fields) {
    spec.min ??= field.minimum ?? field.exclusiveMinimum
    spec.max ??= field.maximum ?? field.exclusiveMaximum
    spec.minLength ??= field.minLength
    spec.pattern ??= field.pattern
    spec.minItems ??= field.minItems
    spec.minProperties ??= field.minProperties
  }
}

function kindFor(type: string | undefined): FieldKind {
  if (type === 'boolean') return 'boolean'
  if (type === 'integer') return 'integer'
  if (type === 'number') return 'number'
  if (type === 'array') return 'array'
  if (type === 'object') return 'object'
  return 'text'
}

function enumValues(variant: Variant | ConfigField): SchemaValue[] | undefined {
  if (variant.enum?.length) return variant.enum
  if (variant.const !== undefined) return [variant.const]
  return undefined
}

export function describeField(key: string, field: ConfigField, required: boolean): FieldSpec {
  const spec: FieldSpec = {
    key,
    label: field.title ?? key.replaceAll('_', ' '),
    description: field.description,
    required,
    kind: 'text',
    nullable: false,
    numericText: false,
    booleanText: false,
    default: field.default,
    raw: field,
  }
  if (key === 'file_id') spec.kind = 'file'
  else if (key === 'artifact_id') spec.kind = 'artifact'
  else {
    const variants = field.anyOf?.length ? field.anyOf : [field]
    spec.nullable = variants.some(isNull)
    const concrete = variants.filter((variant) => !isNull(variant))
    bounds(spec, [field, ...concrete])

    const enums = concrete.map(enumValues).filter((values): values is SchemaValue[] => Boolean(values?.length))
    if (enums.length > 0 && enums.length === concrete.length) {
      spec.kind = 'enum'
      spec.enumValues = enums.flat()
    } else if (concrete.length === 1) {
      const variant = concrete[0]
      spec.kind = kindFor(variant?.type)
      const values = enumValues(variant ?? field)
      if (values) {
        spec.kind = 'enum'
        spec.enumValues = values
      }
    } else {
      spec.kind = 'union'
      spec.choices = enums.flat()
      spec.numericText = concrete.some((variant) => isNumeric(variant.type))
      spec.booleanText = concrete.some((variant) => variant.type === 'boolean')
    }

    if (spec.kind === 'array') {
      spec.itemsEnum = field.items?.enum
      spec.itemsType = field.items?.type
    }
    if (spec.kind === 'object') {
      spec.additionalProperties = field.additionalProperties
    }
    if (spec.kind === 'integer') spec.step = 1
  }
  return spec
}

function constraintText(spec: FieldSpec): string | null {
  if (spec.min !== undefined && spec.max !== undefined) return `${spec.min} to ${spec.max}`
  if (spec.min !== undefined) return `At least ${spec.min}`
  if (spec.max !== undefined) return `At most ${spec.max}`
  if (spec.minLength !== undefined) return `At least ${spec.minLength} character${spec.minLength === 1 ? '' : 's'}`
  if (spec.pattern) return `Pattern: ${spec.pattern}`
  return null
}

export function descriptionText(spec: FieldSpec): string | null {
  const constraint = constraintText(spec)
  const description = spec.description?.trim()
  if (!description || !constraint) return description || constraint
  const ending = /[.!?]$/.test(description) ? ' ' : '. '
  return `${description}${ending}${constraint}.`
}

export function displayed(value: unknown): string {
  return value === null || value === undefined ? '' : String(value)
}

export function parseUnion(text: string, spec: FieldSpec): unknown {
  const trimmed = text.trim()
  if (trimmed === '') return spec.nullable ? null : undefined
  const choice = spec.choices?.find((value) => String(value) === trimmed)
  if (choice !== undefined) return choice
  if (spec.booleanText && (trimmed === 'true' || trimmed === 'false')) return trimmed === 'true'
  if (spec.numericText && Number.isFinite(Number(trimmed))) return Number(trimmed)
  return text
}

export function parseList(text: string, itemType: string | undefined): string[] | number[] {
  const parts = text.split(/[,\n]/).map((part) => part.trim()).filter(Boolean)
  return itemType === 'integer' || itemType === 'number'
    ? parts.map(Number).filter((value) => Number.isFinite(value))
    : parts
}

export function asArray(value: unknown): unknown[] {
  return Array.isArray(value) ? value : []
}

export function asRecord(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown>
    : {}
}
