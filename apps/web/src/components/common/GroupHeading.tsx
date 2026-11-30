import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

export function GroupHeading({
  children,
  count,
  className,
}: {
  children: ReactNode
  count?: number
  className?: string
}) {
  return (
    <h3
      className={cn(
        'my-2 flex items-center gap-1.5 text-xs font-semibold tracking-wider text-muted-foreground uppercase',
        className,
      )}
    >
      {children}
      {count !== undefined && (
        <span className="rounded-full bg-muted px-1.5 tabular-nums tracking-normal">{count}</span>
      )}
    </h3>
  )
}
