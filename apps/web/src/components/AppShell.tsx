import { useState, type ReactNode } from 'react'
import { BookOpen } from 'lucide-react'
import { buttonVariants } from '@/components/ui/button'
import type { Route } from '../router'
import { useHealth } from '../hooks/useHealth'
import { BrandMark } from './BrandMark'
import { HealthBadge } from './HealthBadge'
import { DatabaseIcon, GraphIcon, LayersIcon } from './icons'

type AppShellProps = {
  currentRoute: Route
  children: ReactNode
}

export function AppShell({ currentRoute, children }: AppShellProps) {
  const { health, offline } = useHealth()
  const [sidebarCollapsed, setSidebarCollapsed] = useState(() => localStorage.getItem('operad.editorSidebarCollapsed') === 'true')
  const inEditor = currentRoute.name === 'pipeline-editor'
  const collapsed = inEditor && sidebarCollapsed
  const [width, setWidth] = useState(() => Math.max(240, Math.min(400, Number(localStorage.getItem('operad.sidebarWidth')) || 260)))

  function resizeSidebar(next: number) {
    const narrow = next < 180
    const expandedWidth = Math.max(240, Math.min(400, next))
    setSidebarCollapsed(narrow)
    localStorage.setItem('operad.editorSidebarCollapsed', String(narrow))
    if (!narrow) {
      setWidth(expandedWidth)
      localStorage.setItem('operad.sidebarWidth', String(expandedWidth))
    }
  }

  const projectUrl = 'projectId' in currentRoute ? '#/projects/' + encodeURIComponent(currentRoute.projectId) : null
  const activeSection =
    currentRoute.name === 'projects' || currentRoute.name === 'project-detail'
      ? 'projects'
      : currentRoute.name === 'pipeline-editor'
        ? 'pipelines'
        : currentRoute.name === 'runs' || currentRoute.name === 'run-detail'
          ? 'runs'
          : null

  return (
    <div className="studio-shell" data-sidebar-collapsed={collapsed || undefined} style={inEditor ? { '--editor-sidebar-width': width + 'px' } as React.CSSProperties : undefined}>
      <aside className="studio-sidebar">
        {inEditor && <div className="sidebar-divider" role="separator" aria-label="Resize sidebar" aria-orientation="vertical" aria-valuemin={60} aria-valuemax={400} aria-valuenow={collapsed ? 60 : width} tabIndex={0}
          onPointerDown={event => {
            if (event.button !== 0) return
            event.currentTarget.setPointerCapture(event.pointerId)
            event.preventDefault()
          }}
          onPointerMove={event => {
            if (event.currentTarget.hasPointerCapture(event.pointerId)) resizeSidebar(event.clientX)
          }}
          onKeyDown={event => {
            if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return
            event.preventDefault()
            if (event.key === 'Home') resizeSidebar(60)
            else if (event.key === 'End') resizeSidebar(400)
            else if (event.key === 'ArrowRight') resizeSidebar(collapsed ? 240 : width + 20)
            else resizeSidebar(width <= 240 || collapsed ? 60 : width - 20)
          }}
        />}
        <div className="studio-brand px-1 py-1 text-primary">
          <BrandMark className="size-10 shrink-0" />
          <div className="sidebar-label">
            <strong className="block text-foreground">Operad Studio</strong>
            <span className="block text-xs text-muted-foreground">local data pipelines</span>
          </div>
        </div>
        <nav id="studio-navigation" className="flex flex-wrap gap-1 min-[901px]:flex-col" aria-label="Main Navigation">
          <a
            href="#/projects"
            className={buttonVariants({
              variant: activeSection === 'projects' ? 'secondary' : 'ghost',
              className: 'justify-start',
            })}
            aria-current={activeSection === 'projects' ? 'page' : undefined}
            aria-label="Projects"
            title={collapsed ? 'Projects' : undefined}
          >
            <LayersIcon />
            <span className="sidebar-label">Projects</span>
          </a>
          {projectUrl && <>
            <a className={buttonVariants({ variant: activeSection === 'pipelines' ? 'secondary' : 'ghost', className: 'justify-start' })} href={projectUrl} aria-label="Pipelines" title={collapsed ? 'Pipelines' : undefined}><GraphIcon /><span className="sidebar-label">Pipelines</span></a>
            <a className={buttonVariants({ variant: activeSection === 'runs' ? 'secondary' : 'ghost', className: 'justify-start' })} href={projectUrl + '/runs'} aria-label="Runs" title={collapsed ? 'Runs' : undefined}><DatabaseIcon /><span className="sidebar-label">Runs</span></a>
          </>}
        </nav>

        <div className="studio-footer">
          <span className="sidebar-label"><HealthBadge health={health} offline={offline} /></span>
          <a
            href="/api/docs"
            target="_blank"
            rel="noreferrer"
            aria-label="API docs"
            title={collapsed ? 'API docs' : undefined}
            className={buttonVariants({ variant: 'link', size: 'sm', className: 'px-0' })}
          >
            <BookOpen className="sidebar-rail-icon" />
            <span className="sidebar-label">API docs</span>
          </a>
        </div>
      </aside>

      <main className={currentRoute.name === 'pipeline-editor' ? 'studio-editor-main' : 'studio-main'} id="main-content">
        {children}
      </main>
    </div>
  )
}
