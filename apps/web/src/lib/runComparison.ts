import type { RunDetail, RunStatus } from '../api/types'

export type ComparisonMetricValue = {
  block: string
  status: RunStatus
  value: number | null
}

export type ComparisonMetricRow = {
  name: string
  valuesByRun: Record<string, ComparisonMetricValue[]>
}

export function buildComparisonMetricRows(runs: RunDetail[]): ComparisonMetricRow[] {
  const names = new Set<string>()
  for (const run of runs) {
    for (const result of run.metrics) {
      for (const name of Object.keys(result.values)) names.add(name)
    }
  }

  return [...names].sort((left, right) => left.localeCompare(right)).map((name) => ({
    name,
    valuesByRun: Object.fromEntries(runs.map((run) => [
      run.id,
      run.metrics.flatMap((result) => {
        if (!Object.prototype.hasOwnProperty.call(result.values, name)) return []
        return [{ block: result.block, status: result.status, value: result.values[name] }]
      }),
    ])),
  }))
}
