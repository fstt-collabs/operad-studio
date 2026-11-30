import type { ReactNode } from 'react'
import { ArrowLeft, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

type PanelHeaderProps = {
  title: string
  back?: { onClick: () => void; label: string }
  action?: ReactNode
  onClose?: () => void
  closeLabel?: string
  className?: string
}

export function PanelHeader({ title, back, action, onClose, closeLabel = 'Close panel', className }: PanelHeaderProps) {
  return (
    <div className={cn('flex min-h-9 items-center justify-between gap-2 border-b border-border px-2 py-1', className)}>
      <div className="flex min-w-0 items-center gap-1">
        {back && (
          <Button size="icon-xs" variant="ghost" onClick={back.onClick} aria-label={back.label} title={back.label}>
            <ArrowLeft />
          </Button>
        )}
        <span className="truncate text-sm font-semibold text-muted-foreground">{title}</span>
      </div>
      <div className="flex items-center gap-1">
        {action}
        {onClose && (
          <Button size="icon-xs" variant="ghost" onClick={onClose} aria-label={closeLabel} title={closeLabel}>
            <X />
          </Button>
        )}
      </div>
    </div>
  )
}
