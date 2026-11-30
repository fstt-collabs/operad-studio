import type { BlockRunRecord, RunDetail, RunStatus } from '../api/types'

export type ComparisonMetricValue = {
  block: string
  status: RunStatus
  value: number | null
}

export type ComparisonMetricRow = {
  name: string
  valuesByRun: Record<string, ComparisonMetricValue[]>
}

type RecordedMetrics = {
  block: string
  status: RunStatus
  values: Record<string, number | null>
}

/** Read the metrics already recorded in a block's outputs. */
function recordedMetrics(block: BlockRunRecord): RecordedMetrics | null {
  const output: unknown = block.outputs.metrics
  if (typeof output !== 'object' || output === null) return null
  if (!('kind' in output) || output.kind !== 'metrics') return null
  if (!('values' in output)) return null

  const recorded: unknown = output.values
  if (typeof recorded !== 'object' || recorded === null) return null

  const values: Record<string, number | null> = {}
  for (const [name, value] of Object.entries(recorded)) {
    if (!name) continue
    if (value === null) {
      values[name] = null
    } else if (typeof value === 'number' && Number.isFinite(value)) {
      values[name] = value
    }
  }
  return Object.keys(values).length > 0 ? { block: block.block, status: block.status, values } : null
}

export function buildComparisonMetricRows(runs: RunDetail[]): ComparisonMetricRow[] {
  const byRun = runs.map((run) => ({
    run,
    metrics: run.blocks.flatMap((block) => {
      const recorded = recordedMetrics(block)
      return recorded ? [recorded] : []
    }),
  }))

  const names = new Set<string>()
  for (const { metrics } of byRun) {
    for (const result of metrics) {
      for (const name of Object.keys(result.values)) names.add(name)
    }
  }

  return [...names].sort((left, right) => left.localeCompare(right)).map((name) => ({
    name,
    valuesByRun: Object.fromEntries(byRun.map(({ run, metrics }) => [
      run.id,
      metrics.flatMap((result) => Object.prototype.hasOwnProperty.call(result.values, name)
        ? [{ block: result.block, status: result.status, value: result.values[name] }]
        : []),
    ])),
  }))
}
