import './editor.css'
import { Blocks, ChevronRight, ListChecks, Play, Plus, Trash2, Undo2, Workflow, X } from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type {
  CSSProperties,
  DragEvent,
  KeyboardEvent as ReactKeyboardEvent,
  PointerEvent as ReactPointerEvent,
} from 'react'
import {
  addEdge,
  Background,
  ConnectionLineType,
  Controls,
  ControlButton,
  EdgeToolbar,
  getSmoothStepPath,
  Handle,
  MiniMap,
  Position,
  ReactFlow,
  SmoothStepEdge,
  useReactFlow,
  useEdgesState,
  useNodesState,
  type Connection,
  type Edge,
  type EdgeProps,
  type Node,
  type NodeProps,
  type ReactFlowInstance,
} from '@xyflow/react'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button, buttonVariants } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { api } from '../api/client'
import type {
  BlockDefinition,
  BlockInstance,
  CanvasViewport,
  DataFileInfo,
  Link,
  PipelineDefinition,
  RunDetail,
  RunStatus,
  ValidationReport,
} from '../api/types'
import { Badge } from '@/components/ui/badge'

type ConfigField = {
  type?: string
  title?: string
  description?: string
  default?: unknown
  enum?: Array<string | number | boolean>
  anyOf?: Array<{ type?: string }>
  items?: { type?: string }
}

type ConfigSchema = {
  properties: Record<string, ConfigField>
  required: string[]
}

type PipelineNodeData = {
  definition: BlockDefinition
  config: Record<string, unknown>
  onRemove: (id: string) => void
  runStatus?: RunStatus
  runError?: string | null
  runOutputs?: Record<string, unknown>
}

type PipelineCanvasNode = Node<PipelineNodeData, 'pipelineBlock'>

type PipelineEditorViewProps = {
  projectId: string
  pipelineId: string
  runId?: string
}

const RUN_LOG_COLLAPSED_HEIGHT = 38
const RUN_LOG_COLLAPSE_THRESHOLD = 96

