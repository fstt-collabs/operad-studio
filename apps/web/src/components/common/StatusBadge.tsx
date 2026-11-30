import type { RunStatus } from '@/api/types'
import { Badge } from '@/components/ui/badge'
import { runStatusVariant } from '@/lib/run'
import { cn } from '@/lib/utils'

export function StatusBadge({ status, className }: { status: RunStatus; className?: string }) {
  return (
    <Badge variant={runStatusVariant(status)} className={cn('capitalize', className)}>
      {status}
    </Badge>
  )
}
