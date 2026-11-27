import { useEffect, useState } from 'react'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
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

  const projectCounts = [
    { label: 'Pipelines', count: context.pipelines.length, suffix: 'configured' },
    { label: 'Data Files', count: context.data_files.length, suffix: 'uploaded' },
    { label: 'Runs', count: context.runs.length, suffix: 'recorded' },
    { label: 'Artifacts', count: context.artifacts.length, suffix: 'saved' },
  ]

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

      <div className="grid gap-3 sm:grid-cols-2 min-[1081px]:grid-cols-4">
        {projectCounts.map(({ label, count, suffix }) => (
          <Card key={label}>
            <CardHeader>
              <CardTitle><h2>{label}</h2></CardTitle>
              <CardDescription>{count} {suffix}</CardDescription>
            </CardHeader>
          </Card>
        ))}
      </div>
    </div>
  )
}
