import { useEffect, useState } from 'react'
import { api } from '../api/client'
import type { ProjectInfo } from '../api/types'
import { LayersIcon } from '../components/icons'

export function ProjectsView() {
  const [projects, setProjects] = useState<ProjectInfo[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    async function load() {
      try {
        setLoading(true)
        const list = await api.projects.list()
        if (!cancelled) {
          setProjects(list)
          setError(null)
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : 'Failed to load projects')
        }
      } finally {
        if (!cancelled) setLoading(false)
      }
    }
    void load()
    return () => {
      cancelled = true
    }
  }, [])

  return (
    <div className="view-container">
      <header className="page-header">
        <span className="eyebrow">Local Workspace</span>
        <h1>Projects</h1>
        <p className="lede">
          Create and open local projects. Each project holds data files, pipelines, runs, and fitted
          model artifacts.
        </p>
      </header>

      {loading && (
        <div className="panel" role="status" aria-live="polite">
          <p className="muted">Loading projects...</p>
        </div>
      )}

      {error && (
        <div className="panel panel-error" role="alert">
          <h2>Could not load projects</h2>
          <p>{error}</p>
        </div>
      )}

      {!loading && !error && projects.length === 0 && (
        <div className="panel empty-state">
          <div className="empty-icon">
            <LayersIcon />
          </div>
          <h2>No projects yet</h2>
          <p className="muted">
            Get started by creating your first project. Project creation and management will be
            available in issue #57.
          </p>
        </div>
      )}

      {!loading && !error && projects.length > 0 && (
        <div className="project-grid">
          {projects.map((p) => (
            <a key={p.id} href={`#/projects/${p.id}`} className="project-card">
              <h3>{p.name}</h3>
              <span className="muted">Created: {new Date(p.created_at).toLocaleDateString()}</span>
            </a>
          ))}
        </div>
      )}
    </div>
  )
}
