import type { Health } from '../api/types'

type Props = {
  health: Health | null
  offline: boolean
}

export function HealthBadge({ health, offline }: Props) {
  return (
    <a
      className={`health ${offline ? 'health-offline' : ''}`}
      href="/api/docs"
      target="_blank"
      rel="noreferrer"
      title="Open the API documentation"
    >
      <span className="health-dot" aria-hidden="true" />
      <span>
        {offline || !health ? 'API offline' : `v${health.version} · ${health.env}`}
      </span>
    </a>
  )
}
