import type { DragEvent } from 'react'
import type { Edge } from '@xyflow/react'
import { ArrowLeft, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import type { ArtifactInfo, BlockDefinition, DataFileInfo } from '../../api/types'
import type { CanvasNode } from '../../lib/graph'
import { BlockInspector } from './block-forms'
import { BlockLibrary } from './BlockLibrary'
import { ConnectionInspector } from './ConnectionInspector'
import type { CanvasSelection } from './types'

/** Right panel: block library, block inspector or connection inspector. */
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
        <Button size="icon-xs" variant="ghost" onClick={onClose} aria-label="Hide pipeline builder" title="Hide builder (Ctrl+I)">
          <X />
        </Button>
      </div>
      {selectedNode ? (
        <BlockInspector
          node={selectedNode}
          files={dataFiles}
          artifacts={artifacts}
          onChange={(key, value) => onUpdateConfig(selectedNode.id, key, value)}
          onDuplicate={onDuplicate}
          onRemove={onRemove}
        />
      ) : selectedEdge ? (
        <ConnectionInspector edge={selectedEdge} onRemove={onRemove} />
      ) : (
        <BlockLibrary blocks={blocks} onAdd={onAddBlock} onDragStart={handleDragStart} />
      )}
    </aside>
  )
}
