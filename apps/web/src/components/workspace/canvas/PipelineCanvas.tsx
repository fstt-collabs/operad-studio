import { useCallback, useEffect, useMemo, useRef, useState, type DragEvent, type KeyboardEvent } from 'react'
import {
  Background,
  Controls,
  ControlButton,
  MiniMap,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
  type Connection,
  type Edge,
  type OnEdgesChange,
  type OnNodesChange,
} from '@xyflow/react'
import { Copy, FileInput, PanelRight, Plus, Redo2, Route, Spline, Trash2, Undo2, Workflow } from 'lucide-react'
import type { BlockDefinition, RuntimeSettings, RunStatus, ValidationReport } from '@/api/types'
import { EmptyState } from '@/components/common/EmptyState'
import { FileDropOverlay } from '@/components/common/FileDropOverlay'
import { Spinner } from '@/components/common/Spinner'
import { Button } from '@/components/ui/button'
import { ContextMenu, ContextMenuContent, ContextMenuItem, ContextMenuTrigger } from '@/components/ui/context-menu'
import { TooltipProvider } from '@/components/ui/tooltip'
import { isConnectionCompatible, type CanvasNode, type EdgeStyle } from '@/lib/graph'
import type { CanvasElement, PortFocus } from '@/components/workspace/types'
import { RunProgress } from '@/components/workspace/run-output/RunProgress'
import { useFileDrop } from '@/hooks/useFileDrop'
import { toast } from 'sonner'
import { BlockNode } from './BlockNode'
import { CurvedPipelineEdge, OrthogonalPipelineEdge } from './PipelineEdge'

type Props = {
  nodes: CanvasNode[]
  edges: Edge[]
  validation: ValidationReport | null
  runStatus: RunStatus | null
  progress: { done: number; total: number } | null
  graphResetId: number
  switchViewBehavior: RuntimeSettings['pipeline_switch_view']
  edgeStyle: EdgeStyle
  onToggleEdgeStyle: () => void
  contentReady: boolean
  portFocus: PortFocus
  issueFocus: { block: string } | null
  onNodesChange: OnNodesChange<CanvasNode>
  onEdgesChange: OnEdgesChange<Edge>
  onConnect: (connection: Connection) => void
  onMoveSlot: (id: string, neighborId: string) => void
  selection: readonly CanvasElement[]
  onSelect: (target: CanvasElement | null) => void
  onCopy: (targets: readonly CanvasElement[]) => void
  onRemove: (targets: readonly CanvasElement[]) => void
  onAddBlockAt: (definition: BlockDefinition, position: { x: number; y: number }) => void
  onBrowse: () => void
  onImport: (file?: File) => void
  onLayout: () => void
  onUndo: () => void
  onRedo: () => void
  canUndo: boolean
  canRedo: boolean
  definitions: Map<string, BlockDefinition>
}

const nodeTypes = { pipelineBlock: BlockNode }
const edgeTypes = { default: CurvedPipelineEdge, smoothstep: OrthogonalPipelineEdge }

export function PipelineCanvas(props: Props) {
  return (
    <ReactFlowProvider>
      <TooltipProvider delay={400}>
        <Canvas {...props} />
      </TooltipProvider>
    </ReactFlowProvider>
  )
}

