import { useEffect, useState, type ReactNode } from 'react'
import { buttonVariants } from '@/components/ui/button'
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
    <div className="studio-shell">
      <aside className="studio-sidebar">
        <div className="flex items-center gap-3 px-1 py-1 text-primary">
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
          <div>
            <strong className="block text-foreground">Operad Studio</strong>
            <span className="block text-xs text-muted-foreground">local data pipelines</span>
          </div>
        </div>

        <nav className="flex flex-wrap gap-1 min-[901px]:flex-col" aria-label="Main Navigation">
          <a
            href="#/projects"
            className={buttonVariants({
              variant: activeSection === 'projects' ? 'secondary' : 'ghost',
              className: 'justify-start',
            })}
            aria-current={activeSection === 'projects' ? 'page' : undefined}
          >
            <LayersIcon />
            Projects
          </a>
          {projectUrl && <>
            <a className={buttonVariants({ variant: activeSection === 'pipelines' ? 'secondary' : 'ghost', className: 'justify-start' })} href={projectUrl}><GraphIcon />Pipelines</a>
            <a className={buttonVariants({ variant: activeSection === 'runs' ? 'secondary' : 'ghost', className: 'justify-start' })} href={projectUrl + '/runs'}><DatabaseIcon />Runs</a>
          </>}
        </nav>

        <div className="studio-footer">
          <HealthBadge health={health} offline={offline} />
          <a
            href="/api/docs"
            target="_blank"
            rel="noreferrer"
            className={buttonVariants({ variant: 'link', size: 'sm', className: 'px-0' })}
          >
            API docs
          </a>
        </div>
      </aside>

      <main className={currentRoute.name === 'pipeline-editor' ? 'studio-editor-main' : 'studio-main'} id="main-content">
        {children}
      </main>
    </div>
  )
}
