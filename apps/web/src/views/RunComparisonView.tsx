import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button, buttonVariants } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import type { RunDetail, RunStatus } from '../api/types'
import { buildComparisonMetricRows } from '../lib/runComparison'

type RunComparisonViewProps = {
  projectId: string
  selectedCount: number
  runs: RunDetail[] | null
  loading: boolean
  error: string | null
  onRetry: () => void
}

export function RunComparisonView({
  projectId,
  selectedCount,
  runs,
  loading,
  error,
  onRetry,
}: RunComparisonViewProps) {
  const rows = runs ? buildComparisonMetricRows(runs) : []

  return (
    <Card>
      <CardHeader>
        <CardTitle><h2>Metric comparison</h2></CardTitle>
        <CardDescription>
          Metrics are grouped by exact name. Each value keeps its evaluation block and status.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {loading ? (
          <p role="status" className="text-sm text-muted-foreground">Loading selected run details…</p>
        ) : error ? (
          <Alert variant="destructive">
            <AlertTitle><h3>Could not load the selected runs</h3></AlertTitle>
            <AlertDescription>
              <p>{error}</p>
              <Button type="button" size="sm" variant="outline" onClick={onRetry}>Retry comparison</Button>
            </AlertDescription>
          </Alert>
        ) : runs === null ? (
          <p className="text-sm text-muted-foreground">
            {selectedCount < 2
              ? 'Select at least two runs above, then choose Compare selected runs.'
              : 'Choose Compare selected runs to load these results.'}
          </p>
        ) : (
          <div className="overflow-x-auto rounded-md border">
            <table className="w-full min-w-max border-collapse text-left text-sm">
              <thead className="bg-muted/50">
                <tr>
                  <th scope="col" className="min-w-36 border-b px-3 py-3 font-medium">Metric</th>
                  {runs.map((run) => (
                    <th key={run.id} scope="col" className="min-w-56 border-b px-3 py-3 align-top font-medium">
                      <div className="flex flex-col items-start gap-2">
                        <a
                          className={buttonVariants({ variant: 'link', size: 'sm', className: 'h-auto px-0 py-0 text-left' })}
                          href={`#/projects/${encodeURIComponent(projectId)}/runs/${encodeURIComponent(run.id)}`}
                        >
                          {run.pipeline}
                        </a>
                        <Badge variant={statusVariant(run.status)}>{run.status}</Badge>
                        <span className="text-xs text-muted-foreground">
                          Started {run.started_at ? formatDate(run.started_at) : 'time unavailable'}
                        </span>
                        {run.finished_at && (
                          <span className="text-xs text-muted-foreground">Finished {formatDate(run.finished_at)}</span>
                        )}
                      </div>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.length === 0 ? (
                  <tr>
                    <td colSpan={runs.length + 1} className="px-3 py-6 text-center text-muted-foreground">
                      The selected runs have no recorded evaluation metrics.
                    </td>
                  </tr>
                ) : rows.map((row) => (
                  <tr key={row.name} className="border-b last:border-b-0">
                    <th scope="row" className="px-3 py-3 align-top font-medium">{row.name}</th>
                    {runs.map((run) => {
                      const values = row.valuesByRun[run.id] ?? []
                      return (
                        <td key={run.id} className="px-3 py-3 align-top">
                          {values.length === 0 ? (
                            <span className="text-muted-foreground">Not reported</span>
                          ) : (
                            <ul className="flex flex-col gap-2">
                              {values.map((result, index) => (
                                <li key={`${result.block}-${index}`} className="flex flex-col gap-0.5">
                                  <span className="text-xs text-muted-foreground">Block {result.block}</span>
                                  <span>{formatMetricResult(result.status, result.value)}</span>
                                </li>
                              ))}
                            </ul>
                          )}
                        </td>
                      )
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </CardContent>
    </Card>
  )
}

function formatMetricResult(status: RunStatus, value: number | null): string {
  if (status !== 'succeeded') return `Not comparable (${status} evaluation)`
  if (value === null) return 'Unavailable'
  return new Intl.NumberFormat(undefined, { maximumSignificantDigits: 6 }).format(value)
}

function formatDate(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? 'Unknown date' : date.toLocaleString()
}

function statusVariant(status: RunStatus): 'default' | 'destructive' | 'secondary' {
  if (status === 'succeeded') return 'default'
  if (status === 'failed') return 'destructive'
  return 'secondary'
}
