import { useRoute } from './router'
import { LandingShell } from '../components/layout/LandingShell'
import { ProjectsView } from '../components/projects/ProjectsView'
import { ProjectWorkspace } from '../components/workspace/ProjectWorkspace'
import { buttonVariants } from '../components/ui/button'

export default function App() {
  const route = useRoute()

  if (route.name === 'projects') {
    return <LandingShell><ProjectsView /></LandingShell>
  }

  if (route.name === 'workspace') {
    return (
      <ProjectWorkspace
        projectId={route.projectId}
        pipelineId={route.pipelineId}
        runId={route.runId}
        bottomTab={route.bottomTab}
      />
    )
  }

  return (
    <main className="grid h-dvh place-items-center text-sm text-muted-foreground" id="main-content">
      <div className="flex flex-col items-center gap-2">
        <h1 className="text-lg font-semibold text-foreground">Page not found</h1>
        <a href="#/projects" className={buttonVariants({ variant: 'link', size: 'sm', className: 'px-0' })}>
          Back to projects
        </a>
      </div>
    </main>
  )
}
