import { useEffect, useState } from 'react'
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
      <div className="panel" role="status" aria-live="polite">
        <p className="muted">Loading project context...</p>
      </div>
    )
  }

  if (error || !context) {
    return (
      <div className="panel panel-error" role="alert">
        <h2>Failed to load project</h2>
        <p>{error ?? 'Unknown error'}</p>
        <p>
          <a href="#/projects">&larr; Back to projects</a>
        </p>
      </div>
    )
  }

  return (
    <div className="view-container">
      <header className="page-header">
        <span className="eyebrow">
          <a href="#/projects">Projects</a> / {context.project.name}
        </span>
        <h1>{context.project.name}</h1>
        <p className="lede">Project workspace for managing pipelines, data, runs, and artifacts.</p>
      </header>

      <div className="status-grid">
        <div className="status-card">
          <h2>Pipelines</h2>
          <p>{context.pipelines.length} configured</p>
        </div>
        <div className="status-card">
          <h2>Data Files</h2>
          <p>{context.data_files.length} uploaded</p>
        </div>
        <div className="status-card">
          <h2>Runs</h2>
          <p>{context.runs.length} recorded</p>
        </div>
        <div className="status-card">
          <h2>Artifacts</h2>
          <p>{context.artifacts.length} saved</p>
        </div>
      </div>
    </div>
  )
}
