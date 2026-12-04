import { useState, type ReactNode } from 'react'
import { Plus } from 'lucide-react'
import { useCreateProject } from '@/api/hooks'
import { NameDialog } from '@/components/common/NameDialog'
import { Button } from '@/components/ui/button'
import { AppRail } from './AppRail'
import { LandingActionsContext } from './landing-actions'

export function LandingShell({ children }: { children: ReactNode }) {
  const [createOpen, setCreateOpen] = useState(false)
  const createProject = useCreateProject()

  return (
    <LandingActionsContext.Provider value={{ openCreate: () => setCreateOpen(true) }}>
      <div className="grid min-h-svh grid-cols-[3.5rem_minmax(0,1fr)] max-[599px]:grid-cols-1 max-[599px]:grid-rows-[auto_1fr]">
        <AppRail projectsPage>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            aria-label="New project"
            title="New project"
            onClick={() => setCreateOpen(true)}
          >
            <Plus aria-hidden />
          </Button>

        </AppRail>

        <main
          className="mx-auto flex w-full max-w-7xl min-w-0 flex-col px-[clamp(1rem,3vw,2rem)] pt-[clamp(1rem,3vw,2rem)] pb-8"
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
