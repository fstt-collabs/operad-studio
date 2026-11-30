import { Badge } from '@/components/ui/badge'
import type { Health } from '../../api/types'

type Props = {
  health: Health | null
  offline: boolean
  compact?: boolean
}

export function HealthBadge({ health, offline, compact = false }: Props) {
  const label = offline
    ? (compact ? 'offline' : 'API offline')
    : health
      ? (compact ? health.version : `v${health.version} ${health.env}`)
      : '…'
  return (
    <Badge
      render={
        <a href="/api/docs" target="_blank" rel="noreferrer" title={offline ? 'API is offline' : 'Open the API documentation'} />
      }
      variant="outline"
      className={offline ? 'text-destructive' : 'text-muted-foreground'}
    >
      {label}
    </Badge>
  )
}
