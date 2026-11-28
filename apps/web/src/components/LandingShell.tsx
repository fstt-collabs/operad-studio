import type { ReactNode } from 'react'
import { BookOpen } from 'lucide-react'
import { buttonVariants } from '@/components/ui/button'
import { useHealth } from '../hooks/useHealth'
import { BrandMark } from './BrandMark'
import { HealthBadge } from './HealthBadge'
import { ThemeToggle } from './ThemeToggle'

export function LandingShell({ children }: { children: ReactNode }) {
  const { health, offline } = useHealth()

  return (
    <div className="landing-shell">
      <div className="landing-ambient" aria-hidden="true" />

      <header className="landing-header">
        <div className="landing-header-inner">
          <a href="#/projects" className="landing-brand" aria-label="Operad Studio home">
            <span className="landing-brand__mark">
              <BrandMark size={22} />
            </span>
            <span className="landing-brand__name">
              <strong>Operad Studio</strong>
              <span>local data pipelines</span>
            </span>
          </a>

          <div className="landing-header-actions">
            <span className="hidden md:inline-flex">
              <HealthBadge health={health} offline={offline} />
            </span>
            <a
              href="/api/docs"
              target="_blank"
              rel="noreferrer"
              title="API documentation"
              aria-label="API documentation"
              className={buttonVariants({ variant: 'ghost', size: 'sm' })}
            >
              <BookOpen aria-hidden className="size-3.5" />
              <span className="hidden sm:inline">API docs</span>
            </a>
            <ThemeToggle />
          </div>
        </div>
      </header>

      <main className="landing-main" id="main-content">
        {children}
      </main>
    </div>
  )
}
