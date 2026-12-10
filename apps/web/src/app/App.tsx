import { useEffect, useLayoutEffect } from 'react'
import { useAppSettings } from '@/lib/preferences'
import { useRoute } from './router'
import { LandingShell } from '../components/layout/LandingShell'
import { ProjectsView } from '../components/projects/ProjectsView'
import { ProjectWorkspace } from '../components/workspace/ProjectWorkspace'
import { buttonVariants } from '../components/ui/button'

export default function App() {
  const route = useRoute()
  const theme = useAppSettings().data?.theme ?? 'system'

  useEffect(() => {
    // A file released outside a drop zone should not replace the workspace.
    function preventFileNavigation(event: DragEvent) {
      if (event.dataTransfer?.types.includes('Files')) event.preventDefault()
    }
    window.addEventListener('dragover', preventFileNavigation)
    window.addEventListener('drop', preventFileNavigation)
    return () => {
      window.removeEventListener('dragover', preventFileNavigation)
      window.removeEventListener('drop', preventFileNavigation)
    }
  }, [])

  useLayoutEffect(() => {
    const system = window.matchMedia('(prefers-color-scheme: dark)')
    const applyTheme = () => {
      document.documentElement.classList.toggle('dark', theme === 'system' ? system.matches : theme === 'dark')
    }
    applyTheme()
    if (theme !== 'system') return
    system.addEventListener('change', applyTheme)
    return () => system.removeEventListener('change', applyTheme)
  }, [theme])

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
