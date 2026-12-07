import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

const tones = {
  muted: 'bg-muted text-muted-foreground',
  error: 'bg-destructive/10 text-destructive',
  warning: 'bg-warning/10 text-warning',
} as const

export function CountPill({
  tone = 'muted',
  className,
  title,
  children,
}: {
  tone?: keyof typeof tones
  className?: string
  title?: string
  children: ReactNode
}) {
  return (
    <span
      title={title}
      className={cn(
        'inline-flex shrink-0 items-center gap-1 rounded-full px-1.5 py-0.5 text-xs leading-3 tabular-nums',
        tones[tone],
        className,
      )}
    >
      {children}
    </span>
  )
}
