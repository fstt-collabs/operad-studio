import { memo, useState, type DragEvent } from 'react'
import { BrainCircuit, ChartNoAxesColumn, Cpu, Database, FileDown, FlaskConical, GripVertical, Layers, Package, WandSparkles } from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import type { BlockDefinition } from '@/api/types'
import { EmptyState } from '@/components/common/EmptyState'
import { SearchInput } from '@/components/common/SearchInput'
import { Item } from '@/components/ui/item'
import { ScrollArea } from '@/components/ui/scroll-area'
import { groupBlocks } from '@/lib/blocks'
import { cn } from '@/lib/utils'
import { BlockIdentity } from './BlockIdentity'
import { InspectorSection } from './InspectorSection'

const groupIcons: Record<string, LucideIcon> = {
  'Data input': Database,
  'Prepare & transform': WandSparkles,
  Train: BrainCircuit,
  Inference: Cpu,
  Evaluation: ChartNoAxesColumn,
  Visualization: ChartNoAxesColumn,
  'Deep learning': Cpu,
  Artifacts: Package,
  Export: FileDown,
  Test: FlaskConical,
  Other: Layers,
}

export const BlockLibrary = memo(function BlockLibrary({ blocks, onAdd, onDragStart }: {
  blocks: BlockDefinition[]
  onAdd: (definition: BlockDefinition) => void
  onDragStart: (event: DragEvent<HTMLElement>, definition: BlockDefinition) => void
}) {
  const [query, setQuery] = useState('')
  const [openGroups, setOpenGroups] = useState<Record<string, boolean>>({})
  const [dragging, setDragging] = useState<string | null>(null)
  const search = query.trim().toLowerCase()
  const matches = blocks.filter((block) =>
    `${block.name} ${block.id} ${block.description}`.toLowerCase().includes(search),
  )
  const groups = groupBlocks(matches)
  const searching = search.length > 0

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex flex-col gap-2 border-b border-border p-3">
        <SearchInput
          value={query}
          onChange={setQuery}
          placeholder="Search blocks…"
          ariaLabel="Search blocks"
        />
        <p className="text-xs text-muted-foreground">
          {searching ? `${matches.length} of ${blocks.length} blocks` : `${blocks.length} blocks`}
        </p>
      </div>
      <ScrollArea className="min-h-0 flex-1" viewportClassName="space-y-3 p-3">
        {matches.length === 0 && <EmptyState variant="inline" description={searching ? 'No matching blocks.' : 'No blocks available.'} />}
        {groups.map((group) => (
          <InspectorSection
            key={`${search}:${group.label}`}
            title={group.label}
            icon={groupIcons[group.label] ?? Layers}
            count={group.blocks.length}
            roomy
            contentClassName="p-1"
            open={searching ? undefined : openGroups[group.label] ?? true}
            onOpenChange={searching ? undefined : (next) => setOpenGroups((current) => ({ ...current, [group.label]: next }))}
          >
            <ul className="flex list-none flex-col gap-0.5">
              {group.blocks.map((block) => (
                <li key={block.id}>
                  <Item
                    render={<button type="button" />}
                    size="xs"
                    draggable
                    className={cn(
                      'cursor-grab flex-nowrap px-2 text-left select-none hover:bg-muted focus-visible:bg-muted active:cursor-grabbing',
                      dragging === block.id && 'opacity-45',
                    )}
                    onDragStart={(event) => { setDragging(block.id); onDragStart(event, block) }}
                    onDragEnd={() => setDragging(null)}
                    onClick={() => onAdd(block)}
                    title={block.description || block.id}
                  >
                    <BlockIdentity definition={block} />
                    <GripVertical aria-hidden size={15} className="shrink-0 text-muted-foreground/60 group-hover/item:text-foreground" />
                  </Item>
                </li>
              ))}
            </ul>
          </InspectorSection>
        ))}
      </ScrollArea>
    </div>
  )
})
