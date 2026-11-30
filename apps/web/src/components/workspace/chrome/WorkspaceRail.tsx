import { ArrowLeft, CircleHelp, Command, PanelLeft } from 'lucide-react'
import type { Health } from '@/api/types'
import { Button } from '@/components/ui/button'
import { HealthBadge } from '@/components/layout/HealthBadge'
import { ThemeToggle } from '@/components/layout/ThemeToggle'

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
    <aside
      className="flex flex-col items-center gap-1.5 overflow-hidden border-r border-border bg-sidebar px-1.5 py-2.5 max-[599px]:flex-row max-[599px]:border-r-0 max-[599px]:border-b max-[599px]:border-border"
      aria-label="Workspace navigation"
    >
      <Button variant="ghost" size="icon" onClick={onProjects} aria-label="Back to projects" title="Back to projects">
        <ArrowLeft />
      </Button>
      <div className="mt-3 flex flex-col items-center gap-1 max-[599px]:m-0 max-[599px]:flex-row">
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
      <div className="mt-auto flex flex-col items-center gap-1.5 max-[599px]:m-0 max-[599px]:ml-auto max-[599px]:flex-row">
        <Button variant="ghost" size="icon" onClick={onCommand} aria-label="Command palette" title="Command palette (Ctrl+K)">
          <Command />
        </Button>
        <Button variant="ghost" size="icon" onClick={onShortcuts} aria-label="Keyboard shortcuts" title="Keyboard shortcuts (?)">
          <CircleHelp />
        </Button>
        <ThemeToggle />
        <span className="grid place-items-center max-[599px]:hidden">
          <HealthBadge health={health} offline={offline} compact />
        </span>
      </div>
    </aside>
  )
}
