import { useEffect, useState } from 'react'
import { api } from './api/client'
import type { Health } from './api/types'
import { HealthBadge } from './components/HealthBadge'
import {
  ArrowUpRightIcon,
  CheckIcon,
  DatabaseIcon,
  GraphIcon,
  LayersIcon,
  PackageIcon,
  ServerIcon,
  SparkIcon,
} from './components/icons'

const NAV = [
  { label: 'Projects', icon: LayersIcon, badge: 'next' },
  { label: 'Pipelines', icon: GraphIcon, badge: 'next' },
  { label: 'Runs', icon: DatabaseIcon, badge: 'later' },
]

const CHECKLIST = [
  'FastAPI app with a health check and SPA fallback',
  'SQLite + SQLAlchemy session plumbing',
  'Alembic migration chain (empty initial revision)',
  'Vite + React + TypeScript app shell',
  'operad CLI: setup, dev, start, migrate, paths, doctor',
  'Native installers and a GitHub release workflow',
  'One-container Docker dev environment',
]

const NEXT = [
  {
    title: 'Projects',
    text: 'Create and open local projects. Each one gets a directory for files, runs, and artifacts.',
    icon: LayersIcon,
  },
  {
    title: 'Pipeline canvas',
    text: 'Add blocks, ports, and edges over the JSON graph that the API will store.',
    icon: GraphIcon,
  },
  {
    title: 'Execution',
    text: 'Walk a graph, run blocks, and write outputs back into the project folder.',
    icon: SparkIcon,
  },
]

export default function App() {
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

  const version = health?.version
  const databaseOk = health?.database === 'ok'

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

        <div className="nav-heading">Workspace</div>
        <nav className="nav" aria-label="Workspace sections">
          {NAV.map((item) => {
            const Icon = item.icon
            return (
              <div key={item.label} className="nav-item" aria-disabled="true">
                <Icon size={17} />
                <span>{item.label}</span>
                <span className="soon-badge">{item.badge}</span>
              </div>
            )
          })}
        </nav>

        <div className="sidebar-note">
          The interface is a scaffold. Domain screens land on top of this shell.
        </div>

        <div className="sidebar-footer">
          <HealthBadge health={health} offline={offline} />
          <a href="/api/docs" target="_blank" rel="noreferrer">
            API docs
          </a>
        </div>
      </aside>

      <main className="main">
        <header className="page-header">
          <p className="eyebrow">Scaffold{version ? ` · v${version}` : ''}</p>
          <h1>Operad Studio</h1>
          <p className="lede">
            A local, single-user studio for composable data pipelines. The
            foundation is wired up: API, database, migrations, frontend build,
            native installers, releases, and a Docker dev environment.
          </p>
        </header>

        <section className="status-grid" aria-label="Runtime status">
          <article className="status-card">
            <div className="status-card-head">
              <span className="status-icon">
                <ServerIcon />
              </span>
              <span className={`status-pill ${offline ? 'offline' : 'online'}`}>
                {offline ? 'offline' : 'online'}
              </span>
            </div>
            <h2>API server</h2>
            <p>
              FastAPI · {health?.env ?? 'waiting'}
              {health ? ` · v${health.version}` : ''}
            </p>
          </article>

          <article className="status-card">
            <div className="status-card-head">
              <span className="status-icon">
                <DatabaseIcon />
              </span>
              <span className={`status-pill ${databaseOk ? 'online' : 'offline'}`}>
                {databaseOk ? 'ready' : 'waiting'}
              </span>
            </div>
            <h2>Database</h2>
            <p>SQLite metadata · Alembic migrations</p>
          </article>

          <article className="status-card">
            <div className="status-card-head">
              <span className="status-icon">
                <LayersIcon />
              </span>
              <span className="status-pill online">ready</span>
            </div>
            <h2>Frontend</h2>
            <p>Vite · React · TypeScript</p>
          </article>

          <article className="status-card">
            <div className="status-card-head">
              <span className="status-icon">
                <PackageIcon />
              </span>
              <span className="status-pill online">ready</span>
            </div>
            <h2>Distribution</h2>
            <p>Native installer · wheel releases · Docker dev</p>
          </article>
        </section>

        <section className="panel">
          <div className="panel-heading">
            <div>
              <p className="eyebrow">Under the hood</p>
              <h2>What is wired up</h2>
            </div>
            <span className="badge">scaffold</span>
          </div>
          <ul className="checklist">
            {CHECKLIST.map((item) => (
              <li key={item}>
                <span className="check-icon">
                  <CheckIcon size={14} />
                </span>
                {item}
              </li>
            ))}
          </ul>
        </section>

        <section className="next" aria-label="Next milestones">
          <div className="next-heading">
            <p className="eyebrow">Next</p>
            <h2>Build on the shell</h2>
          </div>
          <div className="next-grid">
            {NEXT.map((item) => {
              const Icon = item.icon
              return (
                <article key={item.title} className="next-card">
                  <span className="status-icon">
                    <Icon />
                  </span>
                  <h3>{item.title}</h3>
                  <p>{item.text}</p>
                  <span className="next-arrow" aria-hidden="true">
                    <ArrowUpRightIcon size={15} />
                  </span>
                </article>
              )
            })}
          </div>
        </section>

        <footer className="page-footer">
          <span>
            Data lives in your platform app home. Run <code>operad paths</code> to
            see it.
          </span>
          <a href="/api/docs" target="_blank" rel="noreferrer">
            Open API docs
            <ArrowUpRightIcon size={14} />
          </a>
        </footer>
      </main>
    </div>
  )
}
