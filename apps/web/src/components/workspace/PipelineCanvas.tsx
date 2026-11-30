import { useEffect, useMemo, useState, type DragEvent } from 'react'
import {
  Background,
  Controls,
  ControlButton,
  Handle,
  MiniMap,
  Position,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
  type Connection,
  type Edge,
  type NodeProps,
  type OnEdgesChange,
  type OnNodesChange,
} from '@xyflow/react'
import { ArrowLeft, ArrowRight, CircleCheck, FileInput, LoaderCircle, PanelRight, Plus, Route, Spline, TriangleAlert, Undo2, Workflow } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import type { BlockDefinition, ValidationReport } from '../../api/types'
import { formatType } from '../../lib/blocks'
import { isConnectionCompatible, type CanvasNode, type EdgeStyle } from '../../lib/graph'
import { runStatusVariant } from '../../lib/run'
import type { CanvasSelection, PortFocus } from './types'
import { BlockGlyph } from './BlockGlyph'

type Props = {
  nodes: CanvasNode[]
  edges: Edge[]
  validation: ValidationReport | null
  running: boolean
  resetKey: string
  portFocus: PortFocus
  onNodesChange: OnNodesChange<CanvasNode>
  onEdgesChange: OnEdgesChange<Edge>
  onConnect: (connection: Connection) => void
  onSelect: (selection: CanvasSelection) => void
  onAddBlockAt: (definition: BlockDefinition, position: { x: number; y: number }) => void
  onBrowse: () => void
  onImport: () => void
  onLayout: () => void
  onUndoLayout: () => void
  canUndoLayout: boolean
  edgeStyle: EdgeStyle
  onToggleEdgeStyle: () => void
  definitions: Map<string, BlockDefinition>
}

export function PipelineCanvas(props: Props) {
  return (
    <ReactFlowProvider>
      <Canvas {...props} />
    </ReactFlowProvider>
  )
}

function Canvas({ nodes, edges, validation, running, resetKey, portFocus, onNodesChange, onEdgesChange, onConnect, onSelect, onAddBlockAt, onBrowse, onImport, onLayout, onUndoLayout, canUndoLayout, edgeStyle, onToggleEdgeStyle, definitions }: Props) {
  const [ready, setReady] = useState(false)
  const [dropActive, setDropActive] = useState(false)
  const instance = useReactFlow<CanvasNode, Edge>()
  const empty = nodes.length === 0
  const issueBlocks = useMemo(
    () => new Set((validation?.issues ?? []).map((issue) => issue.block).filter((value): value is string => value !== null)),
    [validation],
  )
  const displayNodes = useMemo(() => nodes.map((node) => {
    const hasIssue = issueBlocks.has(node.id)
    const focus = portFocus?.block === node.id
      ? { port: portFocus.port, side: portFocus.side }
      : undefined
    if (!hasIssue && !focus) return node
    return { ...node, data: { ...node.data, hasIssue, focusedPort: focus } }
  }), [nodes, issueBlocks, portFocus])

  useEffect(() => {
    if (!ready || empty) return
    void instance.fitView({ duration: 180, padding: '12%', maxZoom: 1 })
  }, [ready, resetKey, nodes.length, empty, instance])

  function fitAfter(action: () => void) {
    action()
    window.requestAnimationFrame(() => {
      window.requestAnimationFrame(() => { void instance.fitView({ duration: 180, padding: '12%', maxZoom: 1 }) })
    })
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault()
    const blockId = event.dataTransfer.getData('application/operad-block')
    const definition = definitions.get(blockId)
    if (!definition) return
    onAddBlockAt(definition, instance.screenToFlowPosition({ x: event.clientX, y: event.clientY }))
  }

  return (
    <div className={['ws-canvas', running ? 'is-running' : '', dropActive ? 'is-drop-target' : ''].filter(Boolean).join(' ')}>
      <ReactFlow
        nodes={displayNodes}
        edges={edges}
        nodeTypes={nodeTypes}
        defaultEdgeOptions={{ animated: true }}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        onConnect={onConnect}
        onInit={() => setReady(true)}
        onDrop={(event) => { setDropActive(false); handleDrop(event) }}
        onDragOver={(event) => { event.preventDefault(); event.dataTransfer.dropEffect = 'move'; setDropActive(true) }}
        onDragLeave={(event) => {
          if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDropActive(false)
        }}
        onNodeClick={(_event, node) => onSelect({ kind: 'node', id: node.id })}
        onEdgeClick={(_event, edge) => onSelect({ kind: 'edge', id: edge.id })}
        onPaneClick={() => onSelect(null)}
        isValidConnection={(connection: Connection | Edge) => isConnectionCompatible(connection, nodes, definitions, edges)}
        minZoom={0.2}
        fitView={!ready}
        proOptions={{ hideAttribution: true }}
        panOnDrag={!empty}
        zoomOnScroll={!empty}
        zoomOnPinch={!empty}
        zoomOnDoubleClick={!empty}
        preventScrolling={!empty}
        nodesDraggable={!empty}
        elementsSelectable={!empty}
        aria-label="Pipeline canvas"
      >
        <Background gap={20} size={1.5} color="color-mix(in oklab, var(--muted-foreground) 55%, var(--border))" />
        {!empty && <MiniMap
          className="ws-minimap"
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
        />}
        {!empty && (
          <Controls showInteractive={false}>
            <ControlButton
              title={edgeStyle === 'bezier' ? 'Curved connections, switch to right angles' : 'Right-angle connections, switch to curves'}
              aria-label={edgeStyle === 'bezier' ? 'Use right-angle connections' : 'Use curved connections'}
              onClick={onToggleEdgeStyle}
            >
              {edgeStyle === 'bezier' ? <Spline /> : <Route />}
            </ControlButton>
            <ControlButton title="Auto-layout" aria-label="Auto-layout" onClick={() => fitAfter(onLayout)}>
              <Workflow />
            </ControlButton>
            <ControlButton title="Undo layout" aria-label="Undo layout" disabled={!canUndoLayout} onClick={() => fitAfter(onUndoLayout)}>
              <Undo2 />
            </ControlButton>
          </Controls>
        )}
      </ReactFlow>
      {empty && (
        <div className="ws-canvas-empty">
          <Button className="ws-canvas-empty-add" size="icon" variant="outline" onClick={onBrowse} aria-label="Add a block" title="Add a block from the builder">
            <Plus />
          </Button>
          <h2>Start with a block</h2>
          <p>Pick one from the builder, drag it here, or import a definition.</p>
          <div className="ws-canvas-empty-actions">
            <Button size="sm" onClick={onBrowse}><PanelRight aria-hidden className="icon-align" />Browse blocks</Button>
            <Button size="sm" variant="outline" onClick={onImport}><FileInput aria-hidden className="icon-align" />Import</Button>
          </div>
        </div>
      )}
      {running && (
        <div className="ws-canvas-running" role="status">
          <LoaderCircle className="spin size-3.5 icon-align" aria-hidden /> Pipeline running
        </div>
      )}
    </div>
  )
}

