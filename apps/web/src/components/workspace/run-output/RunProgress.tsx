import type { RunStatus } from '@/api/types'
import { cn } from '@/lib/utils'

type Tone = 'idle' | 'active' | 'success' | 'danger'

const toneClass: Record<Tone, string> = {
  idle: 'bg-muted-foreground/40',
  active: 'bg-primary',
  success: 'bg-success',
  danger: 'bg-destructive',
}

function toneFor(status: RunStatus | null | undefined): Tone {
  if (!status) return 'idle'
  if (status === 'succeeded') return 'success'
  if (status === 'failed' || status === 'cancelled') return 'danger'
  if (status === 'pending' || status === 'running') return 'active'
  return 'idle'
}

/**
 * A slim progress bar for a run: finished blocks over total.
 *
 * While the run is active but no block has finished, the bar pulses so it
 * reads as working rather than stuck at zero.
 */
export function RunProgress({ status, done, total, className }: {
  status: RunStatus | null | undefined
  done: number
  total: number
  className?: string
}) {
  const tone = toneFor(status)
  const active = status === 'pending' || status === 'running'
  const indeterminate = active && done === 0
  const pct = total > 0 ? Math.min(100, Math.round((done / total) * 100)) : 0
  return (
    <div
      className={cn(
        'h-1 w-full overflow-hidden rounded-full bg-muted',
        indeterminate && 'animate-pulse',
        className,
      )}
      role="progressbar"
      aria-valuemin={0}
      aria-valuemax={total}
      aria-valuenow={done}
      aria-label="Run progress"
    >
      <div
        className={cn('h-full rounded-full transition-[width] duration-300 ease-out', toneClass[tone], indeterminate && 'w-full opacity-60')}
        style={indeterminate ? undefined : { width: `${pct}%` }}
      />
    </div>
  )
}
