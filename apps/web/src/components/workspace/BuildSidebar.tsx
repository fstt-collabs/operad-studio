import { useEffect, useState, type DragEvent } from 'react'
import type { Edge } from '@xyflow/react'
import { ArrowLeft, ArrowRight, ChevronRight, Copy, Search, Trash2, X } from 'lucide-react'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { Item, ItemContent, ItemDescription, ItemMedia, ItemTitle } from '@/components/ui/item'
import { BlockGlyph } from './BlockGlyph'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { ConfigForm } from './block-forms/ConfigForm'
import type { ArtifactInfo, BlockDefinition, DataFileInfo } from '../../api/types'
import { formatType, groupBlocks } from '../../lib/blocks'
import type { CanvasNode } from '../../lib/graph'
import type { CanvasSelection } from './types'

export function BuildSidebar({ blocks, dataFiles, artifacts, selection, selectedNode, selectedEdge, onAddBlock, onUpdateConfig, onRemove, onDuplicate, onBack, onClose }: {
  blocks: BlockDefinition[]
  dataFiles: DataFileInfo[]
  artifacts: ArtifactInfo[]
  selection: CanvasSelection
  selectedNode: CanvasNode | null
  selectedEdge: Edge | null
  onAddBlock: (definition: BlockDefinition) => void
  onUpdateConfig: (nodeId: string, key: string, value: unknown) => void
  onRemove: () => void
  onDuplicate: () => void
  onBack: () => void
  onClose: () => void
}) {
  function handleDragStart(event: DragEvent<HTMLElement>, definition: BlockDefinition) {
    event.dataTransfer.setData('application/operad-block', definition.id)
    event.dataTransfer.effectAllowed = 'move'
  }

  const title = selectedNode ? 'Block' : selectedEdge ? 'Connection' : 'Build pipeline'
  return (
    <aside className="ws-right" aria-label="Pipeline builder">
      <div className="ws-panel-head">
        <div className="ws-panel-heading">
          {selection && (
            <Button size="icon-xs" variant="ghost" onClick={onBack} aria-label="Back to blocks" title="Back to blocks">
              <ArrowLeft />
            </Button>
          )}
          <span className="ws-panel-title">{title}</span>
        </div>
        <Button size="icon-xs" variant="ghost" onClick={onClose} aria-label="Hide pipeline builder" title="Hide builder">
          <X />
        </Button>
      </div>
      {selectedNode ? (
        <BlockEditor
          node={selectedNode}
          files={dataFiles}
          artifacts={artifacts}
          onChange={(key, value) => onUpdateConfig(selectedNode.id, key, value)}
          onDuplicate={onDuplicate}
          onRemove={onRemove}
        />
      ) : selectedEdge ? (
        <EdgeEditor edge={selectedEdge} onRemove={onRemove} />
      ) : (
        <div className="ws-right-scroll">
          <Library blocks={blocks} onAdd={onAddBlock} onDragStart={handleDragStart} />
        </div>
      )}
    </aside>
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

function Library({ blocks, onAdd, onDragStart }: {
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

  useEffect(() => {
    if (query.trim()) setOpenGroups({})
  }, [query])

  return (
    <section className="ws-library">
      <div className="ws-library-search">
        <Search aria-hidden size={14} />
        <Input type="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search blocks…" aria-label="Search blocks" />
        {query && (
          <Button size="icon-xs" variant="ghost" onClick={() => setQuery('')} aria-label="Clear search" title="Clear search">
            <X />
          </Button>
        )}
      </div>
      <p className="ws-meta">{matches.length} of {blocks.length} blocks</p>
      {matches.length === 0 && <p className="ws-empty">No matching blocks.</p>}
      {groups.map((group) => (
        <Collapsible
          key={group.label}
          className="ws-group"
          open={openGroups[group.label] ?? true}
          onOpenChange={(next) => setOpenGroups((current) => ({ ...current, [group.label]: next }))}
        >
          <CollapsibleTrigger className="ws-group-toggle">
            <ChevronRight aria-hidden className="ws-group-chevron" size={13} />
            <span>{group.label}</span>
            <span className="ws-group-count">{group.blocks.length}</span>
          </CollapsibleTrigger>
          <CollapsibleContent>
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
                      <BlockGlyph blockId={block.id} size={14} />
                    </ItemMedia>
                    <ItemContent>
                      <ItemTitle>{block.name}</ItemTitle>
                      <ItemDescription>{block.id}</ItemDescription>
                    </ItemContent>
                    <ItemMedia className="ws-block-handle">
                      <DragGrip />
                    </ItemMedia>
                  </Item>
                </li>
              ))}
            </ul>
          </CollapsibleContent>
        </Collapsible>
      ))}
    </section>
  )
}

