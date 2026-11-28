import { useEffect, useState } from 'react'
import { LoaderCircle, Plus, RefreshCw } from 'lucide-react'
import { Alert, AlertAction, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { api } from '../api/client'
import type { ProjectInfo } from '../api/types'
import { NewProjectDialog } from '../components/NewProjectDialog'
import { ProjectArt } from '../components/ProjectArt'
import { ProjectCard } from '../components/ProjectCard'

const accents = ['#6b70a8', '#4c8d84', '#a9824f', '#7c74a6']

export function ProjectsView() {
  const [projects, setProjects] = useState<ProjectInfo[]>([])
  const [loading, setLoading] = useState(true)
  const [reloadKey, setReloadKey] = useState(0)
  const [error, setError] = useState<string | null>(null)
  const [createOpen, setCreateOpen] = useState(false)
  const [deleteTarget, setDeleteTarget] = useState<ProjectInfo | null>(null)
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

  function handleCreated(project: ProjectInfo) {
    setProjects((current) => [...current, project])
    window.location.hash = `#/projects/${encodeURIComponent(project.id)}`
  }

  async function confirmDelete() {
    const target = deleteTarget
    if (!target || deletingProjectId) return

    setDeletingProjectId(target.id)
    setDeleteError(null)
    try {
      await api.projects.delete(target.id)
      setProjects((current) => current.filter((project) => project.id !== target.id))
      setDeleteTarget(null)
    } catch (err) {
      setDeleteError(err instanceof Error ? err.message : 'Could not delete the project')
    } finally {
      setDeletingProjectId(null)
    }
  }

  return (
    <div className="flex flex-col gap-8">
      <section className="landing-hero">
        <p className="landing-kicker">local workspace</p>
        <div className="landing-hero-row">
          <div>
            <h1 className="landing-title">Projects</h1>
            <p className="landing-lede">
              Build data pipelines on your machine. Each project keeps its files, runs and fitted
              models in one place — nothing leaves this computer.
            </p>
          </div>
          <Button type="button" size="lg" onClick={() => setCreateOpen(true)}>
            <Plus aria-hidden />
            New project
          </Button>
        </div>
        <p className="landing-meta">
          <span>
            {loading
              ? 'Loading projects…'
              : `${projects.length} ${projects.length === 1 ? 'project' : 'projects'}`}
          </span>
          <span className="landing-meta__dot" aria-hidden="true" />
          <span>stored locally</span>
        </p>
      </section>

      {error && (
        <Alert variant="destructive">
          <AlertTitle>Could not load projects</AlertTitle>
          <AlertDescription className="wrap-anywhere">{error}</AlertDescription>
          <AlertAction>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setReloadKey((current) => current + 1)}
              disabled={loading}
            >
              <RefreshCw aria-hidden className="size-3.5" />
              {loading ? 'Retrying…' : 'Retry'}
            </Button>
          </AlertAction>
        </Alert>
      )}

      {loading && (
        <div className="project-grid" role="status" aria-label="Loading projects">
          {[0, 1, 2].map((index) => (
            <div key={index} className="surface h-[15.5rem] animate-pulse" aria-hidden="true">
              <div className="h-[8.75rem] border-b border-border bg-muted/60" />
              <div className="flex flex-col gap-3 p-4">
                <div className="h-3.5 w-2/3 rounded-full bg-muted" />
                <div className="h-2.5 w-1/2 rounded-full bg-muted/70" />
              </div>
            </div>
          ))}
        </div>
      )}

      {!loading && !error && projects.length === 0 && (
        <div className="empty-panel">
          <ProjectArt className="h-24 w-full" />
          <p className="empty-panel__title">No projects yet</p>
          <p className="empty-panel__text">
            Create a project to start adding data files and building your first pipeline.
          </p>
          <Button type="button" onClick={() => setCreateOpen(true)}>
            <Plus aria-hidden />
            Create your first project
          </Button>
        </div>
      )}

      {!loading && !error && projects.length > 0 && (
        <ul className="project-grid" aria-label="Projects">
          {projects.map((project, index) => (
            <ProjectCard
              key={project.id}
              project={project}
              accent={accents[index % accents.length]!}
              deleting={deletingProjectId === project.id}
              onDelete={setDeleteTarget}
            />
          ))}
        </ul>
      )}

      <footer className="landing-footer">
        <span>operad studio · local by design</span>
        <span>data files · pipelines · runs · artifacts</span>
      </footer>

      <NewProjectDialog open={createOpen} onOpenChange={setCreateOpen} onCreated={handleCreated} />

      <Dialog
        open={deleteTarget !== null}
        onOpenChange={(open) => {
          if (!open) {
            setDeleteTarget(null)
            setDeleteError(null)
          }
        }}
      >
        <DialogContent aria-label="Delete project">
          <DialogHeader>
            <DialogTitle>Delete this project?</DialogTitle>
            <DialogDescription>
              &ldquo;{deleteTarget?.name}&rdquo; and all of its files, pipelines, runs and artifacts
              will be removed from this machine. This cannot be undone.
            </DialogDescription>
          </DialogHeader>
          {deleteError && (
            <p role="alert" className="text-sm text-destructive">
              {deleteError}
            </p>
          )}
          <DialogFooter>
            <DialogClose render={<Button type="button" variant="outline" />}>Cancel</DialogClose>
            <Button
              type="button"
              variant="destructive"
              onClick={() => void confirmDelete()}
              disabled={deletingProjectId !== null}
              aria-busy={deletingProjectId !== null}
            >
              {deletingProjectId !== null && (
                <LoaderCircle className="size-3.5 animate-spin" aria-hidden />
              )}
              {deletingProjectId !== null ? 'Deleting…' : 'Delete project'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