export function PipelineEditorView({ projectId, pipelineId, runId }: PipelineEditorViewProps) {
  const [panel, setPanel] = useState<'palette' | 'inspector' | null>(null)
  const [panelWidth, setPanelWidth] = useState(320)
  const panelResize = useRef<{ pointerId: number; startX: number; startWidth: number } | null>(null)
  const [logHeight, setLogHeight] = useState(180)
  const logResize = useRef<{ pointerId: number; startY: number; startHeight: number } | null>(null)
  const [search, setSearch] = useState('')
  const paletteTrigger = useRef<HTMLButtonElement>(null)
  const [projectName, setProjectName] = useState('')
  const [definitions, setDefinitions] = useState<BlockDefinition[]>([])
  const [dataFiles, setDataFiles] = useState<DataFileInfo[]>([])
  const [runDetail, setRunDetail] = useState<RunDetail | null>(null)
  const [activeRun, setActiveRun] = useState<{ id: string; status: RunStatus } | null>(null)
  const [logOpen, setLogOpen] = useState(false)
  const [logError, setLogError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [name, setName] = useState('')
  const [savedSnapshot, setSavedSnapshot] = useState<string | null>(null)
  const [createdPipelineId, setCreatedPipelineId] = useState<string | null>(null)
  const [nodes, setNodes, onNodesChange] = useNodesState<PipelineCanvasNode>([])
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([])
  const [flowInstance, setFlowInstance] = useState<ReactFlowInstance<PipelineCanvasNode, Edge> | null>(null)
  const [canvasViewport, setCanvasViewport] = useState<CanvasViewport | null>(null)
  const restoredViewportFor = useRef<string | null>(null)
  const suppressViewportSave = useRef(false)
  const [previousPositions, setPreviousPositions] = useState<Map<string, PipelineCanvasNode['position']> | null>(null)
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null)
  const [validation, setValidation] = useState<ValidationReport | null>(null)
  const [validating, setValidating] = useState(false)
  const [saving, setSaving] = useState(false)
  const [startingRun, setStartingRun] = useState(false)
  const [cancellingRun, setCancellingRun] = useState(false)
  const [saveError, setSaveError] = useState<string | null>(null)
  const [savedMessage, setSavedMessage] = useState<string | null>(null)
  const validationRequest = useRef(0)

  const removeBlock = useCallback((id: string) => {
    setNodes((current) => current.filter((node) => node.id !== id))
    setEdges((current) => current.filter((edge) => edge.source !== id && edge.target !== id))
    setSelectedNodeId((current) => current === id ? null : current)
  }, [setEdges, setNodes])

  const updateConfig = useCallback((id: string, key: string, value: unknown) => {
    setNodes((current) => current.map((node) => {
      if (node.id !== id) return node
      const config = { ...node.data.config }
      if (value === undefined) delete config[key]
      else config[key] = value
      return { ...node, data: { ...node.data, config } }
    }))
    setSavedMessage(null)
  }, [setNodes])

  const nodeTypes = useMemo(() => ({ pipelineBlock: PipelineBlockNode }), [])
  const edgeTypes = useMemo(() => ({ pipelineConnection: PipelineConnectionEdge }), [])
  const runResults = useMemo(
    () => new Map((runDetail?.blocks ?? []).map((block) => [block.block, block])),
    [runDetail],
  )
  const displayNodes = useMemo(() => nodes.map((node) => {
    const result = runResults.get(node.id)
    return result ? {
      ...node,
      data: {
        ...node.data,
        runStatus: result.status,
        runError: result.error,
        runOutputs: result.outputs,
      },
    } : node
  }), [nodes, runResults])
  const selectedNode = displayNodes.find((node) => node.id === selectedNodeId) ?? null
  const definitionById = useMemo(
    () => new Map(definitions.map((definition) => [definition.id, definition])),
    [definitions],
  )
  const draft = useMemo(
    () => makeDraft(name, nodes, edges, canvasViewport),
    [name, nodes, edges, canvasViewport],
  )
  const hasUnsavedChanges = savedSnapshot === null || serializeDraft(draft) !== savedSnapshot
  const isNewDraft = pipelineId === 'new' && !createdPipelineId

  useEffect(() => {
    let cancelled = false
    async function load() {
      setLoading(true)
      setError(null)
      setActiveRun(null)
      setCreatedPipelineId(null)
      try {
        const [catalog, context, pipeline, run] = await Promise.all([
          api.blocks.list(),
          api.projects.getContext(projectId),
          pipelineId === 'new' ? Promise.resolve(null) : api.pipelines.get(pipelineId),
          runId ? api.runs.get(runId) : Promise.resolve(null),
        ])
        if (cancelled) return
        if (pipeline && pipeline.project_id !== projectId) {
          throw new Error('This pipeline belongs to a different project')
        }
        setDefinitions(catalog)
        setProjectName(context.project.name)
        setDataFiles(context.data_files)
        setRunDetail(run)
        setLogOpen(run?.status === 'failed')
        setActiveRun(
          run && (run.status === 'pending' || run.status === 'running')
            ? { id: run.id, status: run.status }
            : null,
        )
        if (pipeline) {
          setName(pipeline.name)
          const loadedNodes = pipeline.definition.blocks.map((block, index) => {
            const definition = catalog.find((item) => item.id === block.block)
            if (!definition) return null
            return createNode(block, definition, index, removeBlock, block.position)
          }).filter((node): node is PipelineCanvasNode => node !== null)
          const loadedEdges = pipeline.definition.links.map((link) => linkToEdge(link))
          setNodes(loadedNodes)
          setEdges(loadedEdges)
          const loadedViewport = pipeline.definition.viewport ?? null
          setCanvasViewport(loadedViewport)
          setSavedSnapshot(serializeDraft(makeDraft(pipeline.name, loadedNodes, loadedEdges, loadedViewport)))
        } else {
          setName('New pipeline')
          setRunDetail(null)
          setNodes([])
          setEdges([])
          setCanvasViewport(null)
          setSavedSnapshot(serializeDraft(makeDraft('New pipeline', [], [], null)))
        }
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : 'Could not load the pipeline editor')
      } finally {
        if (!cancelled) setLoading(false)
      }
    }
    void load()
    return () => { cancelled = true }
  }, [pipelineId, projectId, removeBlock, runId, setEdges, setNodes])

  useEffect(() => {
    if (!activeRun) return
    let cancelled = false
    let timer: number | undefined

    async function refreshRun(id: string) {
      try {
        const next = await api.runs.get(id)
        if (cancelled) return
        setRunDetail(next)
        setLogError(null)
        if (next.status === 'failed') setLogOpen(true)
        if (next.status === 'pending' || next.status === 'running') {
          timer = window.setTimeout(() => void refreshRun(id), 1000)
        }
      } catch {
        if (cancelled) return
        setLogError('Could not refresh the run log. Retrying…')
        timer = window.setTimeout(() => void refreshRun(id), 2000)
      }
    }

    void refreshRun(activeRun.id)
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [activeRun])

  useEffect(() => {
    const routeKey = `${projectId}:${pipelineId}`
    if (!flowInstance || loading || nodes.length === 0 || restoredViewportFor.current === routeKey) return
    const timer = window.setTimeout(() => {
      restoredViewportFor.current = routeKey
      suppressViewportSave.current = true
      const restore = canvasViewport
        ? flowInstance.setViewport(canvasViewport, { duration: 0 })
        : flowInstance.fitView({ duration: 180, padding: '8%' })
      void restore.then(
        () => { suppressViewportSave.current = false },
        () => { suppressViewportSave.current = false },
      )
    }, 0)
    return () => window.clearTimeout(timer)
  }, [canvasViewport, flowInstance, loading, nodes.length, pipelineId, projectId])

  useEffect(() => {
    if (loading || definitions.length === 0) return
    const requestId = ++validationRequest.current
    const timer = window.setTimeout(() => {
      setValidating(true)
      setValidation(null)
      void api.pipelines.validate({ name: draft.name, blocks: draft.blocks, links: draft.links })
        .then((report) => {
          if (validationRequest.current === requestId) setValidation(report)
        })
        .catch((err: unknown) => {
          if (validationRequest.current === requestId) {
            setSaveError(err instanceof Error ? err.message : 'Could not validate the pipeline')
          }
        })
        .finally(() => {
          if (validationRequest.current === requestId) setValidating(false)
        })
    }, 350)
    return () => window.clearTimeout(timer)
  }, [definitions.length, draft, loading])

  function addBlock(definition: BlockDefinition, position?: { x: number; y: number }) {
    const blockId = nextBlockId(nodes)
    const instance: BlockInstance = {
      id: blockId,
      block: definition.id,
      config: defaultConfig(definition),
    }
    const node = createNode(instance, definition, nodes.length, removeBlock, position)
    setNodes((current) => [...current, node])
    if (!position) {
      void flowInstance?.setCenter(node.position.x + 112, node.position.y + 50, { zoom: 1, duration: 180 })
    }
    setSelectedNodeId(blockId)
    setPanel('inspector')
    setSavedMessage(null)
  }

  function handleConnect(connection: Connection) {
    setEdges((current) => addEdge({ ...connection, type: 'pipelineConnection' }, current))
    setSavedMessage(null)
  }

  function applyLayout() {
    const positions = layoutBlocks(nodes, edges)
    setPreviousPositions(new Map(nodes.map((node) => [node.id, node.position])))
    setNodes((current) => current.map((node) => ({ ...node, position: positions.get(node.id) ?? node.position })))
    void flowInstance?.fitView({ duration: 180 })
  }

  function undoLayout() {
    if (!previousPositions) return
    setNodes((current) => current.map((node) => ({ ...node, position: previousPositions.get(node.id) ?? node.position })))
    setPreviousPositions(null)
    void flowInstance?.fitView({ duration: 180 })
  }

  function beginPanelResize(event: ReactPointerEvent<HTMLDivElement>) {
    event.preventDefault()
    event.currentTarget.setPointerCapture(event.pointerId)
    panelResize.current = { pointerId: event.pointerId, startX: event.clientX, startWidth: panelWidth }
  }

  function updatePanelResize(event: ReactPointerEvent<HTMLDivElement>) {
    const start = panelResize.current
    if (!start || start.pointerId !== event.pointerId) return
    const maxWidth = Math.min(480, Math.max(240, window.innerWidth * 0.42))
    setPanelWidth(Math.max(240, Math.min(maxWidth, start.startWidth + start.startX - event.clientX)))
  }

  function finishPanelResize(event: ReactPointerEvent<HTMLDivElement>) {
    if (panelResize.current?.pointerId !== event.pointerId) return
    panelResize.current = null
    event.currentTarget.releasePointerCapture(event.pointerId)
  }

  function handlePanelResizeKeyDown(event: ReactKeyboardEvent<HTMLDivElement>) {
    if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return
    event.preventDefault()
    const delta = event.key === 'ArrowLeft' ? 16 : -16
    const maxWidth = Math.min(480, Math.max(240, window.innerWidth * 0.42))
    setPanelWidth((current) => Math.max(240, Math.min(maxWidth, current + delta)))
  }

  function beginLogResize(event: ReactPointerEvent<HTMLDivElement>) {
    event.preventDefault()
    event.currentTarget.setPointerCapture(event.pointerId)
    logResize.current = {
      pointerId: event.pointerId,
      startY: event.clientY,
      startHeight: logOpen ? logHeight : RUN_LOG_COLLAPSED_HEIGHT,
    }
  }

  function updateLogResize(event: ReactPointerEvent<HTMLDivElement>) {
    const start = logResize.current
    if (!start || start.pointerId !== event.pointerId) return
    const requestedHeight = start.startHeight + start.startY - event.clientY
    if (requestedHeight < RUN_LOG_COLLAPSE_THRESHOLD) {
      setLogOpen(false)
      return
    }
    const maxHeight = Math.min(480, Math.max(120, window.innerHeight * 0.55))
    setLogHeight(Math.min(maxHeight, requestedHeight))
    setLogOpen(true)
  }

  function finishLogResize(event: ReactPointerEvent<HTMLDivElement>) {
    if (logResize.current?.pointerId !== event.pointerId) return
    logResize.current = null
    event.currentTarget.releasePointerCapture(event.pointerId)
  }

  function handleLogResizeKeyDown(event: ReactKeyboardEvent<HTMLDivElement>) {
    if (!['ArrowUp', 'ArrowDown', 'Home', 'End'].includes(event.key)) return
    event.preventDefault()
    const maxHeight = Math.min(480, Math.max(120, window.innerHeight * 0.55))
    if (event.key === 'Home') {
      setLogOpen(false)
      return
    }
    if (event.key === 'End') {
      setLogHeight(maxHeight)
      setLogOpen(true)
      return
    }
    if (event.key === 'ArrowUp' && !logOpen) {
      setLogHeight(RUN_LOG_COLLAPSE_THRESHOLD + 16)
      setLogOpen(true)
      return
    }
    if (!logOpen) return
    if (event.key === 'ArrowDown' && logHeight <= RUN_LOG_COLLAPSE_THRESHOLD + 16) {
      setLogOpen(false)
      return
    }
    const delta = event.key === 'ArrowUp' ? 16 : -16
    setLogHeight((current) => Math.min(maxHeight, current + delta))
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault()
    const blockId = event.dataTransfer.getData('application/operad-block')
    const definition = definitions.find((item) => item.id === blockId)
    if (!definition || !flowInstance) return
    addBlock(definition, flowInstance.screenToFlowPosition({ x: event.clientX, y: event.clientY }))
  }

  async function savePipeline(redirectAfterCreate = true): Promise<string | null> {
    if (saving) return null
    setSaving(true)
    setSaveError(null)
    setSavedMessage(null)
    const draftSnapshot = serializeDraft(draft)
    try {
      validationRequest.current += 1
      const report = await api.pipelines.validate({
        name: draft.name,
        blocks: draft.blocks,
        links: draft.links,
      })
      setValidation(report)
      if (!report.valid) {
        setSelectedNodeId(null)
        setPanel('inspector')
        setSaveError('Fix the validation issues before saving this pipeline.')
        return null
      }
      const payload = { name: draft.name, definition: draft }
      const existingPipelineId = pipelineId === 'new' ? createdPipelineId : pipelineId
      if (existingPipelineId) {
        await api.pipelines.update(existingPipelineId, payload)
        setSavedSnapshot(draftSnapshot)
        if (pipelineId === 'new' && redirectAfterCreate) {
          window.location.hash = `#/projects/${encodeURIComponent(projectId)}/pipelines/${encodeURIComponent(existingPipelineId)}`
        } else {
          setSavedMessage('Pipeline saved.')
        }
        return existingPipelineId
      } else {
        const saved = await api.pipelines.create(projectId, payload)
        setCreatedPipelineId(saved.id)
        setSavedSnapshot(draftSnapshot)
        if (redirectAfterCreate) {
          window.location.hash = `#/projects/${encodeURIComponent(projectId)}/pipelines/${encodeURIComponent(saved.id)}`
        } else {
          setSavedMessage('Pipeline saved.')
        }
        return saved.id
      }
    } catch (err) {
      setSaveError(err instanceof Error ? err.message : 'Could not save the pipeline')
      return null
    } finally {
      setSaving(false)
    }
  }

  async function startRun() {
    if (startingRun) return
    setStartingRun(true)
    setSaveError(null)
    try {
      const savedPipelineId = await savePipeline(false)
      if (!savedPipelineId) return
      const started = await api.runs.start({ pipeline_id: savedPipelineId })
      setRunDetail(null)
      setLogError(null)
      setActiveRun({ id: started.run_id, status: started.status })
    } catch (err) {
      setSaveError(err instanceof Error ? err.message : 'Could not start the run')
    } finally {
      setStartingRun(false)
    }
  }

  async function cancelRun() {
    if (!activeRun || cancellingRun) return
    setCancellingRun(true)
    setSaveError(null)
    try {
      await api.runs.cancel(activeRun.id)
      const detail = await api.runs.get(activeRun.id)
      setRunDetail(detail)
      setActiveRun({ id: detail.id, status: detail.status })
    } catch (err) {
      setSaveError(err instanceof Error ? err.message : 'Could not cancel the run')
    } finally {
      setCancellingRun(false)
    }
  }

  if (loading) {
    return <Card role="status"><CardContent className="text-sm text-muted-foreground">Loading pipeline editor…</CardContent></Card>
  }
  if (error) {
    return (
      <Alert variant="destructive">
        <AlertTitle><h2>Could not open pipeline editor</h2></AlertTitle>
        <AlertDescription>
          <p>{error}</p>
          <a href={`#/projects/${encodeURIComponent(projectId)}`} className={buttonVariants({ variant: 'link', size: 'sm', className: 'px-0' })}>
            &larr; Back to project
          </a>
        </AlertDescription>
      </Alert>
    )
  }

  const matches = definitions.filter(block => (block.name + ' ' + block.id + ' ' + block.description).toLowerCase().includes(search.trim().toLowerCase()))
  const groupedMatches = groupBlocks(matches)
  const configSchema = selectedNode ? getConfigSchema(selectedNode.data.definition) : null
  const logStatus = runDetail?.status ?? activeRun?.status
  const runInProgress = logStatus === 'pending' || logStatus === 'running'

  return (
    <div className="editor-workspace">
      <header className="editor-header">
        <div className="editor-identity">
          <a href={'#/projects/' + encodeURIComponent(projectId)}>{projectName}</a><ChevronRight size={14} />
          <label htmlFor="pipeline-name" className="sr-only">Pipeline name</label>
          <input id="pipeline-name" value={name} maxLength={100} onChange={(event) => { setName(event.target.value); setSavedMessage(null) }} className="editor-name" />
        </div>
        <div className="flex gap-2">
          <Badge variant={isNewDraft || hasUnsavedChanges ? 'secondary' : 'default'} className="self-center whitespace-nowrap" role="status">
            {isNewDraft && !hasUnsavedChanges ? 'Draft' : hasUnsavedChanges ? 'Unsaved changes' : 'Saved'}
          </Badge>
          <Button size="sm" onClick={() => void startRun()} disabled={saving || startingRun || (activeRun !== null && runInProgress)}>
            <Play data-icon="inline-start" />{startingRun ? 'Starting…' : 'Save and run'}
          </Button>
          {activeRun && runInProgress && (
            <Button size="sm" variant="destructive" onClick={() => void cancelRun()} disabled={cancellingRun}>
              {cancellingRun ? 'Cancelling…' : 'Cancel run'}
            </Button>
          )}
          <Button size="sm" variant="outline" onClick={() => void savePipeline()} disabled={saving || startingRun || !hasUnsavedChanges}>
            {saving ? 'Saving…' : pipelineId === 'new' && !createdPipelineId ? 'Save pipeline' : 'Save changes'}
          </Button>
        </div>
      </header>

      {saveError && <Alert variant="destructive"><AlertDescription>{saveError}</AlertDescription></Alert>}
      {savedMessage && !hasUnsavedChanges && <p className="text-sm text-success" role="status">{savedMessage}</p>}

      <div className="editor-board">
        <div className="board-tools" aria-label="Canvas tools">
          <Button ref={paletteTrigger} size="sm" variant="outline" aria-expanded={panel === 'palette'} onClick={() => setPanel(panel === 'palette' ? null : 'palette')}><Plus data-icon="inline-start" />Add block</Button>
          <Button size="icon-sm" variant="outline" aria-label="Show validation" title="Validation" aria-expanded={panel === 'inspector' && !selectedNode} onClick={() => { setSelectedNodeId(null); setPanel('inspector') }}><ListChecks /></Button>
        </div>
        {panel === 'palette' && <Card className="board-panel" style={{ '--board-panel-width': `${panelWidth}px` } as CSSProperties} onKeyDown={(event) => {
          const input = event.currentTarget.querySelector<HTMLInputElement>('input[type="search"]')
          if (event.key === 'Escape') {
            event.preventDefault()
            setPanel(null)
            paletteTrigger.current?.focus()
          } else if (event.key === 'Enter' && event.target === input && !event.nativeEvent.isComposing && matches[0]) {
            event.preventDefault()
            addBlock(matches[0])
          } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
            const results = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>('li button'))
            if (results.length === 0) return
            event.preventDefault()
            const focused = results.findIndex((button) => button === event.target)
            if (event.key === 'ArrowDown') results[Math.min(focused + 1, results.length - 1)]?.focus()
            else if (focused <= 0) input?.focus()
            else results[focused - 1]?.focus()
          }
        }}>
          <CardHeader>
            <div className="panel-heading"><CardTitle><h2>Block palette</h2></CardTitle><Button variant="ghost" size="icon-sm" aria-label="Close palette" onClick={() => setPanel(null)}><X /></Button></div>
            <input autoFocus type="search" aria-label="Search blocks" className="studio-search" placeholder="Search blocks…" value={search} onChange={event => setSearch(event.target.value)} />
          </CardHeader>
          <CardContent>
            {matches.length === 0 && <p className="text-sm text-muted-foreground">No matching blocks.</p>}
            <div className="flex flex-col gap-4">
              {groupedMatches.map((group) => (
                <section key={group.label} aria-label={group.label}>
                  <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">{group.label}</h3>
                  <ul className="flex flex-col gap-2">
                    {group.blocks.map((definition) => (
                      <li key={definition.id}>
                        <Button
                          type="button"
                          variant="outline"
                          draggable
                          className="h-auto w-full justify-start whitespace-normal py-2 text-left"
                          onClick={() => addBlock(definition)}
                          onDragStart={(event) => {
                            event.dataTransfer.setData('application/operad-block', definition.id)
                            event.dataTransfer.effectAllowed = 'move'
                          }}
                        >
                          <span className="min-w-0">
                            <span className="block">{definition.name}</span>
                            <span className="block text-xs font-normal text-muted-foreground">{definition.id}</span>
                            {definition.description && <span className="mt-1 block text-xs font-normal leading-snug text-muted-foreground">{definition.description}</span>}
                          </span>
                        </Button>
                      </li>
                    ))}
                  </ul>
                </section>
              ))}
            </div>
          </CardContent>
        </Card>}

        <div className="pipeline-canvas">
          <ReactFlow
            nodes={displayNodes}
            edges={edges}
            defaultEdgeOptions={{ type: 'pipelineConnection', selectable: true, deletable: true, focusable: true, interactionWidth: 32 }}
            nodeTypes={nodeTypes}
            edgeTypes={edgeTypes}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onEdgesDelete={() => setSavedMessage(null)}
            onConnect={handleConnect}
            deleteKeyCode={['Backspace', 'Delete']}
            edgesFocusable
            elementsSelectable
            onInit={setFlowInstance}
            onMoveEnd={(_event, viewport) => {
              if (!suppressViewportSave.current) setCanvasViewport(viewport)
            }}
            onDrop={handleDrop}
            onDragOver={(event) => { event.preventDefault(); event.dataTransfer.dropEffect = 'move' }}
            onNodeClick={(_event, node) => { setSelectedNodeId(node.id); setPanel('inspector') }}
            onPaneClick={() => { setSelectedNodeId(null); setPanel(null) }}
            isValidConnection={(connection) => isConnectionCompatible(connection, nodes, definitionById, edges)}
            minZoom={0.2}
            connectionLineType={ConnectionLineType.SmoothStep}
            aria-label="Pipeline canvas"
          >
            <Background />
            {nodes.length > 0 && <MiniMap pannable zoomable />}
            <Controls>
              <ControlButton aria-label="Auto-layout" title="Auto-layout" disabled={nodes.length < 2} onClick={applyLayout}><Workflow /></ControlButton>
              <ControlButton aria-label="Undo layout" title="Undo layout" disabled={!previousPositions} onClick={undoLayout}><Undo2 /></ControlButton>
            </Controls>
          </ReactFlow>
        </div>

        {nodes.length === 0 && !panel && <Button className="board-start" variant="outline" onClick={() => setPanel('palette')}><Blocks data-icon="inline-start" />Add first block</Button>}
        {panel && <div
          role="separator"
          aria-label="Resize editor panel"
          aria-orientation="vertical"
          aria-valuemin={240}
          aria-valuemax={480}
          aria-valuenow={panelWidth}
          tabIndex={0}
          className="board-panel-resizer"
          onPointerDown={beginPanelResize}
          onPointerMove={updatePanelResize}
          onPointerUp={finishPanelResize}
          onPointerCancel={finishPanelResize}
          onKeyDown={handlePanelResizeKeyDown}
        />}
        {panel === 'inspector' && <Card className="board-panel" style={{ '--board-panel-width': `${panelWidth}px` } as CSSProperties}>
          <CardHeader>
            <div className="panel-heading"><CardTitle><h2>{selectedNode ? 'Block settings' : 'Validation'}</h2></CardTitle><Button size="icon-sm" variant="ghost" aria-label="Close panel" onClick={() => setPanel(null)}><X /></Button></div>
            <CardDescription>{selectedNode ? selectedNode.data.definition.name : validating ? 'Checking pipeline…' : validation?.valid ? 'Pipeline is ready to save.' : 'Review issues before saving.'}</CardDescription>
          </CardHeader>
          <CardContent>
            {selectedNode && configSchema ? (
              <div className="flex flex-col gap-4">
                <p className="break-all text-xs text-muted-foreground">{selectedNode.data.definition.description}</p>
                {selectedNode.data.runStatus && (
                  <div className="flex flex-col gap-2 border-b pb-3">
                    <div className="flex items-center justify-between gap-2 text-sm font-medium">
                      Latest run
                      <Badge variant={runStatusVariant(selectedNode.data.runStatus)}>{selectedNode.data.runStatus}</Badge>
                    </div>
                    {selectedNode.data.runError && <p className="text-sm text-destructive">{selectedNode.data.runError}</p>}
                    {selectedNode.data.runOutputs && Object.keys(selectedNode.data.runOutputs).length > 0 && (
                      <pre className="max-h-48 overflow-auto rounded bg-muted p-2 text-xs whitespace-pre-wrap wrap-anywhere">{JSON.stringify(selectedNode.data.runOutputs, null, 2)}</pre>
                    )}
                  </div>
                )}
                {Object.entries(configSchema.properties).map(([key, field]) => (
                  <ConfigInput
                    key={key}
                    name={key}
                    field={field}
                    required={configSchema.required.includes(key)}
                    value={selectedNode.data.config[key]}
                    files={dataFiles}
                    onChange={(value) => updateConfig(selectedNode.id, key, value)}
                  />
                ))}
                {Object.keys(configSchema.properties).length === 0 && <p className="text-sm text-muted-foreground">This block has no settings.</p>}
                <Button type="button" variant="destructive" onClick={() => removeBlock(selectedNode.id)}>Remove block</Button>
              </div>
            ) : validation?.issues.length ? (
              <ul className="flex flex-col gap-3" aria-live="polite">
                {validation.issues.map((issue, index) => (
                  <li key={`${issue.code}-${issue.block}-${index}`} className={issue.severity === 'error' ? 'text-sm text-destructive' : 'text-sm text-muted-foreground'}>
                    {issue.message}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-muted-foreground">Select a block to edit its settings.</p>
            )}
          </CardContent>
        </Card>}
      </div>
      <div
        role="separator"
        aria-label="Resize run log"
        title="Drag to resize; drag down to collapse"
        aria-orientation="horizontal"
        aria-valuemin={RUN_LOG_COLLAPSED_HEIGHT}
        aria-valuemax={Math.round(Math.min(480, Math.max(120, window.innerHeight * 0.55)))}
        aria-valuenow={Math.round(logOpen ? logHeight : RUN_LOG_COLLAPSED_HEIGHT)}
        tabIndex={0}
        className="editor-log-resizer"
        onPointerDown={beginLogResize}
        onPointerMove={updateLogResize}
        onPointerUp={finishLogResize}
        onPointerCancel={finishLogResize}
        onKeyDown={handleLogResizeKeyDown}
      />
      <details className="editor-logs" style={logOpen ? { '--editor-log-height': `${logHeight}px` } as CSSProperties : undefined} open={logOpen} onToggle={(event) => setLogOpen(event.currentTarget.open)}>
        <summary>Run log <span aria-live="polite">{logStatus && <Badge variant={runStatusVariant(logStatus)} className="capitalize">{logStatus}</Badge>}</span></summary>
        {logError && <p role="status">{logError}</p>}
        {runDetail?.blocks.filter((block) => block.error).map((block) => <p key={block.block} className="text-destructive"><strong>{block.block}</strong> {block.error}</p>)}
        {runDetail?.logs.length ? <ol>{runDetail.logs.map((entry, index) => <li key={index}><strong>{entry.block}</strong> {entry.message}</li>)}</ol> :
          <p>{runInProgress ? 'Waiting for log entries…' : logStatus ? 'No log entries for this run.' : 'Save and run this pipeline to see its logs here.'}</p>}
        {(activeRun || runId) && <a className={buttonVariants({ variant: 'link', size: 'sm' })} href={`#/projects/${encodeURIComponent(projectId)}/runs/${encodeURIComponent(activeRun?.id ?? runId ?? '')}`}>View run details</a>}
      </details>
    </div>
  )
}

function PipelineBlockNode({ id, data, selected }: NodeProps<PipelineCanvasNode>) {
  const { definition } = data
  const runStatus = data.runStatus
  return (
    <div className={`min-w-56 rounded-lg border bg-card shadow-sm ${selected ? 'ring-2 ring-ring' : ''}`}>
      {definition.inputs.map((port, index) => (
        <Handle key={`input-${port.name}`} type="target" position={Position.Left} id={`in:${port.name}`} style={{ top: `${((index + 1) / (definition.inputs.length + 1)) * 100}%` }} />
      ))}
      {definition.outputs.map((port, index) => (
        <Handle key={`output-${port.name}`} type="source" position={Position.Right} id={`out:${port.name}`} style={{ top: `${((index + 1) / (definition.outputs.length + 1)) * 100}%` }} />
      ))}
      <div className="flex items-start justify-between gap-3 border-b px-3 py-2">
        <div className="min-w-0">
          <p className="font-medium">{definition.name}</p>
          <p className="break-all text-xs text-muted-foreground">{id} · {definition.id}</p>
        </div>
        <div className="flex items-center gap-1">
          {runStatus && <Badge variant={runStatusVariant(runStatus)}>{runStatus}</Badge>}
          <button type="button" className="rounded px-1 text-muted-foreground hover:bg-muted hover:text-foreground" aria-label={`Remove ${definition.name}`} onClick={() => data.onRemove(id)}>×</button>
        </div>
      </div>
      <div className="flex justify-between gap-4 px-3 py-2 text-xs text-muted-foreground">
        <div>{definition.inputs.map((port) => (
          <p key={port.name}>{port.name}: {[port.data_type, ...(port.alternative_types ?? [])].map((type) => type.kind).join(' or ')}</p>
        ))}</div>
        <div className="text-right">{definition.outputs.map((port) => <p key={port.name}>{port.name}: {port.data_type.kind}</p>)}</div>
      </div>
    </div>
  )
}

function PipelineConnectionEdge({
  id,
  selected,
  sourceX,
  sourceY,
  sourcePosition,
  targetX,
  targetY,
  targetPosition,
  markerEnd,
  markerStart,
  style,
  interactionWidth,
}: EdgeProps<Edge>) {
  const { deleteElements } = useReactFlow()
  const [, labelX, labelY] = getSmoothStepPath({ sourceX, sourceY, sourcePosition, targetX, targetY, targetPosition })

  return <>
    <SmoothStepEdge
      id={id}
      sourceX={sourceX}
      sourceY={sourceY}
      sourcePosition={sourcePosition}
      targetX={targetX}
      targetY={targetY}
      targetPosition={targetPosition}
      markerEnd={markerEnd}
      markerStart={markerStart}
      style={style}
      interactionWidth={interactionWidth}
    />
    <EdgeToolbar edgeId={id} x={labelX} y={labelY} isVisible={selected} alignY="top">
      <Button
        type="button"
        size="icon-sm"
        variant="destructive"
        aria-label="Delete connection"
        title="Delete connection"
        onClick={(event) => {
          event.stopPropagation()
          void deleteElements({ edges: [{ id }] })
        }}
      >
        <Trash2 />
      </Button>
    </EdgeToolbar>
  </>
}

type ConfigInputProps = {
  name: string
  field: ConfigField
  required: boolean
  value: unknown
  files: DataFileInfo[]
  onChange: (value: unknown) => void
}

function ConfigInput({ name, field, required, value, files, onChange }: ConfigInputProps) {
  const label = field.title ?? name.replaceAll('_', ' ')
  if (field.type === 'boolean') {
    return (
      <label className="flex items-center gap-2 text-sm font-medium">
        <input type="checkbox" checked={value === true} onChange={(event) => onChange(event.target.checked)} />
        {label}
      </label>
    )
  }
  if (field.enum) {
    return (
      <label className="flex flex-col gap-1.5 text-sm font-medium">
        {label}{required ? ' *' : ''}
        <select className="h-9 rounded-md border bg-background px-3 text-sm font-normal" value={String(value ?? field.default ?? '')} onChange={(event) => onChange(event.target.value)}>
          {!required && <option value="">Choose…</option>}
          {field.enum.map((option) => <option key={String(option)} value={String(option)}>{String(option)}</option>)}
        </select>
        {field.description && <span className="text-xs font-normal text-muted-foreground">{field.description}</span>}
      </label>
    )
  }
  if (name === 'file_id' && files.length > 0) {
    return (
      <label className="flex flex-col gap-1.5 text-sm font-medium">
        {label}{required ? ' *' : ''}
        <select className="h-9 rounded-md border bg-background px-3 text-sm font-normal" value={String(value ?? '')} onChange={(event) => onChange(event.target.value)}>
          <option value="">Choose a file…</option>
          {files.map((file) => <option key={file.id} value={file.id}>{file.name}</option>)}
        </select>
        {field.description && <span className="text-xs font-normal text-muted-foreground">{field.description}</span>}
      </label>
    )
  }
  const numericUnion = !field.type && (field.anyOf?.some((option) => option.type === 'integer' || option.type === 'number') ?? false)
  const inputType = field.type === 'integer' || field.type === 'number' ? 'number' : 'text'
  const inputValue = value === undefined || value === null ? '' : String(value)
  return (
    <label className="flex flex-col gap-1.5 text-sm font-medium">
      {label}{required ? ' *' : ''}
      {field.type === 'array' ? (
        <textarea className="min-h-20 rounded-md border bg-background px-3 py-2 text-sm font-normal" value={Array.isArray(value) ? value.join(', ') : ''} onChange={(event) => onChange(event.target.value.split(',').map((part) => part.trim()).filter(Boolean))} />
      ) : (
        <input className="h-9 rounded-md border bg-background px-3 text-sm font-normal" type={inputType} value={inputValue} onChange={(event) => {
          if (inputType === 'number') onChange(event.target.value === '' ? undefined : event.target.valueAsNumber)
          else {
            const text = event.target.value
            onChange(numericUnion && text.trim() !== '' && Number.isFinite(Number(text)) ? Number(text) : text)
          }
        }} />
      )}
      {field.description && <span className="text-xs font-normal text-muted-foreground">{field.description}</span>}
    </label>
  )
}

function getConfigSchema(definition: BlockDefinition): ConfigSchema {
  const properties = definition.config_schema.properties
  const required = definition.config_schema.required
  return {
    properties: properties && typeof properties === 'object' ? properties as Record<string, ConfigField> : {},
    required: Array.isArray(required) ? required.filter((value): value is string => typeof value === 'string') : [],
  }
}

function defaultConfig(definition: BlockDefinition): Record<string, unknown> {
  const schema = getConfigSchema(definition)
  return Object.fromEntries(Object.entries(schema.properties).flatMap(([key, field]) => {
    if ('default' in field) return [[key, field.default]]
    if (field.type === 'array') return [[key, []]]
    if (field.type === 'boolean') return [[key, false]]
    if (field.enum?.length) return [[key, field.enum[0]]]
    if (schema.required.includes(key)) return [[key, field.type === 'number' || field.type === 'integer' ? undefined : '']]
    return []
  }))
}

function nextBlockId(nodes: PipelineCanvasNode[]): string {
  const used = new Set(nodes.map((node) => node.id))
  let index = nodes.length + 1
  while (used.has(`block_${index}`)) index += 1
  return `block_${index}`
}

function layoutBlocks(nodes: PipelineCanvasNode[], edges: Edge[]): Map<string, PipelineCanvasNode['position']> {
  const incoming = new Map(nodes.map((node) => [node.id, 0]))
  const outgoing = new Map(nodes.map((node) => [node.id, [] as string[]]))
  for (const { source, target } of edges) {
    if (!outgoing.has(source) || !incoming.has(target)) continue
    outgoing.get(source)?.push(target)
    incoming.set(target, (incoming.get(target) ?? 0) + 1)
  }

  const ready = nodes.filter((node) => incoming.get(node.id) === 0).map((node) => node.id)
  const ranks = new Map(ready.map((id) => [id, 0]))
  for (const id of ready) {
    for (const target of outgoing.get(id) ?? []) {
      const remaining = (incoming.get(target) ?? 0) - 1
      incoming.set(target, remaining)
      ranks.set(target, Math.max(ranks.get(target) ?? 0, (ranks.get(id) ?? 0) + 1))
      if (remaining === 0) ready.push(target)
    }
  }

  // The editor can contain cycles before validation. Keep unresolved blocks visible together.
  const unresolvedRank = ready.reduce((rank, id) => Math.max(rank, (ranks.get(id) ?? 0) + 1), 0)
  const columnWidth = nodes.reduce((width, node) => Math.max(width, node.measured?.width ?? 0), 224) + 72
  const columnBottoms = new Map<number, number>()
  return new Map(nodes.map((node) => {
    const rank = incoming.get(node.id) === 0 ? (ranks.get(node.id) ?? 0) : unresolvedRank
    const y = columnBottoms.get(rank) ?? 0
    columnBottoms.set(rank, y + (node.measured?.height ?? 130) + 48)
    return [node.id, { x: rank * columnWidth, y }]
  }))
}

function createNode(
  instance: BlockInstance,
  definition: BlockDefinition,
  index: number,
  onRemove: (id: string) => void,
  position?: { x: number; y: number } | null,
): PipelineCanvasNode {
  return {
    id: instance.id,
    type: 'pipelineBlock',
    position: position ?? { x: (index % 3) * 280, y: Math.floor(index / 3) * 190 },
    data: {
      definition,
      config: instance.config,
      onRemove,
    },
  }
}

function linkToEdge(link: Link): Edge {
  return {
    id: `${link.source.block}:${link.source.port}->${link.target.block}:${link.target.port}`,
    source: link.source.block,
    sourceHandle: `out:${link.source.port}`,
    target: link.target.block,
    targetHandle: `in:${link.target.port}`,
    type: 'pipelineConnection',
  }
}

function makeDraft(
  name: string,
  nodes: PipelineCanvasNode[],
  edges: Edge[],
  viewport: CanvasViewport | null,
): PipelineDefinition {
  const links: Link[] = edges.flatMap((edge) => {
    const sourcePort = edge.sourceHandle?.replace(/^out:/, '')
    const targetPort = edge.targetHandle?.replace(/^in:/, '')
    if (!sourcePort || !targetPort) return []
    return [{
      source: { block: edge.source, port: sourcePort },
      target: { block: edge.target, port: targetPort },
    }]
  })
  return {
    name: name.trim(),
    blocks: nodes.map((node) => ({
      id: node.id,
      block: node.data.definition.id,
      config: node.data.config,
      position: node.position,
    })),
    links,
    ...(viewport ? { viewport } : {}),
  }
}

function serializeDraft(draft: PipelineDefinition): string {
  return JSON.stringify(draft)
}

function groupBlocks(blocks: BlockDefinition[]): Array<{ label: string; blocks: BlockDefinition[] }> {
  const groups = new Map<string, BlockDefinition[]>()
  for (const block of blocks) {
    const prefix = block.id.split('.')[0]
    const label = prefix === 'data' || prefix === 'source' ? 'Data input'
      : prefix === 'features' || prefix === 'transform' ? 'Transform'
        : prefix === 'model' ? 'Models'
          : prefix === 'export' || prefix === 'sink' ? 'Outputs'
            : 'Other'
    const group = groups.get(label) ?? []
    group.push(block)
    groups.set(label, group)
  }
  return Array.from(groups, ([label, groupBlocks]) => ({ label, blocks: groupBlocks }))
}

function isConnectionCompatible(
  connection: Connection | Edge,
  nodes: PipelineCanvasNode[],
  definitions: Map<string, BlockDefinition>,
  edges: Edge[],
): boolean {
  if (!connection.source || !connection.target || !connection.sourceHandle || !connection.targetHandle) return false
  if (edges.some((edge) => edge.target === connection.target && edge.targetHandle === connection.targetHandle)) return false
  const sourceNode = nodes.find((node) => node.id === connection.source)
  const targetNode = nodes.find((node) => node.id === connection.target)
  if (!sourceNode || !targetNode) return false
  const sourceName = connection.sourceHandle.replace(/^out:/, '')
  const targetName = connection.targetHandle.replace(/^in:/, '')
  const sourcePort = definitions.get(sourceNode.data.definition.id)?.outputs.find((port) => port.name === sourceName)
  const targetPort = definitions.get(targetNode.data.definition.id)?.inputs.find((port) => port.name === targetName)
  if (sourcePort === undefined || targetPort === undefined) return false
  return [targetPort.data_type, ...(targetPort.alternative_types ?? [])]
    .some((type) => areTypesCompatible(sourcePort.data_type, type))
}

function areTypesCompatible(source: BlockDefinition['inputs'][number]['data_type'], target: BlockDefinition['inputs'][number]['data_type']): boolean {
  if (source.kind === 'any' || target.kind === 'any') return true
  return source.kind === target.kind && (source.parameters ?? []).length === (target.parameters ?? []).length &&
    (source.parameters ?? []).every((parameter, index) => {
      const targetParameter = target.parameters?.[index]
      return targetParameter !== undefined && areTypesCompatible(parameter, targetParameter)
    })
}

function runStatusVariant(status: RunStatus): 'default' | 'secondary' | 'destructive' {
  if (status === 'succeeded') return 'default'
  if (status === 'failed') return 'destructive'
  return 'secondary'
}
