import { Badge } from '@/components/ui/badge'
import type { Health } from '../api/types'

type Props = {
  health: Health | null
  offline: boolean
}

export function HealthBadge({ health, offline }: Props) {
  return (
    <Badge
      render={
        <a href="/api/docs" target="_blank" rel="noreferrer" title="Open the API documentation" />
      }
      variant="outline"
      className="text-muted-foreground"
    >
      <span
        className={`size-2 rounded-full ${offline ? 'bg-destructive' : health ? 'bg-success' : 'bg-muted-foreground'}`}
        aria-hidden="true"
      />
      {offline ? 'API offline' : health ? `v${health.version} · ${health.env}` : 'Checking API'}
    </Badge>
  )
}
