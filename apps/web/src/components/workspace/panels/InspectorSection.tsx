import { useState, type ReactNode } from 'react'
import { ChevronRight, type LucideIcon } from 'lucide-react'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { cn } from '@/lib/utils'

/** A compact, collapsible card used for every inspector and library section. */
export function InspectorSection({ title, icon: Icon, count, defaultOpen = true, open, onOpenChange, reveal = null, actions, roomy = false, contentClassName, children }: {
  title: string
  icon?: LucideIcon
  count?: number
  defaultOpen?: boolean
  /** Control the open state from the parent when sections must reset together. */
  open?: boolean
  onOpenChange?: (next: boolean) => void
  reveal?: object | null
  actions?: ReactNode
  roomy?: boolean
  contentClassName?: string
  children: ReactNode
}) {
  const [internalOpen, setInternalOpen] = useState(defaultOpen || reveal !== null)
  const [lastReveal, setLastReveal] = useState(reveal)
  if (lastReveal !== reveal) {
    setLastReveal(reveal)
    if (reveal) setInternalOpen(true)
  }
  const isOpen = open ?? internalOpen
  function change(next: boolean) {
    if (open === undefined) setInternalOpen(next)
    onOpenChange?.(next)
  }
  return (
    <Collapsible
      open={isOpen}
      onOpenChange={change}
      className="flex-none overflow-hidden rounded-lg border border-border bg-[color-mix(in_oklab,var(--card)_88%,var(--background))]"
    >
      <div className="flex min-h-[1.85rem] items-center justify-between gap-1 rounded-t-[calc(var(--radius-md)-1px)] transition-colors hover:bg-muted">
        <CollapsibleTrigger className={cn(
          'flex min-w-0 flex-1 items-center gap-1.5 px-2 py-1 text-left text-muted-foreground hover:text-foreground focus-visible:bg-muted focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset focus-visible:outline-none',
          roomy && 'min-h-9 gap-2 px-3 py-2 text-foreground',
        )}>
          <ChevronRight
            aria-hidden
            size={13}
            className={cn('flex-none transition-transform', isOpen && 'rotate-90')}
          />
          {Icon && <Icon aria-hidden size={13} className="flex-none text-primary/70" />}
          <span className={cn('truncate text-xs font-semibold', !roomy && 'tracking-wider uppercase')}>{title}</span>
          {count !== undefined && (
            <span className="ml-auto rounded-full bg-muted px-1.5 text-xs tracking-normal text-muted-foreground tabular-nums">
              {count}
            </span>
          )}
        </CollapsibleTrigger>
        {actions && <div className={cn('flex items-center gap-0.5 pr-1.5', roomy && 'pr-3')}>{actions}</div>}
      </div>
      <CollapsibleContent className={cn('border-t border-border px-2 py-1.5', roomy && 'p-3', contentClassName)}>{children}</CollapsibleContent>
    </Collapsible>
  )
}
