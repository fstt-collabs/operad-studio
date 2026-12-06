import type { BlockInstance, DataFileInfo, DatasetLoader, PipelineDefinition, PortRef } from '../api/types'

export type ColumnSource = { key: string; file: DataFileInfo; loader: DatasetLoader }
export type ColumnSchema = { columns: string[]; sources: string[] }
type GetColumns = (source: ColumnSource) => string[] | undefined
type SchemaPlan = { sources: ColumnSource[]; columns: (get: GetColumns) => string[] | undefined }

const PRESERVES_COLUMNS = new Set([
  'data.filter_rows', 'data.handle_missing', 'data.cast_columns', 'data.sample',
  'data.train_test_split', 'data.k_fold_split', 'features.scale',
])

function configuredColumns(value: unknown): string[] | undefined {
  if (!Array.isArray(value) || !value.every((column): column is string => typeof column === 'string')) return undefined
  return value
}

function transformColumns(instance: BlockInstance, columns: string[]): string[] | undefined {
  const config = instance.config
  switch (instance.block) {
    case 'data.select_columns':
    case 'data.drop_columns': {
      const affected = configuredColumns(config.columns)
      if (!affected?.length || affected.some((column) => !columns.includes(column))) return undefined
      return instance.block === 'data.select_columns' ? affected : columns.filter((column) => !affected.includes(column))
    }
    case 'data.rename_columns': {
      const mapping = config.mapping
      if (!mapping || typeof mapping !== 'object' || Array.isArray(mapping)) return undefined
      const entries = Object.entries(mapping)
      if (entries.some(([old, name]) => !columns.includes(old) || typeof name !== 'string' || name.length === 0)) return undefined
      const names = new Map<string, unknown>(entries)
      const result = columns.map((column) => {
        const name = names.get(column)
        return typeof name === 'string' ? name : column
      })
      return new Set(result).size === result.length ? result : undefined
    }
    default:
      return undefined
  }
}

function loaderFor({ block, config }: BlockInstance): DatasetLoader | undefined {
  switch (block) {
    case 'data.load_csv':
      return { loader: 'csv' }
    case 'data.load_json':
      return { loader: 'json', lines: config.lines === true }
    case 'data.load_excel': {
      const sheet = config.sheet_name ?? 0
      if (typeof sheet === 'string' || (typeof sheet === 'number' && Number.isInteger(sheet) && sheet >= 0)) {
        return { loader: 'excel', sheet }
      }
      return undefined
    }
    default:
      return undefined
  }
}

export function planInputSchemas(
  definition: PipelineDefinition,
  blockId: string | undefined,
  files: DataFileInfo[],
): Map<string, SchemaPlan> {
  if (blockId === undefined) return new Map()
  const blocks = new Map(definition.blocks.map((block) => [block.id, block]))
  const filesById = new Map(files.map((file) => [file.id, file]))
  const inputs = new Map<string, PortRef[]>()
  for (const { target, source } of definition.links) {
    const key = `${target.block}:${target.port}`
    const links = inputs.get(key)
    if (links) links.push(source)
    else inputs.set(key, [source])
  }

  function traceInput(block: string, port: string, visiting: Set<string>): SchemaPlan | undefined {
    const sources = inputs.get(`${block}:${port}`)
    if (sources?.length !== 1) return undefined
    return traceOutput(sources[0], visiting)
  }

  function traceOutput(port: PortRef, visiting: Set<string>): SchemaPlan | undefined {
    const instance = blocks.get(port.block)
    if (!instance || visiting.has(instance.id)) return undefined
    const loader = loaderFor(instance)
    if (loader && port.port === 'data') {
      const id = instance.config.file_id
      const file = typeof id === 'string' ? filesById.get(id) : undefined
      if (!file) return undefined
      const source = { file, loader, key: JSON.stringify([file.id, file.checksum, loader]) }
      return { sources: [source], columns: (get) => get(source) }
    }
    const ancestors = new Set([...visiting, instance.id])
    if (PRESERVES_COLUMNS.has(instance.block)) return traceInput(instance.id, 'data', ancestors)
    if (port.port !== 'data' || !['data.select_columns', 'data.drop_columns', 'data.rename_columns'].includes(instance.block)) {
      return undefined
    }
    const source = traceInput(instance.id, 'data', ancestors)
    return source && {
      sources: source.sources,
      columns: (get) => {
        const columns = source.columns(get)
        return columns && transformColumns(instance, columns)
      },
    }
  }

  const result = new Map<string, SchemaPlan>()
  for (const { target } of definition.links) {
    if (target.block !== blockId || result.has(target.port)) continue
    const plan = traceInput(blockId, target.port, new Set([blockId]))
    if (plan) result.set(target.port, plan)
  }
  return result
}

const COLUMN_FIELDS = new Set([
  'target', 'features', 'columns', 'column', 'x_col', 'y_col', 'hue_col', 'group_by',
  'stratify_column', 'text_column', 'label_column', 'file_id_column',
])

export function schemaForField(block: string, field: string, schemas: Map<string, ColumnSchema>): ColumnSchema | undefined {
  if (block === 'data.join') {
    const left = schemas.get('left')
    const right = schemas.get('right')
    if (field === 'left_on') return left
    if (field === 'right_on') return right
    if (field === 'on' && left && right) {
      return {
        columns: left.columns.filter((column) => right.columns.includes(column)),
        sources: [...new Set([...left.sources, ...right.sources])],
      }
    }
    return undefined
  }
  if (!COLUMN_FIELDS.has(field)) return undefined
  return schemas.get('data') ?? (schemas.size === 1 ? schemas.values().next().value : undefined)
}

export function readColumnSchemas(plans: Map<string, SchemaPlan>, get: GetColumns): Map<string, ColumnSchema> {
  const schemas = new Map<string, ColumnSchema>()
  for (const [port, plan] of plans) {
    const columns = plan.columns(get)
    if (columns !== undefined) {
      schemas.set(port, { columns, sources: [...new Set(plan.sources.map(({ file }) => file.name))] })
    }
  }
  return schemas
}
