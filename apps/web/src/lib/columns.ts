import type { BlockInstance, DataFileInfo, DatasetLoader, PipelineDefinition, PortRef } from '../api/types'

export type ColumnSource = { key: string; file: DataFileInfo; loader: DatasetLoader }
export type ColumnSchema = { columns: string[]; sources: string[] }
type GetColumns = (source: ColumnSource) => string[] | undefined
type SchemaPlan = { sources: ColumnSource[]; columns: (get: GetColumns) => string[] | undefined }

const PRESERVES_COLUMNS = new Set([
  'data.filter_rows', 'data.handle_missing', 'data.cast_columns', 'data.sample',
  'data.train_test_split', 'data.k_fold_split', 'features.scale',
])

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
  blockId: string,
  files: DataFileInfo[],
): Map<string, SchemaPlan> {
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
    if (!PRESERVES_COLUMNS.has(instance.block)) return undefined
    return traceInput(instance.id, 'data', new Set([...visiting, instance.id]))
  }

  const result = new Map<string, SchemaPlan>()
  for (const { target } of definition.links) {
    if (target.block !== blockId || result.has(target.port)) continue
    const plan = traceInput(blockId, target.port, new Set([blockId]))
    if (plan) result.set(target.port, plan)
  }
  return result
}

export function readColumnSchemas(plans: Map<string, SchemaPlan>, get: GetColumns): Map<string, ColumnSchema> {
  const schemas = new Map<string, ColumnSchema>()
  for (const [port, plan] of plans) {
    const columns = plan.columns(get)
    if (columns?.length) {
      schemas.set(port, { columns, sources: [...new Set(plan.sources.map(({ file }) => file.name))] })
    }
  }
  return schemas
}
