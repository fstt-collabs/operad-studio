import { useCallback, type DragEvent } from 'react'
import type { Edge } from '@xyflow/react'
import type { ArtifactInfo, BlockDefinition, DataFileInfo, PipelineDefinition, ValidationIssue } from '@/api/types'
import { PanelHeader } from '@/components/common/PanelHeader'
import type { CanvasNode } from '@/lib/graph'
import type { CanvasSelection } from '@/components/workspace/types'
import { BlockInspector } from '@/components/workspace/inspectors/BlockInspector'
import { useUpstreamColumns } from '@/components/workspace/inspectors/block-forms/useUpstreamColumns'
import { ConnectionInspector } from '@/components/workspace/inspectors/ConnectionInspector'
import { BlockLibrary } from './BlockLibrary'

function handleDragStart(event: DragEvent<HTMLElement>, definition: BlockDefinition) {
  event.dataTransfer.setData('application/operad-block', definition.id)
  event.dataTransfer.effectAllowed = 'move'
}

/** Right panel: block library, block inspector or connection inspector. */
export function BuildSidebar({ blocks, dataFiles, artifacts, selection, selectedNode, draft, selectedEdge, selectedSlot, issues, issueFocus, onAddBlock, onUpdateConfig, onRemove, onDuplicate, onBack, onClose }: {
  blocks: BlockDefinition[]
  dataFiles: DataFileInfo[]
  artifacts: ArtifactInfo[]
  selection: CanvasSelection
  selectedNode: CanvasNode | null
  draft: PipelineDefinition
  selectedEdge: Edge | null
  selectedSlot?: { position: number; count: number }
  issues: ValidationIssue[]
  issueFocus: { field: string | null } | null
  onAddBlock: (definition: BlockDefinition) => void
  onUpdateConfig: (nodeId: string, key: string, value: unknown) => void
  onRemove: () => void
  onDuplicate: () => void
  onBack: () => void
  onClose: () => void
}) {
  const nodeId = selectedNode?.id
  const columns = useUpstreamColumns(draft, nodeId, dataFiles)
  const changeConfig = useCallback((key: string, value: unknown) => {
    if (nodeId !== undefined) onUpdateConfig(nodeId, key, value)
  }, [nodeId, onUpdateConfig])

  const title = selectedNode ? 'Block inspector' : selectedEdge ? 'Connection' : 'Build pipeline'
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
          key={selectedNode.id}
          nodeId={selectedNode.id}
          definition={selectedNode.data.definition}
          config={selectedNode.data.config}
          runStatus={selectedNode.data.runStatus}
          runError={selectedNode.data.runError}
          runOutputs={selectedNode.data.runOutputs}
          files={dataFiles}
          columns={columns}
          artifacts={artifacts}
          issues={issues}
          issueFocus={issueFocus}
          onChange={changeConfig}
          onDuplicate={onDuplicate}
          onRemove={onRemove}
        />
      ) : selectedEdge ? (
        <ConnectionInspector edge={selectedEdge} slot={selectedSlot} onRemove={onRemove} />
      ) : (
        <BlockLibrary blocks={blocks} onAdd={onAddBlock} onDragStart={handleDragStart} />
      )}
    </aside>
  )
}
