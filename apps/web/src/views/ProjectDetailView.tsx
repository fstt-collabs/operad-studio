import { useEffect, useState } from 'react'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { buttonVariants } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { api } from '../api/client'
import type { ProjectContext } from '../api/types'

type ProjectDetailViewProps = {
  projectId: string
}

export function ProjectDetailView({ projectId }: ProjectDetailViewProps) {
  const [context, setContext] = useState<ProjectContext | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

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
  }, [projectId])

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

  return (
    <div className="view-container">
      <header className="page-header">
        <a
          href="#/projects"
          className={buttonVariants({ variant: 'link', size: 'sm', className: 'px-0' })}
        >
          &larr; Back to projects
        </a>
        <h1>{context.project.name}</h1>
        <p className="lede">Project workspace for managing pipelines, data, runs, and artifacts.</p>
      </header>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle><h2>Pipelines</h2></CardTitle>
            <CardDescription>{context.pipelines.length} saved</CardDescription>
          </CardHeader>
          <CardContent>
            {context.pipelines.length === 0 ? (
              <p className="text-muted-foreground">No pipelines yet.</p>
            ) : (
              <ul className="divide-y">
                {context.pipelines.map((pipeline) => (
                  <li key={pipeline.id} className="flex flex-wrap items-center justify-between gap-2 py-3 first:pt-0 last:pb-0">
                    <a className="font-medium text-primary underline-offset-4 hover:underline" href={`#/projects/${encodeURIComponent(projectId)}/pipelines/${encodeURIComponent(pipeline.id)}`}>
                      {pipeline.name}
                    </a>
                    <span className="text-xs text-muted-foreground">Updated {new Date(pipeline.updated_at).toLocaleDateString()}</span>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle><h2>Data files</h2></CardTitle>
            <CardDescription>{context.data_files.length} stored</CardDescription>
          </CardHeader>
          <CardContent>
            {context.data_files.length === 0 ? (
              <p className="text-muted-foreground">No data files yet.</p>
            ) : (
              <ul className="divide-y">
                {context.data_files.map((file) => (
                  <li key={file.id} className="flex flex-wrap items-center justify-between gap-2 py-3 first:pt-0 last:pb-0">
                    <a className="min-w-0 break-all font-medium text-primary underline-offset-4 hover:underline" href={api.dataFiles.getContentUrl(file.id)} download={file.name}>
                      {file.name}
                    </a>
                    <span className="text-xs text-muted-foreground">{formatBytes(file.size)}</span>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="grid-cols-[1fr_auto]">
            <div>
              <CardTitle><h2>Recent runs</h2></CardTitle>
              <CardDescription>{context.runs.length} recorded</CardDescription>
            </div>
            <a className={buttonVariants({ variant: 'outline', size: 'sm' })} href={`#/projects/${encodeURIComponent(projectId)}/runs`}>
              View runs
            </a>
          </CardHeader>
          <CardContent>
            {context.runs.length === 0 ? (
              <p className="text-muted-foreground">No runs yet.</p>
            ) : (
              <ul className="divide-y">
                {context.runs.slice(0, 5).map((run) => (
                  <li key={run.id} className="flex flex-wrap items-center justify-between gap-2 py-3 first:pt-0 last:pb-0">
                    <a className="font-medium text-primary underline-offset-4 hover:underline" href={`#/projects/${encodeURIComponent(projectId)}/runs/${encodeURIComponent(run.id)}`}>
                      {run.pipeline}
                    </a>
                    <Badge variant={run.status === 'succeeded' ? 'default' : run.status === 'failed' ? 'destructive' : 'secondary'}>
                      {run.status}
                    </Badge>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle><h2>Artifacts</h2></CardTitle>
            <CardDescription>{context.artifacts.length} saved</CardDescription>
          </CardHeader>
          <CardContent>
            {context.artifacts.length === 0 ? (
              <p className="text-muted-foreground">No artifacts yet.</p>
            ) : (
              <ul className="divide-y">
                {context.artifacts.map((artifact) => (
                  <li key={artifact.id} className="flex flex-wrap items-center justify-between gap-2 py-3 first:pt-0 last:pb-0">
                    <div className="min-w-0">
                      <p className="font-medium">{artifact.kind}</p>
                      <p className="break-all text-xs text-muted-foreground">{artifact.block}</p>
                    </div>
                    <span className="text-xs text-muted-foreground">{formatBytes(artifact.size)}</span>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}

function formatBytes(size: number): string {
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / (1024 * 1024)).toFixed(1)} MB`
}
