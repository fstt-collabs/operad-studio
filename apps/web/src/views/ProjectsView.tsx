import { useEffect, useRef, useState } from 'react'
import { ApiError, api } from '../api/client'
import type { ProjectInfo } from '../api/types'
import { LayersIcon, PlusIcon } from '../components/icons'
import { navigate } from '../router'

export function ProjectsView() {
  const [projects, setProjects] = useState<ProjectInfo[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [reloadToken, setReloadToken] = useState(0)

  // Creation form state
  const [showCreateForm, setShowCreateForm] = useState(false)
  const [projectName, setProjectName] = useState('')
  const [creating, setCreating] = useState(false)
  const [createError, setCreateError] = useState<string | null>(null)

  const inputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    let cancelled = false
    async function load() {
      try {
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
  }, [reloadToken])

  useEffect(() => {
    if (showCreateForm) {
      inputRef.current?.focus()
    }
  }, [showCreateForm])

  function handleRetry() {
    setLoading(true)
    setError(null)
    setReloadToken((prev) => prev + 1)
  }

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault()
    const trimmed = projectName.trim()
    if (!trimmed) {
      setCreateError('Project name cannot be blank.')
      inputRef.current?.focus()
      return
    }

    try {
      setCreating(true)
      setCreateError(null)
      const created = await api.projects.create({ name: trimmed })
      navigate(`/projects/${created.id}`)
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setCreateError('A project with this name already exists.')
      } else if (err instanceof ApiError && err.detail) {
        setCreateError(err.detail)
      } else if (err instanceof Error) {
        setCreateError(err.message)
      } else {
        setCreateError('Failed to create project.')
      }
      inputRef.current?.focus()
    } finally {
      setCreating(false)
    }
  }

  function handleCancelCreate() {
    setShowCreateForm(false)
    setProjectName('')
    setCreateError(null)
  }

  return (
    <div className="view-container">
      <header className="page-header projects-header">
        <div>
          <span className="eyebrow">Local Workspace</span>
          <h1>Projects</h1>
          <p className="lede">
            Create and open local projects. Each project holds data files, pipelines, runs, and fitted
            model artifacts.
          </p>
        </div>
        {!loading && !error && projects.length > 0 && !showCreateForm && (
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => setShowCreateForm(true)}
          >
            <PlusIcon />
            <span>New Project</span>
          </button>
        )}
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
          <div className="panel-actions">
            <button type="button" className="btn btn-secondary" onClick={handleRetry}>
              Retry
            </button>
          </div>
        </div>
      )}

      {/* First-run onboarding screen when no projects exist */}
      {!loading && !error && projects.length === 0 && (
        <div className="panel first-run-panel">
          <div className="empty-icon">
            <LayersIcon size={24} />
          </div>
          <h2>Welcome to Operad Studio</h2>
          <p className="muted first-run-desc">
            Get started by creating your first project. Each project holds its own data files,
            pipelines, runs, and fitted model artifacts.
          </p>
          <form className="project-create-form" onSubmit={handleCreate}>
            <div className="form-group">
              <label htmlFor="first-run-project-name" className="form-label">
                Project Name
              </label>
              <div className="form-row">
                <input
                  ref={inputRef}
                  id="first-run-project-name"
                  type="text"
                  className={`input ${createError ? 'input-error' : ''}`}
                  placeholder="e.g. customer-churn"
                  value={projectName}
                  onChange={(e) => {
                    setProjectName(e.target.value)
                    if (createError) setCreateError(null)
                  }}
                  disabled={creating}
                  autoFocus
                />
                <button
                  type="submit"
                  className="btn btn-primary"
                  disabled={creating || !projectName.trim()}
                >
                  {creating ? 'Creating...' : 'Create Project'}
                </button>
              </div>
              {createError && (
                <p className="form-error" role="alert">
                  {createError}
                </p>
              )}
            </div>
          </form>
        </div>
      )}

      {/* Inline project creation form when projects already exist */}
      {!loading && !error && showCreateForm && (
        <div
          className="panel project-create-panel"
          onKeyDown={(e) => {
            if (e.key === 'Escape' && !creating) {
              handleCancelCreate()
            }
          }}
        >
          <div className="panel-heading">
            <div>
              <h2>Create New Project</h2>
              <p className="muted">Enter a unique name to identify your project.</p>
            </div>
          </div>
          <form className="project-create-form" onSubmit={handleCreate}>
            <div className="form-group">
              <label htmlFor="new-project-name" className="form-label">
                Project Name
              </label>
              <div className="form-row">
                <input
                  ref={inputRef}
                  id="new-project-name"
                  type="text"
                  className={`input ${createError ? 'input-error' : ''}`}
                  placeholder="e.g. sales-forecast"
                  value={projectName}
                  onChange={(e) => {
                    setProjectName(e.target.value)
                    if (createError) setCreateError(null)
                  }}
                  disabled={creating}
                  autoFocus
                />
                <button
                  type="submit"
                  className="btn btn-primary"
                  disabled={creating || !projectName.trim()}
                >
                  {creating ? 'Creating...' : 'Create Project'}
                </button>
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={handleCancelCreate}
                  disabled={creating}
                >
                  Cancel
                </button>
              </div>
              {createError && (
                <p className="form-error" role="alert">
                  {createError}
                </p>
              )}
            </div>
          </form>
        </div>
      )}

      {/* Projects list */}
      {!loading && !error && projects.length > 0 && (
        <div className="project-grid">
          {projects.map((p) => (
            <a key={p.id} href={`#/projects/${p.id}`} className="project-card">
              <div className="project-card-header">
                <h3>{p.name}</h3>
              </div>
              <span className="muted">Created: {new Date(p.created_at).toLocaleDateString()}</span>
            </a>
          ))}
        </div>
      )}
    </div>
  )
}
