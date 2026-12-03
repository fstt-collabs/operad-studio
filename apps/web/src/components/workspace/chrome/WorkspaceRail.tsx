import { CircleHelp, Command, PanelLeft } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { AppRail } from '@/components/layout/AppRail'

export function WorkspaceRail({ leftOpen, onToggleResources, onCommand, onShortcuts }: {
  leftOpen: boolean
  onToggleResources: () => void
  onCommand: () => void
  onShortcuts: () => void
}) {
  return (
    <AppRail utilities={(
      <>
        <Button variant="ghost" size="icon" onClick={onCommand} aria-label="Command palette" title="Command palette (Ctrl+K)">
          <Command />
        </Button>
        <Button variant="ghost" size="icon" onClick={onShortcuts} aria-label="Keyboard shortcuts" title="Keyboard shortcuts (?)">
          <CircleHelp />
        </Button>
      </>
    )}>
      <Button
        variant={leftOpen ? 'secondary' : 'ghost'}
        size="icon"
        onClick={onToggleResources}
        aria-label="Project resources"
        aria-expanded={leftOpen}
        aria-controls={leftOpen ? 'project-resources' : undefined}
        title="Project resources (Ctrl+B)"
      >
        <PanelLeft />
      </Button>
    </AppRail>
  )
}