const nodeTypes = { pipelineBlock: BlockNode }

function BlockNode({ id, data, selected }: NodeProps<CanvasNode>) {
  const status = data.runStatus
  const className = [
    'ws-node',
    selected ? 'is-selected' : '',
    data.hasIssue ? 'has-issue' : '',
    status === 'running' ? 'is-running' : '',
  ].filter(Boolean).join(' ')
  const state = status === 'succeeded' ? 'ok' : status === 'failed' || status === 'cancelled' ? 'bad' : null
  return (
    <div className={className}>
      {data.definition.inputs.map((port, index) => (
        <Handle
          key={`in-${port.name}`}
          type="target"
          position={Position.Left}
          id={`in:${port.name}`}
          className={portFocusClass(data, port.name, 'input')}
          style={{ top: `${((index + 1) / (data.definition.inputs.length + 1)) * 100}%` }}
        />
      ))}
      {data.definition.outputs.map((port, index) => (
        <Handle
          key={`out-${port.name}`}
          type="source"
          position={Position.Right}
          id={`out:${port.name}`}
          className={portFocusClass(data, port.name, 'output')}
          style={{ top: `${((index + 1) / (data.definition.outputs.length + 1)) * 100}%` }}
        />
      ))}
      <div className="ws-node-head">
        <span className="ws-node-icon"><BlockGlyph blockId={data.definition.id} /></span>
        <div className="ws-node-identity">
          <strong>{data.definition.name}</strong>
          <small>{id} {data.definition.id}</small>
        </div>
        {state && (
          <span className={`ws-node-state ws-node-state-${state}`}>
            {state === 'ok' ? <CircleCheck aria-hidden size={14} /> : <TriangleAlert aria-hidden size={14} />}
          </span>
        )}
      </div>
      <div className="ws-node-ports">
        <div>
          {data.definition.inputs.map((port) => (
            <p key={port.name}><ArrowLeft aria-hidden size={11} />{port.name} <span>{formatType(port.data_type)}</span></p>
          ))}
        </div>
        <div>
          {data.definition.outputs.map((port) => (
            <p key={port.name}>{port.name} <ArrowRight aria-hidden size={11} /><span>{formatType(port.data_type)}</span></p>
          ))}
        </div>
      </div>
      {status && status !== 'succeeded' && <Badge className="ws-node-status" variant={runStatusVariant(status)}>{status}</Badge>}
      {data.runError && <p className="ws-node-error">{data.runError}</p>}
    </div>
  )
}

function portFocusClass(data: CanvasNode['data'], port: string, side: 'input' | 'output'): string {
  return data.focusedPort?.port === port && data.focusedPort.side === side ? 'is-focused' : ''
}


