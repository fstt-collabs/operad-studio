import { useEffect, useRef, useState } from 'react'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button, buttonVariants } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { api } from '../api/client'
import type { ProjectContext, RunDetail, RunStatus } from '../api/types'
import { RunComparisonView } from './RunComparisonView'

type RunHistoryViewProps = {
  projectId: string
}

export function RunHistoryView({ projectId }: RunHistoryViewProps) {
  const [context, setContext] = useState<ProjectContext | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [refreshKey, setRefreshKey] = useState(0)
  const [selectedRunIds, setSelectedRunIds] = useState<string[]>([])
  const [comparisonRuns, setComparisonRuns] = useState<RunDetail[] | null>(null)
  const [comparisonLoading, setComparisonLoading] = useState(false)
  const [comparisonError, setComparisonError] = useState<string | null>(null)
  const comparisonRequest = useRef(0)

  useEffect(() => {
    let cancelled = false
    async function load() {
      setLoading(true)
      try {
        const next = await api.projects.getContext(projectId)
        if (!cancelled) {
          setContext(next)
          setError(null)
        }
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : 'Could not load run history')
      } finally {
        if (!cancelled) setLoading(false)
      }
    }
    void load()
    return () => { cancelled = true }
  }, [projectId, refreshKey])

  useEffect(() => () => {
    comparisonRequest.current += 1
  }, [])

  useEffect(() => {
    comparisonRequest.current += 1
    setSelectedRunIds([])
    setComparisonRuns(null)
    setComparisonLoading(false)
    setComparisonError(null)
  }, [projectId])

  function toggleRunSelection(runId: string) {
    comparisonRequest.current += 1
    setComparisonLoading(false)
    setComparisonRuns(null)
    setComparisonError(null)
    setSelectedRunIds((current) => current.includes(runId)
      ? current.filter((selectedId) => selectedId !== runId)
      : [...current, runId])
  }

  function clearRunSelection() {
    comparisonRequest.current += 1
    setSelectedRunIds([])
    setComparisonRuns(null)
    setComparisonLoading(false)
    setComparisonError(null)
  }

  async function compareSelectedRuns() {
    if (selectedRunIds.length < 2 || comparisonLoading) return
    const requestId = ++comparisonRequest.current
    setComparisonLoading(true)
    setComparisonError(null)
    setComparisonRuns(null)
    try {
      const details = await Promise.all(selectedRunIds.map((runId) => api.runs.get(runId)))
      if (comparisonRequest.current === requestId) setComparisonRuns(details)
    } catch (err) {
      if (comparisonRequest.current === requestId) {
        setComparisonError(err instanceof Error ? err.message : 'Could not load selected run details')
      }
    } finally {
      if (comparisonRequest.current === requestId) setComparisonLoading(false)
    }
  }

  if (loading) return <Card role="status"><CardContent className="text-sm text-muted-foreground">Loading runs…</CardContent></Card>
  if (error || !context) return <RunError title="Could not load run history" message={error ?? 'Project not found'} projectId={projectId} />

  return (
    <div className="view-container">
      <header className="page-header">
        <a href={`#/projects/${encodeURIComponent(projectId)}`} className={buttonVariants({ variant: 'link', size: 'sm', className: 'px-0' })}>
          &larr; Back to project
        </a>
        <h1>Run history</h1>
        <p className="lede">Runs for {context.project.name}, with their current status and results.</p>
      </header>
      <div className="flex justify-end">
        <Button variant="outline" onClick={() => setRefreshKey((current) => current + 1)}>Refresh</Button>
      </div>
      <Card>
        <CardHeader className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <CardTitle><h2>Select runs to compare</h2></CardTitle>
            <CardDescription>Select at least two runs. {selectedRunIds.length} selected.</CardDescription>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button type="button" disabled={selectedRunIds.length < 2 || comparisonLoading} onClick={() => void compareSelectedRuns()}>
              {comparisonLoading ? 'Loading comparison…' : 'Compare selected runs'}
            </Button>
            <Button type="button" variant="outline" disabled={selectedRunIds.length === 0} onClick={clearRunSelection}>
              Clear selection
            </Button>
          </div>
        </CardHeader>
        <CardContent>
          {context.runs.length === 0 ? (
            <p className="text-sm text-muted-foreground">No runs yet. Start a run from a saved pipeline.</p>
          ) : (
            <fieldset className="flex flex-col gap-1">
              <legend className="mb-2 text-sm font-medium">Available runs</legend>
              <ul className="divide-y">
                {context.runs.map((run) => (
                  <li key={run.id} className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0 last:pb-0">
                    <div className="flex min-w-0 items-start gap-3">
                      <input
                        id={`compare-run-${run.id}`}
                        type="checkbox"
                        className="mt-1 size-4 shrink-0 accent-primary"
                        checked={selectedRunIds.includes(run.id)}
                        onChange={() => toggleRunSelection(run.id)}
                        aria-label={`Select ${run.pipeline} run ${run.id} for comparison`}
                      />
                      <div className="min-w-0">
                        <label htmlFor={`compare-run-${run.id}`} className="font-medium">{run.pipeline}</label>
                        <p className="text-xs text-muted-foreground">{run.started_at ? formatDate(run.started_at) : 'Waiting to start'}</p>
                        <a
                          className="text-xs text-primary underline-offset-4 hover:underline"
                          href={`#/projects/${encodeURIComponent(projectId)}/runs/${encodeURIComponent(run.id)}`}
                        >
                          Open run details
                        </a>
                      </div>
                    </div>
                    <Badge variant={statusVariant(run.status)}>{run.status}</Badge>
                  </li>
                ))}
              </ul>
            </fieldset>
          )}
        </CardContent>
      </Card>
      <RunComparisonView
        projectId={projectId}
        selectedCount={selectedRunIds.length}
        runs={comparisonRuns}
        loading={comparisonLoading}
        error={comparisonError}
        onRetry={() => void compareSelectedRuns()}
      />
    </div>
  )
}

