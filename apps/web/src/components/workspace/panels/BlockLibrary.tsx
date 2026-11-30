import { useState, type DragEvent } from 'react'
import { BrainCircuit, ChartNoAxesColumn, Cpu, Database, FileDown, GripVertical, Layers, Package, WandSparkles } from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import type { BlockDefinition } from '@/api/types'
import { EmptyState } from '@/components/common/EmptyState'
import { SearchInput } from '@/components/common/SearchInput'
import { Item, ItemContent, ItemDescription, ItemMedia, ItemTitle } from '@/components/ui/item'
import { ScrollArea } from '@/components/ui/scroll-area'
import { BlockGlyph } from '@/components/workspace/BlockGlyph'
import { groupBlocks } from '@/lib/blocks'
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
  Other: Layers,
}

export function BlockLibrary({ blocks, onAdd, onDragStart }: {
  blocks: BlockDefinition[]
  onAdd: (definition: BlockDefinition) => void
  onDragStart: (event: DragEvent<HTMLElement>, definition: BlockDefinition) => void
}) {
  const [query, setQuery] = useState('')
  const [openGroups, setOpenGroups] = useState<Record<string, boolean>>({})
  const [dragging, setDragging] = useState<string | null>(null)
  const matches = blocks.filter((block) =>
    `${block.name} ${block.id} ${block.description}`.toLowerCase().includes(query.trim().toLowerCase()),
  )
  const groups = groupBlocks(matches)
  const searching = query.trim().length > 0

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex flex-col gap-1.5 border-b border-border bg-card px-3 pt-2.5 pb-1.5">
        <SearchInput
          value={query}
          onChange={setQuery}
          placeholder="Search blocks…"
          ariaLabel="Search blocks"
        />
        <p className="text-xs text-muted-foreground">
          {matches.length} of {blocks.length} blocks
        </p>
      </div>
      <ScrollArea className="min-h-0 flex-1">
        <div className="flex flex-col gap-1.5 px-3 pt-1.5 pb-5">
          {matches.length === 0 && <EmptyState variant="inline" description="No matching blocks." />}
          {groups.map((group) => (
            <InspectorSection
              key={group.label}
              title={group.label}
              icon={groupIcons[group.label] ?? Layers}
              count={group.blocks.length}
              open={searching ? true : openGroups[group.label] ?? true}
              onOpenChange={(next) => setOpenGroups((current) => ({ ...current, [group.label]: next }))}
            >
              <ul className="flex list-none flex-col gap-0.5">
                {group.blocks.map((block) => (
                  <li key={block.id}>
                    <Item
                      render={<button type="button" />}
                      variant="outline"
                      size="xs"
                      draggable
                      className={`cursor-grab gap-2 rounded-md border-transparent bg-transparent px-1 py-1 text-left transition-colors select-none hover:border-border hover:bg-muted active:cursor-grabbing [&_[data-slot=item-description]]:font-mono [&_[data-slot=item-description]]:text-[.66rem] [&_[data-slot=item-media]]:translate-y-0 [&_[data-slot=item-media]]:self-center [&_[data-slot=item-title]]:text-sm [&_[data-slot=item-title]]:font-medium ${dragging === block.id ? 'opacity-45' : ''}`}
                      onDragStart={(event) => { setDragging(block.id); onDragStart(event, block) }}
                      onDragEnd={() => setDragging(null)}
                      onClick={() => onAdd(block)}
                      title={block.description || block.id}
                    >
                      <ItemMedia variant="icon" className="size-[22px] rounded-md bg-muted/70 text-muted-foreground group-hover/item:bg-primary/10 group-hover/item:text-primary">
                        <BlockGlyph blockId={block.id} size={14} className="size-3.5" />
                      </ItemMedia>
                      <ItemContent>
                        <ItemTitle>{block.name}</ItemTitle>
                        <ItemDescription>{block.id}</ItemDescription>
                      </ItemContent>
                      <ItemMedia className="h-[22px] w-3.5 justify-center border-l border-border opacity-45 transition-[opacity,color] group-hover/item:text-primary group-hover/item:opacity-100">
                        <GripVertical aria-hidden size={12} />
                      </ItemMedia>
                    </Item>
                  </li>
                ))}
              </ul>
            </InspectorSection>
          ))}
        </div>
      </ScrollArea>
    </div>
  )
}
