import { useState, type ReactNode } from 'react'
import { Plus } from 'lucide-react'
import { useCreateProject } from '@/api/hooks'
import { NameDialog } from '@/components/common/NameDialog'
import { Button } from '@/components/ui/button'
import { BrandMark } from './BrandMark'
import { LandingActionsContext } from './landing-actions'
import { ThemeToggle } from './ThemeToggle'

export function LandingShell({ children }: { children: ReactNode }) {
  const [createOpen, setCreateOpen] = useState(false)
  const createProject = useCreateProject()

  return (
    <LandingActionsContext.Provider value={{ openCreate: () => setCreateOpen(true) }}>
      <div className="grid min-h-svh grid-cols-[3.5rem_minmax(0,1fr)]">
        <aside
          className="sticky top-0 flex h-dvh flex-col items-center gap-2 border-r border-border bg-sidebar px-2 py-3.5"
          aria-label="Workspace actions"
        >
          <a
            href="#/projects"
            className="grid place-items-center rounded-xl text-primary outline-offset-[3px]"
            aria-label="Operad Studio home"
            title="Operad Studio"
          >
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

          <div className="mt-auto flex flex-col items-center">
            <ThemeToggle />
          </div>
        </aside>

        <main
          className="mx-auto flex w-full max-w-7xl min-w-0 flex-col gap-8 px-[clamp(1rem,3vw,2.5rem)] pt-[clamp(1.75rem,4vw,3rem)] pb-10"
          id="main-content"
        >
          {children}
        </main>
      </div>

      <NameDialog
        open={createOpen}
        onOpenChange={setCreateOpen}
        title="New project"
        description="Everything stays on this machine."
        label="Project name"
        placeholder="e.g. Customer churn analysis"
        submitLabel="Create project"
        busyLabel="Creating…"
        showCounter
        idPrefix="new-project"
        onSubmit={async (name) => {
          const project = await createProject.mutateAsync(name)
          window.location.hash = `#/projects/${encodeURIComponent(project.id)}`
        }}
      />
    </LandingActionsContext.Provider>
  )
}
