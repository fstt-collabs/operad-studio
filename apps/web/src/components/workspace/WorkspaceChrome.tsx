import { useEffect, useRef, useState } from 'react'
import { ArrowLeft, ChevronRight, CircleCheck, CircleHelp, CircleX, Command, Copy, Ellipsis, FileInput, FileOutput, LoaderCircle, PanelLeft, Play, Save, Search, Settings2, Square, Trash2, TriangleAlert } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import { HealthBadge } from '../HealthBadge'
import { ThemeToggle } from '../ThemeToggle'
import type { Health, RunStatus, ValidationIssue } from '../../api/types'

export function WorkspaceRail({ leftOpen, onToggleResources, onProjects, onCommand, onShortcuts, health, offline }: {
  leftOpen: boolean
  onToggleResources: () => void
  onProjects: () => void
  onCommand: () => void
  onShortcuts: () => void
  health: Health | null
  offline: boolean
}) {
  return (
    <aside className="ws-rail" aria-label="Workspace navigation">
      <Button variant="ghost" size="icon" onClick={onProjects} aria-label="Back to projects" title="Back to projects">
        <ArrowLeft />
      </Button>
      <div className="ws-rail-group">
        <Button
          variant={leftOpen ? 'secondary' : 'ghost'}
          size="icon"
          onClick={onToggleResources}
          aria-label="Toggle project resources"
          aria-pressed={leftOpen}
          title="Project resources (Ctrl+B)"
        >
          <PanelLeft />
        </Button>
      </div>
      <div className="ws-rail-bottom">
        <Button variant="ghost" size="icon" onClick={onCommand} aria-label="Command palette" title="Command palette (Ctrl+K)">
          <Command />
        </Button>
        <Button variant="ghost" size="icon" onClick={onShortcuts} aria-label="Keyboard shortcuts" title="Keyboard shortcuts (?)">
          <CircleHelp />
        </Button>
        <ThemeToggle />
        <span className="ws-rail-health"><HealthBadge health={health} offline={offline} compact /></span>
      </div>
    </aside>
  )
}

export type OverflowAction = 'import' | 'duplicate' | 'export' | 'delete' | 'settings'

export function WorkspaceTopBar({ projectName, pipelineName, hasPipeline, saving, starting, onNameChange, onSave, onRun, onOverflow }: {
  projectName: string
  pipelineName: string
  hasPipeline: boolean
  saving: boolean
  starting: boolean
  onNameChange: (value: string) => void
  onSave: () => void
  onRun: () => void
  onOverflow: (action: OverflowAction) => void
}) {
  const [draft, setDraft] = useState(pipelineName)
  const [original, setOriginal] = useState(pipelineName)
  const previousName = useRef(pipelineName)

  useEffect(() => {
    // The pipeline detail can arrive after this bar mounts with a placeholder name.
    if (draft === previousName.current) {
      setDraft(pipelineName)
      setOriginal(pipelineName)
    }
    previousName.current = pipelineName
  }, [pipelineName, draft])

  function cancel() {
    onNameChange(original)
    setDraft(original)
  }
  return (
    <header className="ws-topbar">
      <div className="ws-crumbs">
        <span className="ws-crumb-project" title={`Project: ${projectName}`}>{projectName}</span>
        <ChevronRight className="ws-crumb-separator" aria-hidden size={13} />
        <label className="sr-only" htmlFor="ws-pipeline-name">Pipeline name</label>
        <input
          id="ws-pipeline-name"
          className="ws-name-input"
          value={draft}
          maxLength={100}
          onChange={(event) => { setDraft(event.target.value); onNameChange(event.target.value) }}
          onFocus={() => setOriginal(pipelineName)}
          onKeyDown={(event) => {
            if (event.key === 'Enter') event.currentTarget.blur()
            if (event.key === 'Escape') { cancel(); event.currentTarget.blur() }
          }}
          title="Pipeline name — Enter to apply, Escape to revert"
        />
      </div>
      <div className="ws-actions">
        <DropdownMenu>
          <DropdownMenuTrigger render={<Button size="icon-sm" variant="ghost" aria-label="More pipeline actions" title="More pipeline actions" />}>
            <Ellipsis />
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-56">
            <DropdownMenuItem onClick={() => onOverflow('import')}><FileInput className="icon-align" />Import definition</DropdownMenuItem>
            <DropdownMenuItem onClick={() => onOverflow('export')}><FileOutput className="icon-align" />Export definition</DropdownMenuItem>
            <DropdownMenuItem onClick={() => onOverflow('duplicate')}><Copy className="icon-align" />Duplicate pipeline</DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem onClick={() => onOverflow('settings')}><Settings2 className="icon-align" />Project settings</DropdownMenuItem>
            {hasPipeline && <DropdownMenuItem variant="destructive" onClick={() => onOverflow('delete')}><Trash2 className="icon-align" />Delete pipeline</DropdownMenuItem>}
          </DropdownMenuContent>
        </DropdownMenu>
        <span className="ws-action-divider" aria-hidden />
        <Button size="sm" variant="outline" onClick={onSave} disabled={saving || starting}>
          {saving ? <LoaderCircle className="spin icon-align" aria-hidden /> : <Save className="icon-align" aria-hidden />}Save
        </Button>
        <Button size="sm" onClick={onRun} disabled={saving || starting}>
          {starting ? <LoaderCircle className="spin icon-align" aria-hidden /> : <Play className="icon-align" aria-hidden />}Save &amp; run
        </Button>
      </div>
    </header>
  )
}

