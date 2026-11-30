import { useState, type DragEvent } from 'react'
import {
  BrainCircuit,
  ChartNoAxesColumn,
  Cpu,
  Database,
  FileDown,
  Layers,
  Package,
  Search,
  WandSparkles,
  X,
} from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Item, ItemContent, ItemDescription, ItemMedia, ItemTitle } from '@/components/ui/item'
import { BlockGlyph } from './BlockGlyph'
import { InspectorSection } from './InspectorSection'
import type { BlockDefinition } from '../../api/types'
import { groupBlocks } from '../../lib/blocks'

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
    <div className="ws-right-scroll ws-library">
      <div className="ws-library-search">
        <Search aria-hidden size={14} />
        <Input type="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search blocks…" aria-label="Search blocks" />
        {query && (
          <Button size="icon-xs" variant="ghost" onClick={() => setQuery('')} aria-label="Clear search" title="Clear search">
            <X />
          </Button>
        )}
      </div>
      <p className="ws-meta ws-library-count">{matches.length} of {blocks.length} blocks</p>
      {matches.length === 0 && <p className="ws-empty">No matching blocks.</p>}
      {groups.map((group) => (
        <InspectorSection
          key={group.label}
          title={group.label}
          icon={groupIcons[group.label] ?? Layers}
          count={group.blocks.length}
          open={searching ? true : openGroups[group.label] ?? true}
          onOpenChange={(next) => setOpenGroups((current) => ({ ...current, [group.label]: next }))}
        >
          <ul className="ws-library-list">
            {group.blocks.map((block) => (
              <li key={block.id}>
                <Item
                  render={<button type="button" />}
                  variant="outline"
                  size="xs"
                  draggable
                  className={dragging === block.id ? 'ws-block-option is-dragging' : 'ws-block-option'}
                  onDragStart={(event) => { setDragging(block.id); onDragStart(event, block) }}
                  onDragEnd={() => setDragging(null)}
                  onClick={() => onAdd(block)}
                  title={block.description || block.id}
                >
                  <ItemMedia variant="icon" className="ws-block-icon">
                    <BlockGlyph blockId={block.id} size={14} className="size-3.5" />
                  </ItemMedia>
                  <ItemContent>
                    <ItemTitle>{block.name}</ItemTitle>
                    <ItemDescription>{block.id}</ItemDescription>
                  </ItemContent>
                  <ItemMedia className="ws-block-handle"><DragGrip /></ItemMedia>
                </Item>
              </li>
            ))}
          </ul>
        </InspectorSection>
      ))}
    </div>
  )
}

function DragGrip() {
  return (
    <svg className="ws-block-grip" width="10" height="16" viewBox="0 0 10 16" fill="currentColor" aria-hidden focusable="false">
      <circle cx="2" cy="3" r="1.25" />
      <circle cx="8" cy="3" r="1.25" />
      <circle cx="2" cy="8" r="1.25" />
      <circle cx="8" cy="8" r="1.25" />
      <circle cx="2" cy="13" r="1.25" />
      <circle cx="8" cy="13" r="1.25" />
    </svg>
  )
}
