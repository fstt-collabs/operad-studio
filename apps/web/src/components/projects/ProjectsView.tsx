import { useMemo, useRef, useState } from 'react'
import { ChevronLeft, ChevronRight, FileUp, Layers, Plus, RefreshCw } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/api/client'
import { useDeleteProject, useProjects, useRenameProject } from '@/api/hooks'
import type { ProjectInfo, ProjectSummary } from '@/api/types'
import { ConfirmDialog } from '@/components/common/ConfirmDialog'
import { EmptyState } from '@/components/common/EmptyState'
import { FileDropOverlay } from '@/components/common/FileDropOverlay'
import { NameDialog } from '@/components/common/NameDialog'
import { SearchInput } from '@/components/common/SearchInput'
import { useLandingActions } from '@/components/layout/landing-actions'
import { Alert, AlertAction, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { errorMessage } from '@/lib/errors'
import { downloadBlob } from '@/lib/files'
import { formatProjectName, plural } from '@/lib/format'
import { useFileDrop } from '@/hooks/useFileDrop'
import { ProjectCard } from './ProjectCard'
import { ProjectImportDialog } from './ProjectImportDialog'

type SortOrder = 'activity' | 'name' | 'created'

const SORT_OPTIONS: ReadonlyArray<{ value: SortOrder; label: string }> = [
  { value: 'activity', label: 'Recent activity' },
  { value: 'name', label: 'Name A–Z' },
  { value: 'created', label: 'Oldest first' },
]

// The grid fits 3 columns at most (max-w-7xl, minmax(20rem, 1fr)), so the
// page size is a multiple of 3: four full rows.
const PAGE_SIZE = 12

const GRID = 'grid gap-4 [grid-template-columns:repeat(auto-fill,minmax(min(100%,20rem),1fr))]'

const NO_PROJECTS: ProjectSummary[] = []

export function ProjectsView() {
  const { openCreate } = useLandingActions()
  const projectsQuery = useProjects()
  const deleteProject = useDeleteProject()

  const [query, setQuery] = useState('')
  const [sort, setSort] = useState<SortOrder>('activity')
  const [page, setPage] = useState(1)
  const [deleteTarget, setDeleteTarget] = useState<ProjectInfo | null>(null)
  const [deleteError, setDeleteError] = useState<string | null>(null)
  const [renameTarget, setRenameTarget] = useState<ProjectInfo | null>(null)
  const [importSource, setImportSource] = useState<{ file?: File } | null>(null)
  const exporting = useRef(new Set<string>())
  const [exportsInProgress, setExportsInProgress] = useState<string[]>([])
  const renameProject = useRenameProject(renameTarget?.id ?? '')
  const projectDrop = useFileDrop({
    onFile: (file) => setImportSource({ file }),
    onError: (message) => toast.error(message),
    disabled: importSource !== null || renameTarget !== null || deleteTarget !== null,
  })

  const projects = projectsQuery.data ?? NO_PROJECTS
  const loading = projectsQuery.isPending
  const error = projectsQuery.isError ? errorMessage(projectsQuery.error, 'Failed to load projects') : null

  const visible = useMemo(() => {
    const needle = query.trim().toLowerCase()
    const filtered = projects.filter((project) =>
      `${project.name} ${formatProjectName(project.name)}`.toLowerCase().includes(needle),
    )
    return filtered.sort((left, right) => {
      if (sort === 'name') return formatProjectName(left.name).localeCompare(formatProjectName(right.name))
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
    if (!deleteTarget) return
    setDeleteError(null)
    try {
      await deleteProject.mutateAsync(deleteTarget.id)
      setDeleteTarget(null)
    } catch (err) {
      setDeleteError(errorMessage(err, 'Could not delete the project'))
    }
  }

  async function exportProject(project: ProjectInfo) {
    if (exporting.current.has(project.id)) return
    exporting.current.add(project.id)
    setExportsInProgress([...exporting.current])
    const notice = toast.loading('Preparing project archive…')
    try {
      const archive = await api.projects.export(project.id)
      downloadBlob(archive, `${project.name}.zip`)
      toast.success('Project archive downloaded.', { id: notice })
    } catch (err) {
      toast.error(errorMessage(err, 'Could not export the project.'), { id: notice })
    } finally {
      exporting.current.delete(project.id)
      setExportsInProgress([...exporting.current])
    }
  }

  return (
    <div className="flex flex-1 flex-col gap-4" {...projectDrop.dropProps}>
      {projectDrop.dragging && <FileDropOverlay className="fixed inset-0" label="Drop a ZIP to open project import" />}
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-4">
        <h1 className="text-2xl font-semibold tracking-tight">Projects</h1>
        <div className="flex flex-wrap gap-2">
          <Button type="button" variant="outline" onClick={() => setImportSource({})}>
            <FileUp aria-hidden className="size-4 icon-align" />
            Import project
          </Button>
          <Button type="button" onClick={openCreate}>
            <Plus aria-hidden className="size-4 icon-align" />
            New project
          </Button>
        </div>
      </header>

      {(projects.length > 0 || loading) && (
        <div className="flex flex-wrap items-center gap-2">
          <SearchInput
            value={query}
            onChange={(value) => {
              setQuery(value)
              setPage(1)
            }}
            placeholder="Search projects"
            ariaLabel="Search projects"
            className="min-w-40 flex-[1_1_12rem] sm:max-w-64"
          />
          <Select
            items={SORT_OPTIONS}
            value={sort}
            onValueChange={(value) => {
              setSort(value as SortOrder)
              setPage(1)
            }}
          >
            <SelectTrigger aria-label="Sort projects" className="w-36">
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
          <p className="ml-auto text-xs text-muted-foreground tabular-nums" aria-live="polite">
            {loading
              ? 'Loading projects…'
              : query.trim()
                ? `${visible.length} of ${projects.length} ${plural(projects.length, 'project')}`
                : `${projects.length} ${plural(projects.length, 'project')}`}
          </p>
        </div>
      )}

      {error && (
        <Alert variant="destructive">
          <AlertTitle>Could not load projects</AlertTitle>
          <AlertDescription className="break-words">{error}</AlertDescription>
          <AlertAction>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void projectsQuery.refetch()}
              disabled={projectsQuery.isFetching}
            >
              <RefreshCw aria-hidden className="size-3.5 icon-align" />
              {projectsQuery.isFetching ? 'Retrying…' : 'Retry'}
            </Button>
          </AlertAction>
        </Alert>
      )}

      {loading && (
        <div className={GRID} role="status" aria-label="Loading projects">
          {[0, 1, 2].map((index) => (
            <div key={index} className="surface flex min-h-36" aria-hidden="true">
              <div className="flex flex-1 flex-col justify-between gap-4 p-5">
                <div className="flex items-center gap-3">
                  <Skeleton className="size-10 rounded-xl" />
                  <div className="flex flex-col gap-2">
                    <Skeleton className="h-2.5 w-32" />
                    <Skeleton className="h-2.5 w-20" />
                  </div>
                </div>
                <div className="flex gap-3.5 border-t border-border pt-3">
                  <Skeleton className="h-2.5 w-16" />
                  <Skeleton className="h-2.5 w-12" />
                  <Skeleton className="h-2.5 w-10" />
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {!loading && !error && projects.length === 0 && (
        <EmptyState
          className="border border-dashed border-border"
          icon={<Layers size={24} />}
          title="No projects yet"
          description="Create a project to start adding data files and pipelines."
          action={
            <Button type="button" onClick={openCreate}>
              New project
            </Button>
          }
        />
      )}

      {!loading && !error && projects.length > 0 && visible.length === 0 && (
        <EmptyState
          className="border border-dashed border-border py-9"
          title="No matching projects"
          description="Try another search term."
          action={
            <Button type="button" variant="outline" onClick={() => setQuery('')}>
              Clear search
            </Button>
          }
        />
      )}

      {!loading && !error && visible.length > 0 && (
        <>
          <ul className={GRID} aria-label="Projects">
            {pageItems.map((project) => (
              <ProjectCard
                key={project.id}
                project={project}
                deleting={deleteProject.isPending && deleteTarget?.id === project.id}
                exporting={exportsInProgress.includes(project.id)}
                onRename={setRenameTarget}
                onExport={(item) => void exportProject(item)}
                onDelete={setDeleteTarget}
              />
            ))}
          </ul>
          {pageCount > 1 && <nav
            className="flex flex-wrap items-center justify-between gap-x-4 gap-y-3 text-sm text-muted-foreground"
            aria-label="Project pages"
          >
            <span>
              {(currentPage - 1) * PAGE_SIZE + 1}–{Math.min(currentPage * PAGE_SIZE, visible.length)} of {visible.length}
            </span>
            <div className="flex flex-wrap items-center gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setPage(currentPage - 1)}
                disabled={currentPage === 1}
              >
                <ChevronLeft aria-hidden className="size-3.5 icon-align" />
                Previous
              </Button>
              <span className="tabular-nums">
                Page {currentPage} of {pageCount}
              </span>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setPage(currentPage + 1)}
                disabled={currentPage === pageCount}
              >
                Next
                <ChevronRight aria-hidden className="size-3.5 icon-align" />
              </Button>
            </div>
          </nav>}
        </>
      )}

      <ConfirmDialog
        open={deleteTarget !== null}
        onOpenChange={(open) => {
          if (!open) {
            setDeleteTarget(null)
            setDeleteError(null)
          }
        }}
        title="Delete this project?"
        description={`Delete “${deleteTarget ? formatProjectName(deleteTarget.name) : ''}” and everything in it? This cannot be undone.`}
        confirmLabel="Delete project"
        busyLabel="Deleting…"
        busy={deleteProject.isPending}
        error={deleteError}
        onConfirm={() => void confirmDelete()}
      />

      <NameDialog
        open={renameTarget !== null}
        onOpenChange={(open) => {
          if (!open) setRenameTarget(null)
        }}
        title="Rename project"
        description="Give this project a different name."
        label="Project name"
        initialValue={renameTarget?.name ?? ''}
        submitLabel="Save"
        busyLabel="Saving…"
        idPrefix="rename-project"
        onSubmit={async (name) => {
          if (!renameTarget) return
          await renameProject.mutateAsync(name)
        }}
      />
      {importSource && (
        <ProjectImportDialog
          initialFile={importSource.file}
          onClose={() => setImportSource(null)}
        />
      )}
    </div>
  )
}
