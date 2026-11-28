import { Tabs } from '@base-ui/react/tabs'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button, buttonVariants } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { api } from '../api/client'
import type { ProjectContext } from '../api/types'

type ProjectDetailViewProps = {
  projectId: string
  section: string
}

export function ProjectDetailView({ projectId, section }: ProjectDetailViewProps) {

  const [query, setQuery] = useState('')
  const [sortOrder, setSortOrder] = useState<'newest' | 'oldest' | 'name-asc' | 'name-desc' | 'largest'>('newest')
  const [runStatus, setRunStatus] = useState('all')
  const [context, setContext] = useState<ProjectContext | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [uploading, setUploading] = useState(false)
  const [uploadError, setUploadError] = useState<string | null>(null)
  const [preview, setPreview] = useState<{ fileId: string; content: string; truncated: boolean } | null>(null)
  const [previewLoading, setPreviewLoading] = useState<string | null>(null)
  const [previewError, setPreviewError] = useState<string | null>(null)
  const [artifactPreview, setArtifactPreview] = useState<{ id: string; dataUrl: string; kind: string; block: string } | null>(null)
  const [artifactPreviewLoading, setArtifactPreviewLoading] = useState<string | null>(null)
  const [artifactPreviewError, setArtifactPreviewError] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [refreshKey, setRefreshKey] = useState(0)
  const previewRequest = useRef(0)
  const artifactPreviewRequest = useRef(0)

  useEffect(() => () => {
    previewRequest.current += 1
    artifactPreviewRequest.current += 1
  }, [])

  useEffect(() => {
    let cancelled = false
    async function load() {
      try {
        setLoading(true)
        const ctx = await api.projects.getContext(projectId)
        if (!cancelled) {
          setContext(ctx)
          setError(null)
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : 'Failed to load project context')
        }
      } finally {
        if (!cancelled) setLoading(false)
      }
    }
    void load()
    return () => {
      cancelled = true
    }
  }, [projectId, refreshKey])

  async function handleUpload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!selectedFile || uploading) return

    const form = event.currentTarget
    setUploading(true)
    setUploadError(null)
    try {
      const content = await readFileAsBase64(selectedFile)
      const file = await api.dataFiles.create(projectId, { name: selectedFile.name, content })
      setContext((current) =>
        current ? { ...current, data_files: [...current.data_files, file] } : current,
      )
      setSelectedFile(null)
      form.reset()
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : 'Failed to upload data file')
    } finally {
      setUploading(false)
    }
  }

  async function handlePreview(fileId: string) {
    const requestId = ++previewRequest.current
    if (preview?.fileId === fileId) {
      setPreview(null)
      setPreviewError(null)
      return
    }

    setPreview(null)
    setPreviewError(null)
    setPreviewLoading(fileId)
    try {
      const response = await fetch(api.dataFiles.getContentUrl(fileId))
      if (!response.ok) throw new Error(`Could not load file preview (${response.status})`)
      const content = await response.text()
      if (previewRequest.current !== requestId) return
      const maxLength = 64 * 1024
      setPreview({ fileId, content: content.slice(0, maxLength), truncated: content.length > maxLength })
    } catch (err) {
      if (previewRequest.current === requestId) {
        setPreviewError(err instanceof Error ? err.message : 'Could not load file preview')
      }
    } finally {
      if (previewRequest.current === requestId) setPreviewLoading(null)
    }
  }

  async function handleArtifactPreview(artifactId: string, kind: string, block: string) {
    const requestId = ++artifactPreviewRequest.current
    if (artifactPreview?.id === artifactId) {
      setArtifactPreview(null)
      setArtifactPreviewError(null)
      return
    }
    setArtifactPreview(null)
    setArtifactPreviewError(null)
    setArtifactPreviewLoading(artifactId)
    try {
      const response = await fetch(api.artifacts.getContentUrl(artifactId))
      if (!response.ok) throw new Error(`Could not load artifact (${response.status})`)
      const dataUrl = await readBlobAsDataUrl(await response.blob())
      if (artifactPreviewRequest.current === requestId) {
        setArtifactPreview({ id: artifactId, dataUrl, kind, block })
      }
    } catch (err) {
      if (artifactPreviewRequest.current === requestId) {
        setArtifactPreviewError(err instanceof Error ? err.message : 'Could not load artifact preview')
      }
    } finally {
      if (artifactPreviewRequest.current === requestId) setArtifactPreviewLoading(null)
    }
  }

  async function deletePipeline(pipelineId: string, pipelineName: string) {
    if (!window.confirm(`Delete pipeline “${pipelineName}”? This cannot be undone.`)) return
    setActionError(null)
    try {
      await api.pipelines.delete(pipelineId)
      setContext((current) => current ? {
        ...current,
        pipelines: current.pipelines.filter((pipeline) => pipeline.id !== pipelineId),
      } : current)
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Could not delete pipeline')
    }
  }

  async function deleteDataFile(fileId: string, fileName: string) {
    if (!window.confirm(`Delete “${fileName}” and its stored bytes? This cannot be undone.`)) return
    setActionError(null)
    try {
      await api.dataFiles.delete(fileId)
      setContext((current) => current ? {
        ...current,
        data_files: current.data_files.filter((file) => file.id !== fileId),
      } : current)
      if (preview?.fileId === fileId) setPreview(null)
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Could not delete data file')
    }
  }

  if (loading) {
    return (
      <Card role="status">
        <CardContent className="text-sm text-muted-foreground">Loading project context...</CardContent>
      </Card>
    )
  }

  if (error || !context) {
    return (
      <Alert variant="destructive">
        <AlertTitle><h2>Failed to load project</h2></AlertTitle>
        <AlertDescription className="wrap-anywhere">
          <p>{error ?? 'Unknown error'}</p>
          <a
            href="#/projects"
            className={buttonVariants({ variant: 'link', size: 'sm', className: 'px-0' })}
          >
            &larr; Back to projects
          </a>
        </AlertDescription>
      </Alert>
    )
  }

  const sections = [
    { id: 'pipelines', label: 'Pipelines', count: context.pipelines.length },
    { id: 'files', label: 'Data files', count: context.data_files.length },
    { id: 'runs', label: 'Runs', count: context.runs.length },
    { id: 'artifacts', label: 'Artifacts', count: context.artifacts.length },
  ]
  const normalizedQuery = query.trim().toLowerCase()
  const pipelines = sortBy(context.pipelines.filter(p => p.name.toLowerCase().includes(normalizedQuery)), sortOrder, p => p.name, p => p.updated_at)
  const files = sortBy(context.data_files.filter(file => file.name.toLowerCase().includes(normalizedQuery)), sortOrder, file => file.name, file => file.created_at, file => file.size)
  const runs = sortBy(context.runs.filter(run =>
    (runStatus === 'all' || run.status === runStatus) &&
    `${run.pipeline} ${run.status}`.toLowerCase().includes(normalizedQuery),
  ), sortOrder, run => run.pipeline, run => run.started_at)
  const artifacts = sortBy(context.artifacts.filter(artifact => {
    const run = context.runs.find(candidate => candidate.id === artifact.run_id)
    return `${artifact.kind} ${artifact.block} ${run?.pipeline ?? ''}`.toLowerCase().includes(normalizedQuery)
  }), sortOrder, artifact => `${artifact.kind} ${artifact.block}`, artifact => context.runs.find(run => run.id === artifact.run_id)?.started_at ?? null, artifact => artifact.size)

  return (
    <div className="view-container">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="page-header">
          <a href="#/projects" className="text-sm text-muted-foreground">← Projects</a>
          <h1>{context.project.name}</h1>
        </div>
        <div className="flex gap-2">
          <Button size="sm" variant="outline" onClick={() => setRefreshKey(current => current + 1)}>Refresh</Button>
          <a className={buttonVariants({ size: 'sm' })} href={'#/projects/' + encodeURIComponent(projectId) + '/pipelines/new'}>+ New pipeline</a>
        </div>
      </header>
      <dl className="workspace-counts">
        {sections.map(section => <div key={section.id}><a href={`#/projects/${encodeURIComponent(projectId)}?section=${section.id}`} aria-label={`Open ${section.label}`}><dt>{section.label}</dt><dd>{section.count}</dd></a></div>)}
      </dl>
      {actionError && <Alert variant="destructive"><AlertDescription>{actionError}</AlertDescription></Alert>}
      <Tabs.Root value={section} onValueChange={value => { window.location.hash = '#/projects/' + encodeURIComponent(projectId) + '?section=' + value }}>
        <Tabs.List className="workspace-tabs" aria-label="Project resources">
          {sections.map(section => <Tabs.Tab key={section.id} value={section.id}>{section.label}</Tabs.Tab>)}
        </Tabs.List>
        <Tabs.Panel value="pipelines">
        <Card>
          <CardHeader className="flex flex-wrap items-center justify-between gap-3">
            <CardTitle><h2>Saved pipelines</h2></CardTitle>
            <ResourceFilters query={query} onQueryChange={setQuery} label="pipelines" sortOrder={sortOrder} onSortChange={setSortOrder} />
          </CardHeader>
          <CardContent>
            {context.pipelines.length === 0 ? (
              <p className="text-muted-foreground">No pipelines yet.</p>
            ) : pipelines.length === 0 ? <p>No matching pipelines.</p> : (
              <ul className="divide-y">
                {pipelines.map((pipeline) => (
                  <li key={pipeline.id} className="flex flex-wrap items-center justify-between gap-2 py-3 first:pt-0 last:pb-0">
                    <a className="font-medium text-primary underline-offset-4 hover:underline" href={`#/projects/${encodeURIComponent(projectId)}/pipelines/${encodeURIComponent(pipeline.id)}`}>
                      {pipeline.name}
                    </a>
                    <span className="text-xs text-muted-foreground">Updated {new Date(pipeline.updated_at).toLocaleDateString()}</span>
                    <Button type="button" variant="ghost" size="sm" className="text-destructive" onClick={() => void deletePipeline(pipeline.id, pipeline.name)}>
                      Delete
                    </Button>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
        </Tabs.Panel>
        <Tabs.Panel value="files" keepMounted>
        <Card>
          <CardHeader className="flex flex-wrap items-center justify-between gap-3">
            <div><CardTitle><h2>Data files</h2></CardTitle><CardDescription>{files.length} of {context.data_files.length} shown</CardDescription></div>
            <ResourceFilters query={query} onQueryChange={setQuery} label="files" sortOrder={sortOrder} onSortChange={setSortOrder} />
          </CardHeader>
          <CardContent>
            {context.data_files.length === 0 ? (
              <p className="text-muted-foreground">No data files yet.</p>
            ) : files.length === 0 ? (
              <p>No matching files.</p>
            ) : (
              <ul className="divide-y">
                {files.map((file) => (
                  <li key={file.id} className="flex flex-col gap-2 py-3 first:pt-0 last:pb-0">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="min-w-0 break-all font-medium">{file.name}</span>
                      <span className="text-xs text-muted-foreground">{formatBytes(file.size)}</span>
                      <span className="text-xs text-muted-foreground">Added {formatDate(file.created_at)}</span>
                      <div className="flex items-center gap-1">
                        {isTextPreview(file.name) && (
                          <Button
                            type="button"
                            variant="ghost"
                            size="sm"
                            onClick={() => void handlePreview(file.id)}
                            aria-expanded={preview?.fileId === file.id}
                          >
                            {previewLoading === file.id ? 'Loading…' : preview?.fileId === file.id ? 'Hide preview' : 'Preview'}
                          </Button>
                        )}
                        <a className={buttonVariants({ variant: 'link', size: 'sm' })} href={api.dataFiles.getContentUrl(file.id)} download={file.name}>
                          Download
                        </a>
                        <Button type="button" variant="ghost" size="sm" className="text-destructive" onClick={() => void deleteDataFile(file.id, file.name)}>
                          Delete
                        </Button>
                      </div>
                    </div>
                    {preview?.fileId === file.id && (
                      <div>
                        <pre className="max-h-80 overflow-auto rounded-md border bg-muted p-3 text-xs whitespace-pre-wrap wrap-anywhere">{preview.content}</pre>
                        {preview.truncated && <p className="mt-1 text-xs text-muted-foreground">Preview limited to the first 64 KB.</p>}
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            )}
            {previewError && <p className="text-sm text-destructive" role="alert">{previewError}</p>}
            <form onSubmit={handleUpload} className="flex flex-col gap-3 border-t pt-4 sm:flex-row sm:items-end">
              <div className="flex min-w-0 flex-1 flex-col gap-1.5">
                <label htmlFor="project-data-file" className="text-sm font-medium">Upload a file</label>
                <input
                  id="project-data-file"
                  name="file"
                  type="file"
                  required
                  onChange={(event) => setSelectedFile(event.target.files?.[0] ?? null)}
                  aria-describedby={uploadError ? 'data-file-upload-error' : undefined}
                  aria-invalid={Boolean(uploadError)}
                  className="block min-w-0 text-sm file:mr-3 file:rounded-md file:border-0 file:bg-secondary file:px-3 file:py-2 file:text-sm file:font-medium file:text-secondary-foreground hover:file:bg-muted"
                />
              </div>
              <Button type="submit" disabled={uploading || !selectedFile}>
                {uploading ? 'Uploading…' : 'Upload file'}
              </Button>
            </form>
            {uploadError && (
              <p id="data-file-upload-error" className="text-sm text-destructive" role="alert">
                {uploadError}
              </p>
            )}
          </CardContent>
        </Card>
        </Tabs.Panel>
        <Tabs.Panel value="runs" keepMounted>
        <Card>
          <CardHeader className="grid-cols-[1fr_auto]">
            <div>
              <CardTitle><h2>Recent runs</h2></CardTitle>
              <CardDescription>{Math.min(runs.length, 5)} of {runs.length} shown</CardDescription>
            </div>
            <div className="flex flex-wrap items-center justify-end gap-2">
              <ResourceFilters query={query} onQueryChange={setQuery} label="runs" sortOrder={sortOrder} onSortChange={setSortOrder} />
              <label className="sr-only" htmlFor="project-run-status">Filter runs by status</label>
              <select id="project-run-status" className="resource-select" value={runStatus} onChange={event => setRunStatus(event.target.value)}>
                <option value="all">All statuses</option>
                {['pending', 'running', 'succeeded', 'failed', 'cancelled', 'skipped'].map(status => <option key={status} value={status}>{status}</option>)}
              </select>
              <a className={buttonVariants({ variant: 'outline', size: 'sm' })} href={`#/projects/${encodeURIComponent(projectId)}/runs`}>View runs</a>
            </div>
          </CardHeader>
          <CardContent>
            {context.runs.length === 0 ? (
              <p className="text-muted-foreground">No runs yet.</p>
            ) : runs.length === 0 ? <p>No matching runs.</p> : (
              <ul className="divide-y">
                {runs.slice(0, 5).map((run) => (
                  <li key={run.id} className="flex flex-wrap items-center justify-between gap-2 py-3 first:pt-0 last:pb-0">
                    <a className="font-medium text-primary underline-offset-4 hover:underline" href={`#/projects/${encodeURIComponent(projectId)}/runs/${encodeURIComponent(run.id)}`}>
                      {run.pipeline}
                    </a>
                    <span className="text-xs text-muted-foreground">{run.started_at ? formatDate(run.started_at) : 'Waiting to start'}</span>
                    <Badge variant={run.status === 'succeeded' ? 'default' : run.status === 'failed' ? 'destructive' : 'secondary'}>
                      {run.status}
                    </Badge>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
        </Tabs.Panel>
        <Tabs.Panel value="artifacts" keepMounted>
        <Card>
          <CardHeader className="flex flex-wrap items-center justify-between gap-3">
            <div><CardTitle><h2>Artifacts</h2></CardTitle><CardDescription>{artifacts.length} of {context.artifacts.length} shown</CardDescription></div>
            <ResourceFilters query={query} onQueryChange={setQuery} label="artifacts" sortOrder={sortOrder} onSortChange={setSortOrder} />
          </CardHeader>
          <CardContent>
            {context.artifacts.length === 0 ? (
              <p className="text-muted-foreground">No artifacts yet.</p>
            ) : artifacts.length === 0 ? (
              <p>No matching artifacts.</p>
            ) : (
              <ul className="divide-y">
                {artifacts.map((artifact) => (
                  <li key={artifact.id} className="flex flex-col gap-2 py-3 first:pt-0 last:pb-0">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="min-w-0">
                        <p className="font-medium">{artifact.kind}</p>
                        <p className="break-all text-xs text-muted-foreground">{artifact.block}</p>
                      </div>
                      <div className="flex items-center gap-1">
                        {isVisualArtifactKind(artifact.kind) && (
                          <Button
                            type="button"
                            variant="ghost"
                            size="sm"
                            onClick={() => void handleArtifactPreview(artifact.id, artifact.kind, artifact.block)}
                            aria-expanded={artifactPreview?.id === artifact.id}
                          >
                            {artifactPreviewLoading === artifact.id ? 'Loading…' : artifactPreview?.id === artifact.id ? 'Hide preview' : 'Preview'}
                          </Button>
                        )}
                        <a className={buttonVariants({ variant: 'link', size: 'sm' })} href={api.artifacts.getContentUrl(artifact.id)} download={`artifact-${artifact.id}`}>
                          Download
                        </a>
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
                      <span>{formatBytes(artifact.size)}</span>
                      {artifact.run_id && context.runs.find(run => run.id === artifact.run_id) && (() => {
                        const run = context.runs.find(candidate => candidate.id === artifact.run_id)
                        return run ? <a className="text-primary underline-offset-4 hover:underline" href={`#/projects/${encodeURIComponent(projectId)}/runs/${encodeURIComponent(run.id)}`}>Run: {run.pipeline} · {run.status}</a> : null
                      })()}
                    </div>
                    {artifactPreview?.id === artifact.id && (
                      <img className="max-h-80 max-w-full rounded-md border object-contain" src={artifactPreview.dataUrl} alt={`${artifactPreview.kind} artifact produced by ${artifactPreview.block}`} />
                    )}
                  </li>
                ))}
              </ul>
            )}
            {artifactPreviewError && <p className="text-sm text-destructive" role="alert">{artifactPreviewError}</p>}
          </CardContent>
        </Card>
        </Tabs.Panel>
      </Tabs.Root>
    </div>
  )
}

function formatBytes(size: number): string {
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / (1024 * 1024)).toFixed(1)} MB`
}

function formatDate(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? 'Unknown date' : date.toLocaleString()
}

function sortBy<T>(items: T[], order: 'newest' | 'oldest' | 'name-asc' | 'name-desc' | 'largest', name: (item: T) => string, date: (item: T) => string | null, size?: (item: T) => number): T[] {
  return [...items].sort((left, right) => {
    if (order === 'name-asc' || order === 'name-desc') {
      const comparison = name(left).localeCompare(name(right))
      return order === 'name-asc' ? comparison : -comparison
    }
    if (order === 'largest' && size) return size(right) - size(left)
    const leftDate = date(left) ? new Date(date(left) as string).getTime() : 0
    const rightDate = date(right) ? new Date(date(right) as string).getTime() : 0
    return order === 'oldest' ? leftDate - rightDate : rightDate - leftDate
  })
}

function ResourceFilters({ query, onQueryChange, label, sortOrder, onSortChange }: {
  query: string
  onQueryChange: (value: string) => void
  label: string
  sortOrder: 'newest' | 'oldest' | 'name-asc' | 'name-desc' | 'largest'
  onSortChange: (value: 'newest' | 'oldest' | 'name-asc' | 'name-desc' | 'largest') => void
}) {
  return <div className="flex flex-wrap items-center gap-2">
    <input className="studio-search" type="search" aria-label={`Search ${label}`} placeholder={`Search ${label}…`} value={query} onChange={event => onQueryChange(event.target.value)} />
    <label className="sr-only" htmlFor={`sort-${label}`}>Sort {label}</label>
    <select id={`sort-${label}`} className="resource-select" value={sortOrder} onChange={event => onSortChange(event.target.value as typeof sortOrder)}>
      <option value="newest">Newest first</option>
      <option value="oldest">Oldest first</option>
      <option value="name-asc">Name A–Z</option>
      <option value="name-desc">Name Z–A</option>
      {label === 'files' || label === 'artifacts' ? <option value="largest">Largest first</option> : null}
    </select>
  </div>
}

function isTextPreview(name: string): boolean {
  return /\.(csv|tsv|txt|json|md)$/i.test(name)
}

function isVisualArtifactKind(kind: string): boolean {
  return /plot|chart|image|visual/i.test(kind)
}

function readFileAsBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => {
      if (typeof reader.result !== 'string') {
        reject(new Error('Could not read the selected file'))
        return
      }
      const comma = reader.result.indexOf(',')
      if (comma < 0) {
        reject(new Error('Could not encode the selected file'))
        return
      }
      resolve(reader.result.slice(comma + 1))
    }
    reader.onerror = () => reject(reader.error ?? new Error('Could not read the selected file'))
    reader.readAsDataURL(file)
  })
}

function readBlobAsDataUrl(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => {
      if (typeof reader.result === 'string') resolve(reader.result)
      else reject(new Error('Could not read artifact preview'))
    }
    reader.onerror = () => reject(reader.error ?? new Error('Could not read artifact preview'))
    reader.readAsDataURL(blob)
  })
}
