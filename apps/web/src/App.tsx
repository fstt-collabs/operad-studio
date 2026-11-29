import { useRoute } from './router'
import { LandingShell } from './components/LandingShell'
import { ProjectWorkspace } from './components/workspace/ProjectWorkspace'
import { ProjectsView } from './views/ProjectsView'
import { buttonVariants } from './components/ui/button'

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
    <main className="ws-loading" id="main-content">
      <div>
        <h1>Page not found</h1>
        <a href="#/projects" className={buttonVariants({ variant: 'link', size: 'sm', className: 'px-0' })}>
          Back to projects
        </a>
      </div>
    </main>
  )
}