function Canvas({ nodes, edges, validation, runStatus, progress, graphResetId, switchViewBehavior, edgeStyle, onToggleEdgeStyle, contentReady, portFocus, issueFocus, onNodesChange, onEdgesChange, onConnect, onMoveSlot, selection, onSelect, onCopy, onRemove, onAddBlockAt, onBrowse, onImport, onLayout, onUndo, onRedo, canUndo, canRedo, definitions }: Props) {
  const [ready, setReady] = useState(false)
  const [dropActive, setDropActive] = useState(false)
  const fileDrop = useFileDrop({
    onFile: onImport,
    onError: (message) => toast.error(message),
    disabled: !contentReady,
  })
  const [highlightedSlot, setHighlightedSlot] = useState<string | null>(null)
  const contextTarget = useRef<CanvasElement | null>(null)
  const previousGraphResetId = useRef<number | null>(null)
  const hasFitPipeline = useRef(false)
  const [menuTarget, setMenuTarget] = useState<CanvasElement | null>(null)
  const menuSelection = menuTarget && selection.some((target) => target.kind === menuTarget.kind && target.id === menuTarget.id)
    ? selection
    : menuTarget ? [menuTarget] : []
  const selectWithKeyboard = useCallback((event: KeyboardEvent, target: CanvasElement) => {
    if (event.target !== event.currentTarget) return
    if (event.key === 'Escape') {
      event.stopPropagation()
      onSelect(null)
    } else if (!event.shiftKey && (event.key === 'Enter' || event.key === ' ')) {
      event.preventDefault()
      onSelect(target)
    }
  }, [onSelect])
  const instance = useReactFlow<CanvasNode, Edge>()
  const empty = nodes.length === 0
  // React Flow's `nokey` class lets Shift-click reach an element instead of starting a marquee.
  const displayEdges = useMemo(() => edges.map((edge) => ({
    ...edge,
    className: [edge.className, 'nokey', edge.id === highlightedSlot ? 'slot-highlight' : null].filter(Boolean).join(' '),
    ...(edge.id === highlightedSlot ? { zIndex: 100 } : {}),
    domAttributes: {
      ...edge.domAttributes,
      onKeyDownCapture: (event: KeyboardEvent<SVGGElement>) => selectWithKeyboard(event, { kind: 'edge', id: edge.id }),
    },
  })), [edges, highlightedSlot, selectWithKeyboard])
  const removeSlot = useCallback((id: string) => onRemove([{ kind: 'edge', id }]), [onRemove])
  const slotEdges = useMemo(() => {
    const byTarget = new Map<string, Edge[]>()
    for (const edge of edges) {
      if (typeof edge.data?.slot !== 'string') continue
      const group = byTarget.get(edge.target)
      if (group) group.push(edge)
      else byTarget.set(edge.target, [edge])
    }
    return byTarget
  }, [edges])
  const issueBlocks = useMemo(
    () => new Set((validation?.issues ?? []).map((issue) => issue.block).filter((value): value is string => value !== null)),
    [validation],
  )
  const displayNodes = useMemo(() => nodes.map((node) => {
    const hasIssue = issueBlocks.has(node.id)
    const focus = portFocus?.block === node.id
      ? { port: portFocus.port, side: portFocus.side }
      : undefined
    const inputGroups = node.data.definition.inputs.some((port) => port.repeatable)
      ? { edges: slotEdges.get(node.id) ?? [], moveSlot: onMoveSlot, removeSlot, highlightSlot: setHighlightedSlot }
      : undefined
    return {
      ...node,
      className: [node.className, 'nokey'].filter(Boolean).join(' '),
      domAttributes: {
        ...node.domAttributes,
        onKeyDownCapture: (event: KeyboardEvent<HTMLDivElement>) => selectWithKeyboard(event, { kind: 'node', id: node.id }),
      },
      data: { ...node.data, hasIssue, focusedPort: focus, inputGroups },
    }
  }), [nodes, issueBlocks, portFocus, slotEdges, onMoveSlot, removeSlot, selectWithKeyboard])

  useEffect(() => {
    if (!ready || !contentReady || empty || previousGraphResetId.current === graphResetId) return
    previousGraphResetId.current = graphResetId
    if (hasFitPipeline.current && switchViewBehavior === 'keep') return
    void instance.fitView({ duration: 0, padding: '12%', maxZoom: 1 })
    hasFitPipeline.current = true
  }, [ready, contentReady, graphResetId, empty, switchViewBehavior, instance])

  useEffect(() => {
    if (!ready || !issueFocus) return
    const frame = window.requestAnimationFrame(() => {
      void instance.fitView({ nodes: [{ id: issueFocus.block }], duration: 180, padding: '15%', maxZoom: 1 })
    })
    return () => window.cancelAnimationFrame(frame)
  }, [ready, issueFocus, instance])

  function fitAfter(action: () => void) {
    action()
    window.requestAnimationFrame(() => {
      window.requestAnimationFrame(() => { void instance.fitView({ duration: 180, padding: '12%', maxZoom: 1 }) })
    })
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    if (!event.dataTransfer.types.includes('application/operad-block')) return
    event.preventDefault()
    const blockId = event.dataTransfer.getData('application/operad-block')
    const definition = definitions.get(blockId)
    if (!definition) return
    onAddBlockAt(definition, instance.screenToFlowPosition({ x: event.clientX, y: event.clientY }))
  }

  return (
    <div className="relative min-h-0 flex-1 bg-muted" {...fileDrop.dropProps}>
      {fileDrop.dragging && <FileDropOverlay className="absolute inset-0" label="Drop JSON to open pipeline import" />}
      <ContextMenu
        open={menuTarget !== null}
        onOpenChange={(open) => {
          setMenuTarget(open ? contextTarget.current : null)
          contextTarget.current = null
        }}
      >
        <ContextMenuTrigger
          className="absolute inset-0"
          onContextMenu={(event) => {
            if (!contextTarget.current) event.preventBaseUIHandler()
          }}
        >
      <ReactFlow
        nodes={displayNodes}
        edges={displayEdges}
        nodeTypes={nodeTypes}
        edgeTypes={edgeTypes}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        onConnect={onConnect}
        onInit={() => setReady(true)}
        onDrop={(event) => { setDropActive(false); handleDrop(event) }}
        onDragOver={(event) => {
          if (!event.dataTransfer.types.includes('application/operad-block')) return
          event.preventDefault()
          event.dataTransfer.dropEffect = 'move'
          setDropActive(true)
        }}
        onDragLeave={(event) => {
          if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDropActive(false)
        }}
        onNodeClick={(event, node) => { if (!event.shiftKey) onSelect({ kind: 'node', id: node.id }) }}
        onEdgeClick={(event, edge) => { if (!event.shiftKey) onSelect({ kind: 'edge', id: edge.id }) }}
        onNodeContextMenu={(_event, node) => { contextTarget.current = { kind: 'node', id: node.id } }}
        onEdgeContextMenu={(_event, edge) => { contextTarget.current = { kind: 'edge', id: edge.id } }}
        onPaneClick={() => onSelect(null)}
        isValidConnection={(connection: Connection | Edge) => isConnectionCompatible(connection, nodes, definitions, edges)}
        minZoom={0.2}
        fitView={false}
        proOptions={{ hideAttribution: true }}
        selectionKeyCode={empty ? null : 'Shift'}
        multiSelectionKeyCode="Shift"
        panOnDrag={empty ? false : [0, 1]}
        zoomOnScroll={!empty}
        zoomOnPinch={!empty}
        zoomOnDoubleClick={!empty}
        preventScrolling={!empty}
        deleteKeyCode={null}
        nodesDraggable={!empty}
        elementsSelectable={!empty}
        aria-label="Pipeline canvas"
      >
        <Background gap={20} size={1.5} color="color-mix(in oklab, var(--muted-foreground) 55%, var(--border))" />
        {!empty && (
          <MiniMap
            className="m-3 overflow-hidden rounded-lg border border-border bg-card/90"
            pannable
            zoomable
            position="bottom-right"
            ariaLabel="Pipeline overview"
            nodeBorderRadius={3}
            nodeStrokeWidth={2}
            maskColor="color-mix(in srgb, var(--muted) 55%, transparent)"
            nodeClassName={(node) => {
              const data = node.data as CanvasNode['data']
              if (data?.hasIssue) return 'mini-issue'
              if (data?.runStatus === 'failed' || data?.runStatus === 'cancelled') return 'mini-failed'
              if (data?.runStatus === 'succeeded') return 'mini-ok'
              return ''
            }}
          />
        )}
        <Controls showInteractive={false} showZoom={!empty} showFitView={!empty}>
            <ControlButton
              title={edgeStyle === 'bezier' ? 'Curved connections, switch to right angles' : 'Right-angle connections, switch to curves'}
              aria-label={edgeStyle === 'bezier' ? 'Use right-angle connections' : 'Use curved connections'}
              disabled={empty}
              onClick={onToggleEdgeStyle}
            >
              {edgeStyle === 'bezier' ? <Spline /> : <Route />}
            </ControlButton>
            <ControlButton title="Auto-layout" aria-label="Auto-layout" disabled={empty} onClick={() => fitAfter(onLayout)}>
              <Workflow />
            </ControlButton>
            <ControlButton title="Undo canvas edit" aria-label="Undo canvas edit" disabled={!canUndo} onClick={onUndo}>
              <Undo2 />
            </ControlButton>
            <ControlButton title="Redo canvas edit" aria-label="Redo canvas edit" disabled={!canRedo} onClick={onRedo}>
              <Redo2 />
            </ControlButton>
          </Controls>
      </ReactFlow>
        </ContextMenuTrigger>
        <ContextMenuContent>
          {menuSelection.some((target) => target.kind === 'node') && (
            <ContextMenuItem onClick={() => onCopy(menuSelection)}>
              <Copy aria-hidden />{menuSelection.length > 1 ? 'Copy selection' : 'Copy block'}
            </ContextMenuItem>
          )}
          {menuTarget && (
            <ContextMenuItem variant="destructive" onClick={() => onRemove(menuSelection)}>
              <Trash2 aria-hidden />
              {menuSelection.length > 1 ? 'Delete selection' : menuTarget.kind === 'node' ? 'Delete block' : 'Delete connection'}
            </ContextMenuItem>
          )}
        </ContextMenuContent>
      </ContextMenu>
      {dropActive && (
        <div className="pointer-events-none absolute inset-2 z-[4] rounded-xl border border-dashed border-primary bg-primary/5" />
      )}
      {empty && (
        <EmptyState
          variant="canvas"
          icon={
            <Button
              className="size-12 rounded-full"
              size="icon"
              variant="outline"
              onClick={onBrowse}
              aria-label="Add a block"
              title="Add a block from the builder"
            >
              <Plus />
            </Button>
          }
          title="Start with a block"
          description="Add blocks from the builder, or drop a pipeline JSON file here."
          action={
            <>
              <Button size="sm" onClick={onBrowse}>
                <PanelRight aria-hidden className="icon-align" />Browse blocks
              </Button>
              <Button size="sm" variant="outline" onClick={() => onImport()}>
                <FileInput aria-hidden className="icon-align" />Import
              </Button>
            </>
          }
        />
      )}
      {(runStatus === 'pending' || runStatus === 'running') && (
        <div
          className="absolute top-2 right-2 flex items-center gap-2 rounded-full border border-border bg-card/95 px-2.5 py-1 text-xs"
          role="status"
          aria-live="polite"
        >
          {runStatus === 'running' && <Spinner />}
          <span className="font-medium">{runStatus === 'pending' ? 'Queued' : 'Running'}</span>
          {runStatus === 'running' && progress && (
            <>
              <span className="text-muted-foreground tabular-nums">{progress.done}/{progress.total}</span>
              <RunProgress status="running" done={progress.done} total={progress.total} className="w-16" />
            </>
          )}
        </div>
      )}
    </div>
  )
}
