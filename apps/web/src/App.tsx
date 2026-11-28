import { useRoute } from './router'
import { AppShell } from './components/AppShell'
import { LandingShell } from './components/LandingShell'
import { ProjectsView } from './views/ProjectsView'
import { ProjectDetailView } from './views/ProjectDetailView'
import { PipelineEditorView } from './views/PipelineEditorView'
import { RunDetailView, RunHistoryView } from './views/RunViews'
import { PlaceholderView } from './views/PlaceholderView'

export default function App() {
  const route = useRoute()

  let content = null
  switch (route.name) {
    case 'projects':
      content = <ProjectsView />
      break
    case 'project-detail':
      content = <ProjectDetailView projectId={route.projectId} section={route.section} />
      break
    case 'pipeline-editor':
      content = <PipelineEditorView projectId={route.projectId} pipelineId={route.pipelineId} runId={route.runId} />
      break
    case 'runs':
      content = <RunHistoryView projectId={route.projectId} />
      break
    case 'run-detail':
      content = <RunDetailView projectId={route.projectId} runId={route.runId} />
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

  if (route.name === 'projects') return <LandingShell>{content}</LandingShell>
  return <AppShell currentRoute={route}>{content}</AppShell>
}
