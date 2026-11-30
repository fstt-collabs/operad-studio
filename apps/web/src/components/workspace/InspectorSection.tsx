import { useState, type ReactNode } from 'react'
import { ChevronRight, type LucideIcon } from 'lucide-react'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'

/** A compact, collapsible card used for every inspector and library section. */
export function InspectorSection({ title, icon: Icon, count, defaultOpen = true, open, onOpenChange, actions, children }: {
  title: string
  icon?: LucideIcon
  count?: number
  defaultOpen?: boolean
  /** Control the open state from the parent when sections must reset together. */
  open?: boolean
  onOpenChange?: (next: boolean) => void
  actions?: ReactNode
  children: ReactNode
}) {
  const [internalOpen, setInternalOpen] = useState(defaultOpen)
  const isOpen = open ?? internalOpen
  function change(next: boolean) {
    if (open === undefined) setInternalOpen(next)
    onOpenChange?.(next)
  }
  return (
    <Collapsible open={isOpen} onOpenChange={change} className={isOpen ? 'ws-insp-section is-open' : 'ws-insp-section'}>
      <div className="ws-insp-section-head">
        <CollapsibleTrigger className="ws-insp-section-trigger">
          <ChevronRight aria-hidden size={13} className="ws-insp-chevron" />
          {Icon && <Icon aria-hidden size={13} className="ws-insp-section-icon" />}
          <span className="ws-insp-section-title">{title}</span>
          {count !== undefined && <span className="ws-insp-section-count">{count}</span>}
        </CollapsibleTrigger>
        {actions && <div className="ws-insp-section-actions">{actions}</div>}
      </div>
      <CollapsibleContent className="ws-insp-section-body">{children}</CollapsibleContent>
    </Collapsible>
  )
}
