import { useCallback, type DragEvent } from 'react'
import type { Edge } from '@xyflow/react'
import { Boxes, Copy, CopyPlus, Link2, LoaderCircle, Trash2 } from 'lucide-react'
import type { ArtifactInfo, BlockDefinition, DataFileInfo, PipelineDefinition, ValidationIssue } from '@/api/types'
import { PanelHeader } from '@/components/common/PanelHeader'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import type { CanvasNode } from '@/lib/graph'
import type { CanvasElement } from '@/components/workspace/types'
import { BlockInspector } from '@/components/workspace/inspectors/BlockInspector'
import { useUpstreamColumns } from '@/components/workspace/inspectors/block-forms/useUpstreamColumns'
import { ConnectionInspector } from '@/components/workspace/inspectors/ConnectionInspector'
import { BlockLibrary } from './BlockLibrary'

function handleDragStart(event: DragEvent<HTMLElement>, definition: BlockDefinition) {
  event.dataTransfer.setData('application/operad-block', definition.id)
  event.dataTransfer.effectAllowed = 'move'
}

/** Right panel: block library, block inspector or connection inspector. */
export function BuildSidebar({ pipelineReady, blocks, dataFiles, artifacts, selection, selectedNode, draft, selectedEdge, selectedSlot, issues, issueFocus, onAddBlock, onUpdateConfig, onRemove, onCopy, onDuplicate, onBack, onClose }: {
  pipelineReady: boolean
  blocks: BlockDefinition[]
  dataFiles: DataFileInfo[]
  artifacts: ArtifactInfo[]
  selection: readonly CanvasElement[]
  selectedNode: CanvasNode | null
  draft: PipelineDefinition
  selectedEdge: Edge | null
  selectedSlot?: { position: number; count: number }
  issues: ValidationIssue[]
  issueFocus: { field: string | null } | null
  onAddBlock: (definition: BlockDefinition) => void
  onUpdateConfig: (nodeId: string, key: string, value: unknown) => void
  onRemove: () => void
  onCopy: () => void
  onDuplicate: () => void
  onBack: () => void
  onClose: () => void
}) {
  const nodeId = selectedNode?.id
  const columns = useUpstreamColumns(draft, nodeId, dataFiles)
  const inputTypes = new Map<string, string>()
  for (const { source, target } of draft.links) {
    if (target.block !== nodeId) continue
    const sourceBlock = draft.blocks.find((block) => block.id === source.block)
    const port = blocks.find((definition) => definition.id === sourceBlock?.block)
      ?.outputs.find((output) => output.name === source.port)
    if (port && port.data_type.kind !== 'any') inputTypes.set(target.port, port.data_type.kind)
  }
  const changeConfig = useCallback((key: string, value: unknown) => {
    if (nodeId !== undefined) onUpdateConfig(nodeId, key, value)
  }, [nodeId, onUpdateConfig])

  const multiple = selection.length > 1
  const blockCount = selection.filter((element) => element.kind === 'node').length
  const connectionCount = selection.length - blockCount
  const title = selectedNode ? 'Block inspector' : selectedEdge ? 'Connection' : multiple ? 'Selection' : 'Build pipeline'
  return (
    <aside
      className="relative flex w-(--ws-right) min-h-0 flex-none flex-col border-l border-border bg-card max-[1279px]:absolute max-[1279px]:inset-y-0 max-[1279px]:right-0 max-[1279px]:z-[5] max-[599px]:w-[min(90vw,340px)]!"
      inert={!pipelineReady}
      aria-label="Pipeline builder"
    >
      <PanelHeader
        title={title}
        back={selection.length ? { onClick: onBack, label: 'Back to blocks' } : undefined}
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
          inputTypes={inputTypes}
          artifacts={artifacts}
          issues={issues}
          issueFocus={issueFocus}
          onChange={changeConfig}
          onDuplicate={onDuplicate}
          onRemove={onRemove}
        />
      ) : selectedEdge ? (
        <ConnectionInspector edge={selectedEdge} slot={selectedSlot} onRemove={onRemove} />
      ) : multiple ? (
        <div className="flex flex-col gap-4 p-3">
          <div className="rounded-lg border border-border bg-muted/30 p-3">
            <div className="flex items-center justify-between gap-3">
              <span className="text-sm font-medium">Selected items</span>
              <Badge variant="secondary">{selection.length}</Badge>
            </div>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {blockCount > 0 && (
                <Badge variant="outline"><Boxes aria-hidden />{blockCount} {blockCount === 1 ? 'block' : 'blocks'}</Badge>
              )}
              {connectionCount > 0 && (
                <Badge variant="outline"><Link2 aria-hidden />{connectionCount} {connectionCount === 1 ? 'connection' : 'connections'}</Badge>
              )}
            </div>
          </div>
          <div className="flex flex-col gap-1.5">
            {blockCount > 0 && (
              <>
                <Button className="justify-start" size="sm" variant="outline" onClick={onCopy}>
                  <Copy aria-hidden />Copy blocks<span className="ml-auto text-xs text-muted-foreground">Ctrl/Cmd C</span>
                </Button>
                <Button className="justify-start" size="sm" variant="outline" onClick={onDuplicate}>
                  <CopyPlus aria-hidden />Duplicate<span className="ml-auto text-xs text-muted-foreground">Ctrl/Cmd D</span>
                </Button>
              </>
            )}
            <Button className="justify-start" size="sm" variant="destructive" onClick={onRemove}>
              <Trash2 aria-hidden />Delete selection<span className="ml-auto text-xs opacity-75">Del</span>
            </Button>
          </div>
        </div>
      ) : (
        <BlockLibrary blocks={blocks} onAdd={onAddBlock} onDragStart={handleDragStart} />
      )}
      {!pipelineReady && (
        <div className="absolute inset-0 z-10 grid place-items-center bg-card/75 backdrop-blur-[2px]" role="status">
          <div className="flex items-center gap-2 rounded-md border border-border bg-card px-3 py-2 text-sm text-muted-foreground shadow-sm">
            <LoaderCircle className="size-4 animate-spin text-primary" aria-hidden />
            Opening pipeline…
          </div>
        </div>
      )}
    </aside>
  )
}
