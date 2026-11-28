import { useState, type ReactNode } from 'react'
import { Plus } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { useHealth } from '../hooks/useHealth'
import { BrandMark } from './BrandMark'
import { LandingActionsContext } from './landing-actions'
import { NewProjectDialog } from './NewProjectDialog'
import { ThemeToggle } from './ThemeToggle'

export function LandingShell({ children }: { children: ReactNode }) {
  const { health, offline } = useHealth()
  const [createOpen, setCreateOpen] = useState(false)
  const status = offline ? 'offline' : health ? 'online' : undefined

  return (
    <LandingActionsContext.Provider value={{ openCreate: () => setCreateOpen(true) }}>
      <div className="landing-shell">
        <aside className="landing-rail" aria-label="Workspace actions">
          <a href="#/projects" className="landing-rail__brand" aria-label="Operad Studio home" title="Operad Studio">
            <BrandMark size={22} />
          </a>

          <Button
            type="button"
            variant="outline"
            size="icon"
            aria-label="New project"
            title="New project"
            onClick={() => setCreateOpen(true)}
          >
            <Plus aria-hidden />
          </Button>

          <div className="landing-rail__bottom">
            <span
              className="landing-status"
              data-online={status === 'online' || undefined}
              data-offline={status === 'offline' || undefined}
              title={offline ? 'API offline' : health ? `API v${health.version} · ${health.env}` : 'Checking API'}
              aria-label={offline ? 'API offline' : health ? 'API online' : 'Checking API'}
              role="img"
            />
            <ThemeToggle />
          </div>
        </aside>

        <main className="landing-main" id="main-content">
          {children}
        </main>
      </div>

      <NewProjectDialog
        open={createOpen}
        onOpenChange={setCreateOpen}
        onCreated={(project) => {
          window.location.hash = `#/projects/${encodeURIComponent(project.id)}`
        }}
      />
    </LandingActionsContext.Provider>
  )
}
