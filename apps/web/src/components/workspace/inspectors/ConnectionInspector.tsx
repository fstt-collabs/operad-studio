import type { Edge } from '@xyflow/react'
import { ArrowRight, Trash2, Workflow } from 'lucide-react'
import { DangerButton } from '@/components/common/DangerButton'
import { ScrollArea } from '@/components/ui/scroll-area'
import { InspectorSection } from '@/components/workspace/panels/InspectorSection'

export function ConnectionInspector({ edge, slot, onRemove }: {
  edge: Edge
  slot?: { position: number; count: number }
  onRemove: () => void
}) {
  const sourcePort = edge.sourceHandle?.replace(/^out:/, '') ?? '—'
  const targetPort = edge.targetHandle?.replace(/^in:/, '') ?? '—'
  return (
    <ScrollArea className="min-h-0 flex-1" viewportClassName="space-y-2 px-3 pt-2.5 pb-5">
      <section className="flex min-w-0 items-start gap-2">
        <span className="grid size-8 shrink-0 place-items-center rounded-lg border border-primary/20 bg-primary/10 text-primary">
          <Workflow aria-hidden size={17} />
        </span>
        <div className="min-w-0 flex-1">
          <h2 className="text-sm font-semibold tracking-tight break-words">Connection</h2>
          <p className="mt-0.5 flex flex-wrap items-center gap-1 text-xs text-muted-foreground">
            {slot ? (
              <span>Repeatable input · Slot {slot.position} of {slot.count}</span>
            ) : (
              <><span>Link ID:</span><span className="font-mono text-xs break-words">{edge.id}</span></>
            )}
          </p>
        </div>
      </section>
      <InspectorSection title="Endpoints" icon={ArrowRight}>
        <div className="flex flex-col gap-1.5 text-xs">
          <div className="flex min-w-0 items-center gap-1">
            <span className="w-10 shrink-0 text-muted-foreground">From</span>
            <span className="font-mono text-xs break-words">{edge.source}</span>
            <ArrowRight aria-hidden size={11} />
            <span className="font-medium text-primary">{sourcePort}</span>
          </div>
          <div className="flex min-w-0 items-center gap-1">
            <span className="w-10 shrink-0 text-muted-foreground">To</span>
            <span className="font-mono text-xs break-words">{edge.target}</span>
            <ArrowRight aria-hidden size={11} />
            <span className="font-medium text-primary">{targetPort}</span>
          </div>
        </div>
      </InspectorSection>
      <div className="mt-0.5 flex flex-wrap gap-1.5 border-t border-dashed border-border pt-2.5">
        <DangerButton size="sm" onClick={onRemove}>
          <Trash2 aria-hidden className="icon-align" />Remove link
        </DangerButton>
      </div>
    </ScrollArea>
  )
}