function BlockEditor({ node, files, artifacts, onChange, onDuplicate, onRemove }: {
  node: CanvasNode
  files: DataFileInfo[]
  artifacts: ArtifactInfo[]
  onChange: (key: string, value: unknown) => void
  onDuplicate: () => void
  onRemove: () => void
}) {
  const definition = node.data.definition
  return (
    <div className="ws-right-scroll">
      <section className="ws-detail-head">
        <div>
          <h2 className="ws-detail-title">{definition.name}</h2>
          <p className="ws-row-sub">{node.id} {definition.id} v{definition.version}</p>
        </div>
        <Badge variant="outline">{definition.inputs.length} in {definition.outputs.length} out</Badge>
      </section>
      {definition.description && <p className="ws-description">{definition.description}</p>}
      <section className="ws-ports">
        <h3 className="ws-group-title">Ports</h3>
        <ul>
          {definition.inputs.map((port) => (
            <li key={`in-${port.name}`}>
              <span className="ws-port-label"><ArrowLeft aria-hidden size={12} />{port.name}{port.required && <em> *</em>}</span>
              <span className="ws-row-sub">{[port.data_type, ...(port.alternative_types ?? [])].map(formatType).join(' or ')}</span>
            </li>
          ))}
          {definition.outputs.map((port) => (
            <li key={`out-${port.name}`}>
              <span className="ws-port-label"><ArrowRight aria-hidden size={12} />{port.name}{port.required && <em> *</em>}</span>
              <span className="ws-row-sub">{formatType(port.data_type)}</span>
            </li>
          ))}
          {definition.inputs.length === 0 && definition.outputs.length === 0 && <li className="ws-meta">No ports.</li>}
        </ul>
      </section>
      <ConfigForm
        definition={definition}
        config={node.data.config}
        files={files}
        artifacts={artifacts}
        onChange={onChange}
      />
      {node.data.runStatus && (
        <section className="ws-run-result">
          <h3 className="ws-group-title">Latest run</h3>
          <p><Badge variant={node.data.runStatus === 'succeeded' ? 'default' : 'secondary'}>{node.data.runStatus}</Badge></p>
          {node.data.runError && <p className="ws-error">{node.data.runError}</p>}
          {node.data.runOutputs && Object.keys(node.data.runOutputs).length > 0 && (
            <pre className="ws-code">{JSON.stringify(node.data.runOutputs, null, 2)}</pre>
          )}
        </section>
      )}
      <div className="ws-detail-actions">
        <Button size="sm" variant="outline" onClick={onDuplicate}>
          <Copy />Duplicate
        </Button>
        <Button size="sm" variant="destructive" onClick={onRemove}>
          <Trash2 />Remove
        </Button>
      </div>
    </div>
  )
}

function EdgeEditor({ edge, onRemove }: { edge: Edge; onRemove: () => void }) {
  return (
    <div className="ws-right-scroll">
      <section className="ws-detail-head">
        <div>
          <h2 className="ws-detail-title">Connection</h2>
          <p className="ws-row-sub ws-edge-endpoints"><span>{edge.source}</span><ArrowRight aria-hidden size={11} /><span>{edge.target}</span></p>
        </div>
      </section>
      <p className="ws-description">From {edge.sourceHandle?.replace(/^out:/, '')} to {edge.targetHandle?.replace(/^in:/, '')}.</p>
      <Button size="sm" variant="destructive" onClick={onRemove}>
        <Trash2 />Remove link
      </Button>
    </div>
  )
}
