import { useEffect, useState } from 'react'
import { LoaderCircle, RefreshCw, Search } from 'lucide-react'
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
import { Input } from '@/components/ui/input'
import { api } from '../api/client'
import type { ProjectInfo } from '../api/types'
import { useLandingActions } from '../components/landing-actions'
import { ProjectCard, type CardVariant } from '../components/ProjectCard'
import { RenameProjectDialog } from '../components/RenameProjectDialog'

const variants: CardVariant[] = ['stripe', 'gradient', 'dot', 'plain']
const sampleProject: ProjectInfo = {
  id: 'sample',
  name: 'Customer churn',
  created_at: '2026-01-01T00:00:00Z',
}

export function ProjectsView() {
  const showcase = new URLSearchParams(window.location.hash.split('?')[1] ?? '').has('showcase')
  const { openCreate } = useLandingActions()
  const [projects, setProjects] = useState<ProjectInfo[]>([])
  const [loading, setLoading] = useState(true)
  const [reloadKey, setReloadKey] = useState(0)
  const [error, setError] = useState<string | null>(null)
  const [query, setQuery] = useState('')
  const [deleteTarget, setDeleteTarget] = useState<ProjectInfo | null>(null)
  const [deletingProjectId, setDeletingProjectId] = useState<string | null>(null)
  const [deleteError, setDeleteError] = useState<string | null>(null)
  const [renameTarget, setRenameTarget] = useState<ProjectInfo | null>(null)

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

  const visible = projects.filter((project) =>
    project.name.toLowerCase().includes(query.trim().toLowerCase()),
  )
  const sample: ProjectInfo = projects[0] ?? sampleProject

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

  function handleRenamed(updated: ProjectInfo) {
    setProjects((current) => current.map((project) => (project.id === updated.id ? updated : project)))
  }

  return (
    <div className="flex flex-col gap-7">
      <section className="landing-hero">
        <h1 className="landing-title">Projects</h1>
        <p className="landing-lede">Your local projects. Everything stays on this machine.</p>
        <p className="landing-meta">
          {loading ? 'Loading…' : `${projects.length} ${projects.length === 1 ? 'project' : 'projects'}`}
        </p>
      </section>

      <div className="relative max-w-xs">
        <Search
          className="absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground"
          aria-hidden="true"
        />
        <Input
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Search projects"
          aria-label="Search projects"
          className="pl-8"
        />
      </div>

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

      {showcase && !loading && !error && (
        <section className="flex flex-col gap-3" aria-label="Card variants">
          <h2 className="text-sm font-medium">Card variants</h2>
          <div className="grid gap-3 sm:grid-cols-2">
            {variants.map((variant) => (
              <div key={variant} className="flex min-w-0 flex-col gap-1.5">
                <span className="text-xs text-muted-foreground">{variant}</span>
                <ul className="project-grid">
                  <ProjectCard
                    project={sample}
                    variant={variant}
                    onRename={() => undefined}
                    onDelete={() => undefined}
                  />
                </ul>
              </div>
            ))}
          </div>
        </section>
      )}

      {loading && (
        <div className="project-grid" role="status" aria-label="Loading projects">
          {[0, 1, 2].map((index) => (
            <div key={index} className="surface h-20 animate-pulse" aria-hidden="true">
              <div className="flex flex-col gap-2.5 p-4">
                <div className="h-3.5 w-2/3 rounded-full bg-muted" />
                <div className="h-2.5 w-1/2 rounded-full bg-muted/70" />
              </div>
            </div>
          ))}
        </div>
      )}

      {!loading && !error && projects.length === 0 && (
        <div className="empty-panel">
          <p className="empty-panel__title">No projects yet</p>
          <p className="empty-panel__text">Create a project to start adding data files and pipelines.</p>
          <Button type="button" onClick={openCreate}>
            New project
          </Button>
        </div>
      )}

      {!loading && !error && projects.length > 0 && visible.length === 0 && (
        <p className="text-sm text-muted-foreground">No matching projects.</p>
      )}

      {!loading && !error && visible.length > 0 && (
        <ul className="project-grid" aria-label="Projects">
          {visible.map((project) => (
            <ProjectCard
              key={project.id}
              project={project}
              deleting={deletingProjectId === project.id}
              onRename={setRenameTarget}
              onDelete={setDeleteTarget}
            />
          ))}
        </ul>
      )}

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
              Delete &ldquo;{deleteTarget?.name}&rdquo; and everything in it? This cannot be undone.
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

      <RenameProjectDialog
        key={renameTarget?.id ?? 'none'}
        project={renameTarget}
        open={renameTarget !== null}
        onOpenChange={(open) => {
          if (!open) setRenameTarget(null)
        }}
        onRenamed={handleRenamed}
      />
    </div>
  )
}
