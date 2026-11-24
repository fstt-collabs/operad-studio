import { useRoute } from './router'
import { AppShell } from './components/AppShell'
import { ProjectsView } from './views/ProjectsView'
import { ProjectDetailView } from './views/ProjectDetailView'
import { PlaceholderView } from './views/PlaceholderView'

export default function App() {
  const route = useRoute()

  let content = null
  switch (route.name) {
    case 'projects':
      content = <ProjectsView />
      break
    case 'project-detail':
      content = <ProjectDetailView projectId={route.projectId} />
      break
    case 'pipeline-editor':
      content = (
        <PlaceholderView
          title="Pipeline Canvas"
          description={`Editing pipeline ${route.pipelineId} in project ${route.projectId}`}
          backHref={`#/projects/${route.projectId}`}
        />
      )
      break
    case 'runs':
      content = (
        <PlaceholderView
          title="Run History"
          description={`Viewing runs for project ${route.projectId}`}
          backHref={`#/projects/${route.projectId}`}
        />
      )
      break
    case 'run-detail':
      content = (
        <PlaceholderView
          title="Run Detail"
          description={`Viewing run ${route.runId} in project ${route.projectId}`}
          backHref={`#/projects/${route.projectId}`}
        />
      )
      break
    case 'not-found':
    default:
      content = (
        <PlaceholderView
          title="Page Not Found"
          description="The requested page or route does not exist."
          backHref="#/projects"
        />
      )
      break
  }

  return <AppShell currentRoute={route}>{content}</AppShell>
}
