import type { ReactNode } from 'react'
import type { RunStatus } from '@/api/types'
import { cn } from '@/lib/utils'

const tone: Record<RunStatus, string> = {
  succeeded: 'text-success',
  failed: 'text-destructive',
  cancelled: 'text-destructive',
  running: 'text-primary',
  pending: 'text-primary',
  skipped: 'text-muted-foreground',
}

export function StatusText({
  status,
  className,
  children,
}: {
  status: RunStatus
  className?: string
  children?: ReactNode
}) {
  return <span className={cn('font-semibold tabular-nums', tone[status], className)}>{children ?? status}</span>
}
