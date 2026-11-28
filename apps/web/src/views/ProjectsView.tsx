import { useEffect, useMemo, useState } from 'react'
import { ChevronLeft, ChevronRight, LoaderCircle, Plus, RefreshCw, Search } from 'lucide-react'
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
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { api } from '../api/client'
import type { ProjectInfo, ProjectSummary } from '../api/types'
import { LayersIcon } from '../components/icons'
import { useLandingActions } from '../components/landing-actions'
import { ProjectCard } from '../components/ProjectCard'
import { RenameProjectDialog } from '../components/RenameProjectDialog'

type SortOrder = 'activity' | 'name' | 'created'

const SORT_OPTIONS: ReadonlyArray<{ value: SortOrder; label: string }> = [
  { value: 'activity', label: 'Recent activity' },
  { value: 'name', label: 'Name A–Z' },
  { value: 'created', label: 'Date created' },
]

const PAGE_SIZE = 16

export function ProjectsView() {
  const { openCreate } = useLandingActions()
  const [projects, setProjects] = useState<ProjectSummary[]>([])
  const [loading, setLoading] = useState(true)
  const [reloadKey, setReloadKey] = useState(0)
  const [error, setError] = useState<string | null>(null)
  const [query, setQuery] = useState('')
  const [sort, setSort] = useState<SortOrder>('activity')
  const [page, setPage] = useState(1)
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

  const visible = useMemo(() => {
    const needle = query.trim().toLowerCase()
    const filtered = projects.filter((project) => project.name.toLowerCase().includes(needle))
    return filtered.sort((left, right) => {
      if (sort === 'name') return left.name.localeCompare(right.name)
      if (sort === 'created') {
        return new Date(left.created_at).getTime() - new Date(right.created_at).getTime()
      }
      return new Date(right.last_activity_at).getTime() - new Date(left.last_activity_at).getTime()
    })
  }, [projects, query, sort])

  const pageCount = Math.max(1, Math.ceil(visible.length / PAGE_SIZE))
  const currentPage = Math.min(page, pageCount)
  const pageItems = visible.slice((currentPage - 1) * PAGE_SIZE, currentPage * PAGE_SIZE)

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
    setProjects((current) =>
      current.map((project) => (project.id === updated.id ? { ...project, ...updated } : project)),
    )
  }

  return (
    <div className="flex flex-col gap-6">
      <header className="projects-header">
        <div className="landing-hero">
          <h1 className="landing-title">Projects</h1>
          <p className="landing-lede">Your local projects. Everything stays on this machine.</p>
        </div>
        <Button type="button" onClick={openCreate}>
          <Plus aria-hidden className="size-4" />
          New project
        </Button>
      </header>

      <div className="projects-toolbar">
        <p className="projects-count" aria-live="polite">
          {loading
            ? 'Loading…'
            : query.trim()
              ? `${visible.length} of ${projects.length} ${projects.length === 1 ? 'project' : 'projects'}`
              : `${projects.length} ${projects.length === 1 ? 'project' : 'projects'}`}
        </p>
        <div className="projects-toolbar__actions">
          <div className="projects-search">
            <Search
              className="absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground"
              aria-hidden="true"
            />
            <Input
              value={query}
              onChange={(event) => {
                setQuery(event.target.value)
                setPage(1)
              }}
              placeholder="Search projects"
              aria-label="Search projects"
              className="pl-8 bg-card shadow-inset"
            />
          </div>
          <Select
            items={SORT_OPTIONS}
            value={sort}
            onValueChange={(value) => {
              setSort(value as SortOrder)
              setPage(1)
            }}
          >
            <SelectTrigger aria-label="Sort projects" className="projects-sort">
              <SelectValue />
            </SelectTrigger>
            <SelectContent align="end">
              {SORT_OPTIONS.map((option) => (
                <SelectItem key={option.value} value={option.value}>
                  {option.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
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

      {loading && (
        <div className="project-grid" role="status" aria-label="Loading projects">
          {[0, 1, 2].map((index) => (
            <div key={index} className="project-card surface animate-pulse" aria-hidden="true">
              <div className="project-card__link">
                <div className="project-card__head">
                  <div className="project-skeleton__art" />
                  <div className="project-card__heading">
                    <div className="project-skeleton__line w-32" />
                    <div className="project-skeleton__line w-20" />
                  </div>
                </div>
                <div className="project-card__stats">
                  <div className="project-skeleton__line w-16" />
                  <div className="project-skeleton__line w-12" />
                  <div className="project-skeleton__line w-10" />
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {!loading && !error && projects.length === 0 && (
        <div className="empty-panel">
          <span className="empty-panel__icon" aria-hidden="true">
            <LayersIcon size={24} />
          </span>
          <p className="empty-panel__title">No projects yet</p>
          <p className="empty-panel__text">Create a project to start adding data files and pipelines.</p>
          <Button type="button" onClick={openCreate}>
            New project
          </Button>
        </div>
      )}

      {!loading && !error && projects.length > 0 && visible.length === 0 && (
        <div className="empty-panel empty-panel--compact">
          <p className="empty-panel__title">No matching projects</p>
          <p className="empty-panel__text">Try another search term.</p>
          <Button type="button" variant="outline" onClick={() => setQuery('')}>
            Clear search
          </Button>
        </div>
      )}

      {!loading && !error && visible.length > 0 && (
        <>
          <ul className="project-grid" aria-label="Projects">
            {pageItems.map((project) => (
              <ProjectCard
                key={project.id}
                project={project}
                deleting={deletingProjectId === project.id}
                onRename={setRenameTarget}
                onDelete={setDeleteTarget}
              />
            ))}
          </ul>
          <nav className="projects-pagination" aria-label="Project pages">
            <span className="projects-pagination__range">
              {(currentPage - 1) * PAGE_SIZE + 1}–{Math.min(currentPage * PAGE_SIZE, visible.length)} of {visible.length}
            </span>
            <div className="projects-pagination__controls">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setPage(currentPage - 1)}
                disabled={currentPage === 1}
              >
                <ChevronLeft aria-hidden className="size-3.5" />
                Previous
              </Button>
              <span className="projects-pagination__page">Page {currentPage} of {pageCount}</span>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setPage(currentPage + 1)}
                disabled={currentPage === pageCount}
              >
                Next
                <ChevronRight aria-hidden className="size-3.5" />
              </Button>
            </div>
          </nav>
        </>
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