type RunDetailViewProps = {
  projectId: string
  runId: string
}

export function RunDetailView({ projectId, runId }: RunDetailViewProps) {
  const [run, setRun] = useState<RunDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [refreshKey, setRefreshKey] = useState(0)
  const [cancelling, setCancelling] = useState(false)
  const [logFilter, setLogFilter] = useState('all')
  const [pipelineId, setPipelineId] = useState<string | null>(null)
  const pipelineName = run?.pipeline
  const runActive = useRef(true)

  useEffect(() => {
    let cancelled = false
    let timer: number | undefined
    runActive.current = true
    async function load() {
      try {
        const next = await api.runs.get(runId)
        if (cancelled) return
        setRun(next)
        setError(null)
        setLoading(false)
        runActive.current = next.status === 'pending' || next.status === 'running'
        if (runActive.current) {
          timer = window.setTimeout(() => setRefreshKey((current) => current + 1), 2000)
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : 'Could not load run details')
          setLoading(false)
          if (runActive.current) {
            timer = window.setTimeout(() => setRefreshKey((current) => current + 1), 2000)
          }
        }
      }
    }
    void load()
    return () => {
      cancelled = true
      if (timer !== undefined) window.clearTimeout(timer)
    }
  }, [runId, refreshKey])

  useEffect(() => {
    if (!pipelineName) return
    let cancelled = false
    void api.projects.getContext(projectId).then((context) => {
      if (!cancelled) {
        setPipelineId(context.pipelines.find((pipeline) => pipeline.name === pipelineName)?.id ?? null)
      }
    }).catch(() => {
      if (!cancelled) setPipelineId(null)
    })
    return () => { cancelled = true }
  }, [pipelineName, projectId])

  async function cancelRun() {
    if (cancelling) return
    setCancelling(true)
    setError(null)
    try {
      await api.runs.cancel(runId)
      setRefreshKey((current) => current + 1)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not cancel the run')
    } finally {
      setCancelling(false)
    }
  }

  if (loading) return <Card role="status"><CardContent className="text-sm text-muted-foreground">Loading run details…</CardContent></Card>
  if (error && !run) return <RunError title="Could not load run" message={error} projectId={projectId} />
  if (!run) return <RunError title="Could not load run" message="Run not found" projectId={projectId} />

  const active = run.status === 'pending' || run.status === 'running'
  const logBlocks = Array.from(new Set(run.logs.flatMap((log) => log.block ? [log.block] : []))).sort()
  const visibleLogs = logFilter === 'all' ? run.logs : run.logs.filter((log) => log.block === logFilter)
  return (
    <div className="view-container">
      <header className="page-header">
        <a href={`#/projects/${encodeURIComponent(projectId)}/runs`} className={buttonVariants({ variant: 'link', size: 'sm', className: 'px-0' })}>
          &larr; Back to runs
        </a>
        <h1>{run.pipeline}</h1>
        <p className="lede">Started {run.started_at ? formatDate(run.started_at) : 'waiting to start'}{run.finished_at ? ` · Finished ${formatDate(run.finished_at)}` : ''}</p>
      </header>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Badge variant={statusVariant(run.status)}>{run.status}</Badge>
        <div className="flex flex-wrap gap-2">
          {pipelineId && <a className={buttonVariants({ variant: 'outline' })} href={`#/projects/${encodeURIComponent(projectId)}/pipelines/${encodeURIComponent(pipelineId)}?run=${encodeURIComponent(run.id)}`}>View on canvas</a>}
          {active && <Button variant="destructive" onClick={() => void cancelRun()} disabled={cancelling}>{cancelling ? 'Cancelling…' : 'Cancel run'}</Button>}
        </div>
      </div>
      {error && <Alert variant="destructive"><AlertDescription>{error}</AlertDescription></Alert>}

      <Card>
        <CardHeader>
          <CardTitle><h2>Blocks</h2></CardTitle>
          <CardDescription>{run.blocks.length} block results</CardDescription>
        </CardHeader>
        <CardContent>
          {run.blocks.length === 0 ? <p className="text-sm text-muted-foreground">Block results will appear when execution starts.</p> : (
            <ul className="flex flex-col gap-3">
              {run.blocks.map((block) => (
                <li key={block.block} className="rounded-lg border p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="break-all font-medium">{block.block}</h3>
                    <Badge variant={statusVariant(block.status)}>{block.status}</Badge>
                  </div>
                  {block.error && <p className="mt-2 text-sm text-destructive">{block.error}</p>}
                  {Object.keys(block.outputs).length > 0 && <BlockOutputSummary outputs={block.outputs} />}
                  {block.logs.length > 0 && <RunLogs logs={block.logs} />}
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle><h2>Run log</h2></CardTitle>
          <CardDescription>{visibleLogs.length} of {run.logs.length} log entries</CardDescription>
        </CardHeader>
        <CardContent>
          <div className="mb-3 flex flex-wrap items-center gap-2">
            <label htmlFor="run-log-block" className="text-sm font-medium">Filter by block</label>
            <select id="run-log-block" className="h-9 rounded-md border bg-background px-3 text-sm" value={logFilter} onChange={(event) => setLogFilter(event.target.value)}>
              <option value="all">All blocks</option>
              {logBlocks.map((block) => <option key={block} value={block}>{block}</option>)}
            </select>
          </div>
          {visibleLogs.length === 0 ? <p className="text-sm text-muted-foreground">No log entries for this filter.</p> : <RunLogs logs={visibleLogs} />}
        </CardContent>
      </Card>
    </div>
  )
}

function BlockOutputSummary({ outputs }: { outputs: Record<string, unknown> }) {
  return (
    <div className="mt-3">
      <h4 className="text-sm font-medium">Outputs</h4>
      <dl className="mt-2 grid gap-2 sm:grid-cols-2">
        {Object.entries(outputs).map(([name, value]) => {
          const artifactIds = findArtifactIds(value, name)
          return (
            <div key={name} className="min-w-0 rounded-md bg-muted px-3 py-2">
              <dt className="text-xs text-muted-foreground">{name}</dt>
              <dd className="mt-1 break-words text-sm">{summarizeOutput(value)}</dd>
              {artifactIds.map((artifactId) => <OutputArtifactActions key={artifactId} artifactId={artifactId} />)}
            </div>
          )
        })}
      </dl>
      <details className="mt-2 text-xs">
        <summary className="cursor-pointer text-muted-foreground">Advanced output JSON</summary>
        <pre className="mt-2 max-h-64 overflow-auto rounded-md border bg-muted p-2 whitespace-pre-wrap wrap-anywhere">{JSON.stringify(outputs, null, 2)}</pre>
      </details>
    </div>
  )
}

function OutputArtifactActions({ artifactId }: { artifactId: string }) {
  const [previewUrl, setPreviewUrl] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => () => {
    if (previewUrl) URL.revokeObjectURL(previewUrl)
  }, [previewUrl])

  async function togglePreview() {
    if (previewUrl) {
      setPreviewUrl(null)
      return
    }
    if (loading) return

    setLoading(true)
    setError(null)
    try {
      const response = await fetch(api.artifacts.getContentUrl(artifactId))
      if (!response.ok) throw new Error(`Could not load artifact (${response.status})`)
      const blob = await response.blob()
      if (!blob.type.startsWith('image/')) {
        setError('Preview is available for image artifacts only.')
        return
      }
      setPreviewUrl(URL.createObjectURL(blob))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load artifact preview')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="mt-2 flex flex-wrap items-center gap-2">
      <a className={buttonVariants({ variant: 'link', size: 'sm', className: 'h-auto px-0' })}
        href={api.artifacts.getContentUrl(artifactId)} download={`artifact-${artifactId}`}>
        Download artifact
      </a>
      <Button type="button" variant="ghost" size="sm" className="h-auto px-1" onClick={() => void togglePreview()} disabled={loading}>
        {loading ? 'Loading preview…' : previewUrl ? 'Hide preview' : 'Preview'}
      </Button>
      {error && <p className="w-full text-xs text-destructive" role="alert">{error}</p>}
      {previewUrl && <img className="max-h-64 max-w-full rounded-md border object-contain" src={previewUrl} alt={`Preview of artifact ${artifactId}`} />}
    </div>
  )
}

function findArtifactIds(value: unknown, fieldName?: string): string[] {
  if (!isRecord(value)) return []
  const id = typeof value.id === 'string' && /^[0-9a-f]{32}$/.test(value.id) ? value.id : null
  const isArtifactReference = id !== null && (
    fieldName === 'artifact' || value.kind === 'artifact' || Object.keys(value).length === 1
  )
  const nestedIds = Object.entries(value).flatMap(([key, nested]) => findArtifactIds(nested, key))
  return Array.from(new Set([...(isArtifactReference && id ? [id] : []), ...nestedIds]))
}

function summarizeOutput(value: unknown): string {
  if (Array.isArray(value)) return `${value.length} items`
  if (!isRecord(value)) return value === null ? 'Empty' : String(value)

  const details: string[] = []
  if (typeof value.kind === 'string') details.push(value.kind === 'dataset' ? 'Dataset' : value.kind === 'model' ? 'Model' : value.kind === 'artifact' ? 'Artifact' : value.kind)
  if (typeof value.rows === 'number') details.push(`${value.rows} rows`)
  if (Array.isArray(value.columns) && value.columns.every(column => typeof column === 'string')) {
    details.push(`${value.columns.length} columns${value.columns.length ? `: ${value.columns.join(', ')}` : ''}`)
  }
  if (typeof value.estimator === 'string') details.push(value.estimator)
  if (typeof value.id === 'string') details.push(`ID ${value.id}`)
  if (details.length) return details.join(' · ')
  return `${Object.keys(value).length} fields`
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function RunLogs({ logs }: { logs: RunDetail['logs'] }) {
  return (
    <ol className="mt-3 flex flex-col gap-2 border-l pl-3">
      {logs.map((log, index) => (
        <li key={`${log.at}-${index}`} className="text-sm">
          <time className="mr-2 text-xs text-muted-foreground" dateTime={log.at}>{new Date(log.at).toLocaleTimeString()}</time>
          {log.block && <span className="mr-2 font-medium">{log.block}</span>}
          <span className="wrap-anywhere">{log.message}</span>
        </li>
      ))}
    </ol>
  )
}

function RunError({ title, message, projectId }: { title: string; message: string; projectId: string }) {
  return (
    <Alert variant="destructive">
      <AlertTitle><h2>{title}</h2></AlertTitle>
      <AlertDescription>
        <p>{message}</p>
        <a href={`#/projects/${encodeURIComponent(projectId)}`} className={buttonVariants({ variant: 'link', size: 'sm', className: 'px-0' })}>
          &larr; Back to project
        </a>
      </AlertDescription>
    </Alert>
  )
}

function statusVariant(status: RunStatus): 'default' | 'secondary' | 'destructive' {
  if (status === 'succeeded') return 'default'
  if (status === 'failed') return 'destructive'
  return 'secondary'
}

function formatDate(value: string): string {
  return new Date(value).toLocaleString()
}
