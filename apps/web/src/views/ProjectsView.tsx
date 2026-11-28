import { useEffect, useState, type FormEvent } from 'react'
import { Alert, AlertAction, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { api } from '../api/client'
import type { ProjectInfo } from '../api/types'
import { LayersIcon } from '../components/icons'

export function ProjectsView() {
  const [projects, setProjects] = useState<ProjectInfo[]>([])
  const [loading, setLoading] = useState(true)
  const [reloadKey, setReloadKey] = useState(0)
  const [error, setError] = useState<string | null>(null)
  const [projectName, setProjectName] = useState('')
  const [creating, setCreating] = useState(false)
  const [createError, setCreateError] = useState<string | null>(null)
  const [deletingProjectId, setDeletingProjectId] = useState<string | null>(null)
  const [deleteError, setDeleteError] = useState<string | null>(null)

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
  }, [reloadKey])

  async function handleCreateProject(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const name = projectName.trim()
    if (!name || creating) return

    setCreating(true)
    setCreateError(null)
    try {
      const project = await api.projects.create({ name })
      setProjects((current) => [...current, project])
      window.location.hash = `#/projects/${encodeURIComponent(project.id)}`
    } catch (err) {
      setCreateError(err instanceof Error ? err.message : 'Failed to create project')
    } finally {
      setCreating(false)
    }
  }

  async function handleDeleteProject(projectId: string, projectName: string) {
    if (!window.confirm(`Delete project “${projectName}” and its files and artifacts? This cannot be undone.`)) return
    setDeletingProjectId(projectId)
    setDeleteError(null)
    try {
      await api.projects.delete(projectId)
      setProjects((current) => current.filter((project) => project.id !== projectId))
    } catch (err) {
      setDeleteError(err instanceof Error ? err.message : 'Could not delete project')
    } finally {
      setDeletingProjectId(null)
    }
  }

  return (
    <div className="view-container">
      <header className="page-header">
        <h1>Projects</h1>
        <p className="lede">
          Create and open local projects. Each project holds data files, pipelines, runs, and fitted
          model artifacts.
        </p>
      </header>

      <Card>
        <CardHeader>
          <CardTitle><h2>Create a project</h2></CardTitle>
          <CardDescription>Start a workspace for your data and pipelines.</CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleCreateProject} className="flex flex-col gap-3 sm:flex-row sm:items-end">
            <div className="flex min-w-0 flex-1 flex-col gap-1.5">
              <label htmlFor="project-name" className="text-sm font-medium">Project name</label>
              <input
                id="project-name"
                name="name"
                value={projectName}
                onChange={(event) => setProjectName(event.target.value)}
                maxLength={100}
                autoComplete="off"
                required
                aria-describedby={createError ? 'project-create-error' : undefined}
                aria-invalid={Boolean(createError)}
                className="h-9 w-full min-w-0 rounded-md border bg-background px-3 text-sm shadow-xs outline-none placeholder:text-muted-foreground focus-visible:ring-3 focus-visible:ring-ring/50"
                placeholder="e.g. Customer churn analysis"
              />
            </div>
            <Button type="submit" disabled={creating || !projectName.trim()}>
              {creating ? 'Creating…' : 'Create project'}
            </Button>
          </form>
          {createError && (
            <p id="project-create-error" className="text-sm text-destructive" role="alert">
              {createError}
            </p>
          )}
        </CardContent>
      </Card>

      {loading && (
        <Card role="status">
          <CardContent className="text-sm text-muted-foreground">Loading projects...</CardContent>
        </Card>
      )}

      {error && (
        <Alert variant="destructive">
          <AlertTitle><h2>Could not load projects</h2></AlertTitle>
          <AlertDescription className="wrap-anywhere">{error}</AlertDescription>
          <AlertAction>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setReloadKey((current) => current + 1)}
              disabled={loading}
            >
              {loading ? 'Retrying…' : 'Retry'}
            </Button>
          </AlertAction>
        </Alert>
      )}

      {deleteError && (
        <Alert variant="destructive">
          <AlertTitle><h2>Could not delete project</h2></AlertTitle>
          <AlertDescription className="wrap-anywhere">{deleteError}</AlertDescription>
        </Alert>
      )}

      {!loading && !error && projects.length === 0 && (
        <Card className="py-12 text-center">
          <CardHeader className="justify-items-center gap-3">
            <span className="grid size-12 place-items-center rounded-lg bg-accent text-accent-foreground">
              <LayersIcon />
            </span>
            <CardTitle><h2>No projects yet</h2></CardTitle>
            <CardDescription>Your new project will appear here.</CardDescription>
          </CardHeader>
        </Card>
      )}

      {!loading && !error && projects.length > 0 && (
        <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,17rem),1fr))] gap-4">
          {projects.map((p) => (
            <Card key={p.id} className="h-full">
              <CardHeader className="grid-cols-[1fr_auto] wrap-anywhere">
                <div>
                  <CardTitle>
                    <a className="text-primary underline-offset-4 hover:underline" href={`#/projects/${encodeURIComponent(p.id)}`}>
                      <h2>{p.name}</h2>
                    </a>
                  </CardTitle>
                  <CardDescription>Created {new Date(p.created_at).toLocaleDateString()}</CardDescription>
                </div>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  className="text-destructive"
                  onClick={() => void handleDeleteProject(p.id, p.name)}
                  disabled={deletingProjectId === p.id}
                >
                  {deletingProjectId === p.id ? 'Deleting…' : 'Delete'}
                </Button>
              </CardHeader>
            </Card>
          ))}
        </div>
      )}
    </div>
  )
}
