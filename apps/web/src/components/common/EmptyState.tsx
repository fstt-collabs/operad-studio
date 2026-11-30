import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

type EmptyStateProps = {
  variant?: 'panel' | 'canvas' | 'inline'
  icon?: ReactNode
  title?: ReactNode
  description?: ReactNode
  action?: ReactNode
  tone?: 'muted' | 'success'
  align?: 'center' | 'start'
  className?: string
}

export function EmptyState({
  variant = 'panel',
  icon,
  title,
  description,
  action,
  tone = 'muted',
  align = 'center',
  className,
}: EmptyStateProps) {
  if (variant === 'inline') {
    return (
      <p
        className={cn(
          'flex items-center gap-2 text-sm',
          align === 'center' ? 'justify-center py-4 text-center' : 'justify-start',
          tone === 'success' ? 'text-success' : 'text-muted-foreground',
          className,
        )}
      >
        {icon}
        {description}
      </p>
    )
  }

  if (variant === 'canvas') {
    return (
      <div
        className={cn(
          'absolute top-[45%] left-1/2 flex max-w-sm -translate-x-1/2 -translate-y-1/2 flex-col items-center gap-3 rounded-xl border border-dashed border-border bg-card/95 p-5 text-center text-sm text-muted-foreground',
          className,
        )}
      >
        {icon}
        {title && <h2 className="text-base font-semibold text-foreground">{title}</h2>}
        {description && <p className="max-w-xs leading-relaxed">{description}</p>}
        {action && <div className="mt-1 flex flex-wrap justify-center gap-2">{action}</div>}
      </div>
    )
  }

  return (
    <div className={cn('surface flex flex-col items-center gap-3 p-8 text-center', className)}>
      {icon && <span className="grid size-12 place-items-center rounded-full bg-muted text-muted-foreground">{icon}</span>}
      {title && <p className="text-sm font-semibold text-foreground">{title}</p>}
      {description && <p className="max-w-[42ch] text-sm text-muted-foreground">{description}</p>}
      {action}
    </div>
  )
}
