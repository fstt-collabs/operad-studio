import { useEffect, useState, type ReactNode } from 'react'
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

  const activeSection =
    currentRoute.name === 'projects' || currentRoute.name === 'project-detail'
      ? 'projects'
      : currentRoute.name === 'pipeline-editor'
        ? 'pipelines'
        : currentRoute.name === 'runs' || currentRoute.name === 'run-detail'
          ? 'runs'
          : null

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <svg className="brand-mark" viewBox="0 0 64 64" aria-hidden="true">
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
            <strong>Operad Studio</strong>
            <span>local data pipelines</span>
          </div>
        </div>

        <span className="nav-heading">Studio</span>
        <nav className="nav" aria-label="Main Navigation">
          <a
            href="#/projects"
            className={`nav-item ${activeSection === 'projects' ? 'nav-item-active' : ''}`}
            aria-current={activeSection === 'projects' ? 'page' : undefined}
          >
            <LayersIcon />
            <span>Projects</span>
          </a>
          <span
            className={`nav-item ${activeSection === 'pipelines' ? 'nav-item-active' : ''}`}
            aria-disabled="true"
          >
            <GraphIcon />
            <span>Pipelines</span>
            <span className="soon-badge">project</span>
          </span>
          <span
            className={`nav-item ${activeSection === 'runs' ? 'nav-item-active' : ''}`}
            aria-disabled="true"
          >
            <DatabaseIcon />
            <span>Runs</span>
            <span className="soon-badge">project</span>
          </span>
        </nav>

        <div className="sidebar-note">
          Operad Studio stores all data, definitions, and artifacts on this machine.
        </div>

        <div className="sidebar-footer">
          <HealthBadge health={health} offline={offline} />
          <a href="/api/docs" target="_blank" rel="noreferrer">
            API docs
          </a>
        </div>
      </aside>

      <main className="main" id="main-content">
        {children}
      </main>
    </div>
  )
}
