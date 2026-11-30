import type { ReactNode } from 'react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

type PanelRevealProps = {
  side: 'bottom' | 'right'
  onClick: () => void
  label: string
  children: ReactNode
}

/** The small tab that reopens a hidden panel. */
export function PanelReveal({ side, onClick, label, children }: PanelRevealProps) {
  return (
    <Button
      size="icon-sm"
      variant="outline"
      onClick={onClick}
      aria-label={label}
      title={label}
      className={cn(
        'absolute z-[6] bg-card text-muted-foreground hover:bg-muted hover:text-foreground',
        side === 'bottom'
          ? 'bottom-0 left-1/2 h-4 w-11 -translate-x-1/2 rounded-t-md border-b-0'
          : 'top-1/2 right-0 h-11 w-7 -translate-y-1/2 rounded-l-md border-r-0',
      )}
    >
      {children}
    </Button>
  )
}