export function WorkspaceStatusBar({ dirty, issues, run, nodeCount, edgeCount, version, onCancel, onIssues, onOutput, onRun }: {
  dirty: boolean
  issues: ValidationIssue[]
  run: { status: RunStatus; done: number; total: number; startedAt: string | null; finishedAt: string | null } | null
  nodeCount: number
  edgeCount: number
  version: string
  onCancel: () => void
  onIssues: () => void
  onOutput: () => void
  onRun: () => void
}) {
  const errors = issues.filter((issue) => issue.severity === 'error').length
  const warnings = issues.length - errors
  const active = run?.status === 'pending' || run?.status === 'running'
  return (
    <footer className="ws-statusbar">
      <div className="ws-status-left">
        <span className="ws-status-muted">{dirty ? 'Unsaved changes' : 'Saved'}</span>
        <button type="button" onClick={onIssues} className="ws-status-button" title="Show validation issues">
          {errors > 0
            ? <CircleX aria-hidden className="size-3.5 icon-align text-destructive" />
            : warnings > 0
              ? <TriangleAlert aria-hidden className="size-3.5 icon-align text-warning" />
              : <CircleCheck aria-hidden className="size-3.5 icon-align text-success" />}
          <span>{errors} errors</span>
          <span>{warnings} warnings</span>
        </button>
      </div>
      <div className="ws-status-center">
        {run ? (
          <button type="button" onClick={onRun} className="ws-status-button" title="Open run details">
            <span className={`ws-run-status ws-run-${run.status}`}>{run.status}</span>
            <span>{run.done}/{run.total}</span>
            <RunClock startedAt={run.startedAt} finishedAt={run.finishedAt} />
          </button>
        ) : (
          <span className="ws-status-muted">No active run</span>
        )}
        {active && (
          <Button size="xs" variant="outline" onClick={onCancel}>
            <Square aria-hidden className="icon-align" />Cancel
          </Button>
        )}
      </div>
      <div className="ws-status-right">
        <span className="ws-status-pair"><span>{nodeCount} blocks</span><span>{edgeCount} links</span></span>
        <button type="button" onClick={onOutput} className="ws-status-button" title="Show output panel">
          <Search aria-hidden className="size-3.5 icon-align" />Output
        </button>
        <span className="ws-status-muted">v{version}</span>
      </div>
    </footer>
  )
}

function RunClock({ startedAt, finishedAt }: { startedAt: string | null; finishedAt: string | null }) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (finishedAt) return
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [finishedAt])
  if (!startedAt) return <>—</>
  const seconds = Math.max(0, Math.round((new Date(finishedAt ?? now).getTime() - new Date(startedAt).getTime()) / 1000))
  return <>{seconds}s</>
}
