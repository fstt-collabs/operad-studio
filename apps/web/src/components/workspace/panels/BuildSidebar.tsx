import type { DragEvent } from 'react'
import type { Edge } from '@xyflow/react'
import type { ArtifactInfo, BlockDefinition, DataFileInfo } from '@/api/types'
import { PanelHeader } from '@/components/common/PanelHeader'
import type { CanvasNode } from '@/lib/graph'
import type { CanvasSelection } from '@/components/workspace/types'
import { BlockInspector } from '@/components/workspace/inspectors/BlockInspector'
import { ConnectionInspector } from '@/components/workspace/inspectors/ConnectionInspector'
import { BlockLibrary } from './BlockLibrary'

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
    <aside
      className="flex w-(--ws-right) min-h-0 flex-none flex-col border-l border-border bg-card max-[1279px]:absolute max-[1279px]:inset-y-0 max-[1279px]:right-0 max-[1279px]:z-[5] max-[599px]:w-[min(90vw,340px)]!"
      aria-label="Pipeline builder"
    >
      <PanelHeader
        title={title}
        back={selection ? { onClick: onBack, label: 'Back to blocks' } : undefined}
        onClose={onClose}
        closeLabel="Hide pipeline builder"
      />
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
