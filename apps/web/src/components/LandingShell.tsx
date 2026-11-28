import { useState, type ReactNode } from 'react'
import { Plus } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { BrandMark } from './BrandMark'
import { LandingActionsContext } from './landing-actions'
import { NewProjectDialog } from './NewProjectDialog'
import { ThemeToggle } from './ThemeToggle'

export function LandingShell({ children }: { children: ReactNode }) {
  const [createOpen, setCreateOpen] = useState(false)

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
