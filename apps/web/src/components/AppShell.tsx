import { useEffect, useState, type ReactNode } from 'react'
import { BookOpen, PanelLeftClose, PanelLeftOpen } from 'lucide-react'
import { Button, buttonVariants } from '@/components/ui/button'
import type { Route } from '../router'
import { api } from '../api/client'
import type { Health } from '../api/types'
import { HealthBadge } from './HealthBadge'
import { DatabaseIcon, GraphIcon, LayersIcon } from './icons'

type AppShellProps = {
  currentRoute: Route
  children: ReactNode
}

export function AppShell({ currentRoute, children }: AppShellProps) {
  const [health, setHealth] = useState<Health | null>(null)
  const [offline, setOffline] = useState(false)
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

  function toggleSidebar() {
    setSidebarCollapsed(!sidebarCollapsed)
    localStorage.setItem('operad.editorSidebarCollapsed', String(!sidebarCollapsed))
  }

  useEffect(() => {
    let cancelled = false

    async function check() {
      try {
        const next = await api.health()
        if (!cancelled) {
          setHealth(next)
          setOffline(false)
        }
      } catch {
        if (!cancelled) setOffline(true)
      }
    }

    void check()
    const interval = window.setInterval(() => void check(), 30_000)
    return () => {
      cancelled = true
      window.clearInterval(interval)
    }
  }, [])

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
          <svg className="size-10 shrink-0" viewBox="0 0 64 64" aria-hidden="true">
            <rect width="64" height="64" rx="16" fill="currentColor" opacity="0.12" />
            <path
              d="M18 24h14M18 40h14M46 24H32M46 40H32M32 24v16"
              stroke="currentColor"
              strokeWidth="4"
              strokeLinecap="round"
            />
            <circle cx="18" cy="24" r="5" fill="currentColor" />
            <circle cx="18" cy="40" r="5" fill="currentColor" />
            <circle cx="46" cy="24" r="5" fill="currentColor" opacity="0.6" />
            <circle cx="46" cy="40" r="5" fill="currentColor" opacity="0.6" />
          </svg>
          <div className="sidebar-label">
            <strong className="block text-foreground">Operad Studio</strong>
            <span className="block text-xs text-muted-foreground">local data pipelines</span>
          </div>
          {inEditor && (
            <Button className="sidebar-toggle shrink-0" variant="ghost" size="icon-sm" aria-controls="studio-navigation" aria-expanded={!collapsed} title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'} aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'} onClick={toggleSidebar}>
              {collapsed ? <PanelLeftOpen /> : <PanelLeftClose />}
            </Button>
          )}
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
