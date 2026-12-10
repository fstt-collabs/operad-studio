import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { addEdge, type Connection, type Edge, type OnEdgesChange } from '@xyflow/react'
import { useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { api, ApiError } from '@/api/client'
import { checkRun, INVALID_BLOCK_CONFIG } from '@/lib/validation'
import {
  useBlockCatalog,
  useCancelRun,
  useDeleteDataFile,
  useDeletePipeline,
  useDeleteProject,
  useMcpStatus,
  usePipeline,
  useProjectContext,
  useRenameProject,
  useRerunSnapshot,
  useRunDefinition,
  useSavePipeline,
  useStartRun,
} from '@/api/hooks'
import { useLiveRun } from '@/api/useLiveRun'
import type {
  ArtifactInfo,
  BlockDefinition,
  DataFileInfo,
  PipelineDefinition,
  PipelineDetail,
  PipelineInfo,
  RunSummary,
  ValidationIssue,
  ValidationReport,
} from '@/api/types'
import type { CanvasElement, DialogState, PortFocus, PreviewTarget, ResourceSection, BottomTab } from '@/components/workspace/types'
import { usePanelSize } from './usePanelSize'
import { settingsQueryKey, useAppSettings } from '@/lib/preferences'
import type { EdgeStyle } from '@/lib/graph'
import { useCanvasHistory } from './useCanvasHistory'
import { defaultConfig, getConfigSchema, updateBlockConfig } from '@/lib/blocks'
import { errorMessage } from '@/lib/errors'
import { downloadBlob } from '@/lib/files'
import { formatName, formatProjectName } from '@/lib/format'
import {
  createNode,
  decorateNodes,
  definitionToGraph,
  graphToDefinition,
  isConnectionCompatible,
  layoutGraph,
  nextBlockId,
  samePipelineGraph,
  styleEdges,
  uniquePipelineName,
} from '@/lib/graph'
import { isActiveStatus } from '@/lib/run'
import { parsePipelineDefinition, serializePipelineDefinition } from '@/lib/import'
import { sameJsonValue } from '@/lib/json'

export type WorkspaceProps = {
  projectId: string
  pipelineId?: string
  runId?: string
  bottomTab?: BottomTab
}

function workspaceHash(projectId: string, options: { pipeline?: string | null; run?: string | null; bottom?: BottomTab }): string {
  const params = new URLSearchParams()
  if (options.pipeline) params.set('pipeline', options.pipeline)
  if (options.run) params.set('run', options.run)
  if (options.bottom && options.bottom !== 'logs') params.set('bottom', options.bottom)
  const query = params.toString()
  return `#/projects/${encodeURIComponent(projectId)}${query ? `?${query}` : ''}`
}

export function useWorkspaceController({ projectId, pipelineId, runId, bottomTab }: WorkspaceProps) {
  const mcp = useMcpStatus()
  const agentCanWrite = !mcp.unavailable && !!mcp.data && mcp.data.write + mcp.data.destructive > 0
  const contextQuery = useProjectContext(projectId, agentCanWrite)
  const catalogQuery = useBlockCatalog()
  const pipelineQuery = usePipeline(pipelineId ?? null)
  const [rememberedRuns, setRememberedRuns] = useState(() => new Map<string, string>())
  const rememberRun = useCallback((key: string, id: string) => {
    setRememberedRuns((previous) => previous.get(key) === id ? previous : new Map(previous).set(key, id))
  }, [])
  const savedPipelineId = pipelineId && pipelineId !== 'new' ? pipelineId : null
  const pipelineRuns = useMemo(() => savedPipelineId
    ? contextQuery.data?.runs.filter((item) => item.pipeline_id === savedPipelineId) ?? []
    : [], [contextQuery.data?.runs, savedPipelineId])
  const rememberedRunId = rememberedRuns.get(JSON.stringify([projectId, savedPipelineId]))
  // A ?run= parameter naming a run outside this pipeline (or unknown) must
  // not blank the workspace; fall back to the remembered/latest run.
  const urlRunCandidates = savedPipelineId ? pipelineRuns : contextQuery.data?.runs ?? []
  const urlRunId = runId && urlRunCandidates.some((item) => item.id === runId) ? runId : undefined
  const selectedRunId = urlRunId ?? (savedPipelineId ? rememberedRunId : undefined)
    ?? pipelineRuns.find((item) => isActiveStatus(item.status))?.id ?? pipelineRuns[0]?.id ?? null
  const live = useLiveRun(selectedRunId)

  const savePipeline = useSavePipeline(projectId)
  const { mutateAsync: deletePipeline } = useDeletePipeline(projectId)
  const { mutateAsync: deleteDataFile } = useDeleteDataFile(projectId)
  const deleteProject = useDeleteProject()
  const renameProject = useRenameProject(projectId)
  const startRun = useStartRun(projectId)
  const rerun = useRerunSnapshot(projectId)
  const pendingActions = useRef(new Map<string, 'save' | 'saved' | 'draft'>())
  const [actions, setActions] = useState(() => new Map(pendingActions.current))
  const actionKey = JSON.stringify([projectId, pipelineId ?? 'new'])
  const action = actions.get(actionKey)
  const cancelRun = useCancelRun(projectId)
  const [cancelRequestedFor, setCancelRequestedFor] = useState<string | null>(null)

  const [name, setName] = useState('New pipeline')
  const {
    nodes, edges, current: currentGraph, update: updateGraph, commit: commitGraph, reset: resetHistory,
    changeNodes, undo, redo, canUndo, canRedo,
  } = useCanvasHistory()
  const [savedSnapshot, setSavedSnapshot] = useState<string | null>(null)
  const [savedRevision, setSavedRevision] = useState<string | null>(null)
  const clipboard = useRef<{ definition: PipelineDefinition; offset: number } | null>(null)
  const [portFocus, setPortFocus] = useState<PortFocus>(null)
  const [issueFocus, setIssueFocus] = useState<{ block: string; field: string | null } | null>(null)
  const clearIssueFocus = useCallback(() => {
    setPortFocus(null)
    setIssueFocus(null)
  }, [])
  const setSelection = useCallback((target: CanvasElement | null) => {
    updateGraph((graph) => ({
      nodes: graph.nodes.map((node) => {
        const selected = target?.kind === 'node' && target.id === node.id
        return Boolean(node.selected) === selected ? node : { ...node, selected }
      }),
      edges: graph.edges.map((edge) => {
        const selected = target?.kind === 'edge' && target.id === edge.id
        return Boolean(edge.selected) === selected ? edge : { ...edge, selected }
      }),
    }))
  }, [updateGraph])
  const onNodesChange: typeof changeNodes = useCallback((changes) => {
    changeNodes(changes)
    if (changes.getByType('select').length) clearIssueFocus()
  }, [changeNodes, clearIssueFocus])
  const onEdgesChange: OnEdgesChange<Edge> = useCallback((changes) => {
    if (changes.isEmpty()) return
    updateGraph((graph) => ({ ...graph, edges: changes.applyTo(graph.edges) }))
    if (changes.getByType('select').length) clearIssueFocus()
  }, [updateGraph, clearIssueFocus])
  const [section, setSection] = useState<ResourceSection>('pipelines')
  const [leftOpen, setLeftOpen] = useState(() => window.innerWidth >= 900)
  const [dialog, setDialog] = useState<DialogState>(null)
  const [validation, setValidation] = useState<ValidationReport | null>(null)
  const [validating, setValidating] = useState(false)
  const [validationError, setValidationError] = useState<string | null>(null)
  const [preview, setPreview] = useState<PreviewTarget>(null)
  const [rightOpen, setRightOpen] = useState(() => window.innerWidth >= 900)
  const [bottomOpen, setBottomOpen] = useState(true)
  const [bottomCollapsed, setBottomCollapsed] = useState(false)
  const [graphResetId, setGraphResetId] = useState(0)
  const resetGraph = useCallback((graph: Parameters<typeof resetHistory>[0]) => {
    resetHistory(graph)
    setGraphResetId((id) => id + 1)
  }, [resetHistory])
  const { data: appSettings } = useAppSettings()
  const edgeStyle = appSettings?.edge_style ?? 'orthogonal'
  const canvasSwitchBehavior = appSettings?.pipeline_switch_view ?? 'fit'
  const displayEdges = useMemo(() => styleEdges(edges, edgeStyle), [edges, edgeStyle])
  const activeBottomTab: BottomTab = bottomTab ?? 'logs'
  const openRenamePipelineDialog = useCallback((pipeline: PipelineInfo) => {
    setDialog({ kind: 'pipeline', mode: 'rename', pipeline, name: pipeline.name })
  }, [])
  const openUploadDialog = useCallback(() => setDialog({ kind: 'upload' }), [])

  const showBottom = useCallback(() => {
    setBottomOpen(true)
    setBottomCollapsed(false)
  }, [])
  const hideBottom = useCallback(() => setBottomOpen(false), [])
  const toggleBottomCollapsed = useCallback(() => setBottomCollapsed((collapsed) => !collapsed), [])

  const loadedPipelineId = useRef<string | null>(null)
  const pipelineReady = loadedPipelineId.current === (pipelineId ?? 'new')
  const lastRunStatus = useRef<{ id: string; status: string } | null>(null)

  const leftPanel = usePanelSize({ key: 'operad.workspace.left', initial: 264, min: 220, max: 380 })
  const rightPanel = usePanelSize({ key: 'operad.workspace.right', initial: 320, min: 260, max: 460, invert: true })
  const bottomPanel = usePanelSize({ key: 'operad.workspace.bottom', initial: 190, min: 120, max: 460, axis: 'y', invert: true })

  const context = contextQuery.data ?? null
  const openNewPipelineDialog = useCallback(() => {
    setDialog({ kind: 'pipeline', mode: 'create', name: uniquePipelineName(context?.pipelines.map((pipeline) => pipeline.name) ?? []) })
  }, [context])
  const blocks = useMemo(() => catalogQuery.data ?? [], [catalogQuery.data])
  const libraryBlocks = useMemo(() => blocks.filter((block) => !block.hidden_from_library), [blocks])
  const definitions = useMemo(() => new Map(blocks.map((block) => [block.id, block])), [blocks])
  const versionChanges = useMemo(() => nodes.flatMap((node) => {
    const current = definitions.get(node.data.definition.id)
    const recorded = node.data.blockVersion
    return current && current.version !== recorded
      ? [{ id: node.id, name: current.name, recorded, current: current.version }]
      : []
  }), [nodes, definitions])
  const draft = useMemo(() => graphToDefinition(name, nodes, edges), [name, nodes, edges])
  const draftSnapshot = useMemo(() => JSON.stringify(draft), [draft])
  const draftContext = useMemo(() => ({ projectId, pipelineId, draftSnapshot }), [projectId, pipelineId, draftSnapshot])
  const activeDraftContext = useRef(draftContext)
  const [runRejection, setRunRejection] = useState<{
    draft: typeof draftContext
    report: ValidationReport
  } | null>(null)
  useLayoutEffect(() => {
    activeDraftContext.current = draftContext
  }, [draftContext])
  const dirty = savedSnapshot === null || draftSnapshot !== savedSnapshot
  const savedDetail = pipelineQuery.data
  const pipelineChanged = Boolean(pipelineReady && savedRevision && savedDetail && savedDetail.updated_at !== savedRevision)
  const pipelineDeleted = pipelineReady && pipelineQuery.error instanceof ApiError && pipelineQuery.error.status === 404
  const latestDirty = useRef(dirty)
  useLayoutEffect(() => { latestDirty.current = dirty }, [dirty])
  const run = live.run
  const running = live.running
  const pipelineRunning = pipelineRuns.some((item) =>
    isActiveStatus(item.id === run?.id ? run.status : item.status),
  ) || Boolean(running && run?.pipeline_id === savedPipelineId && (savedPipelineId || pipelineId === 'new'))
  const runDefinition = useRunDefinition(run?.id ?? null)
  const savedPipelineAtRun = run?.pipeline_id && run.pipeline_id === pipelineId && !dirty &&
    pipelineQuery.data?.id === pipelineId && run.started_at &&
    Date.parse(pipelineQuery.data.updated_at) <= Date.parse(run.started_at)
  const runMatchesCanvas = useMemo(() => runDefinition.data
    ? samePipelineGraph(draft, runDefinition.data)
    : runDefinition.data === null && Boolean(savedPipelineAtRun), [runDefinition.data, draft, savedPipelineAtRun])
  const canFocusRunBlock = useCallback(
    (block: string) => Boolean(runMatchesCanvas) && nodes.some((node) => node.id === block),
    [runMatchesCanvas, nodes],
  )
  const runStartReport = runRejection?.draft === draftContext ? runRejection.report : null
  const visibleReport = runStartReport ?? validation
  const visibleIssues = useMemo(() => visibleReport?.issues ?? [], [visibleReport])

  const displayNodes = useMemo(() => decorateNodes(nodes, runMatchesCanvas ? run?.blocks ?? [] : []), [nodes, run?.blocks, runMatchesCanvas])
  const selection = useMemo(() => [
    ...nodes.filter((node) => node.selected).map((node): CanvasElement => ({ kind: 'node', id: node.id })),
    ...edges.filter((edge) => edge.selected).map((edge): CanvasElement => ({ kind: 'edge', id: edge.id })),
  ], [nodes, edges])
  const selectedNodeIds = selection.filter((target) => target.kind === 'node')
  const selectedEdgeIds = selection.filter((target) => target.kind === 'edge')
  const selectedNode = selectedNodeIds.length === 1
    ? displayNodes.find((node) => node.id === selectedNodeIds[0].id) ?? null
    : null
  const selectedEdge = selectedNodeIds.length === 0 && selectedEdgeIds.length === 1
    ? edges.find((edge) => edge.id === selectedEdgeIds[0].id) ?? null
    : null
  const selectedSlotGroup = selectedEdge && typeof selectedEdge.data?.slot === 'string'
    ? edges.filter((edge) => typeof edge.data?.slot === 'string'
      && edge.target === selectedEdge.target && edge.targetHandle === selectedEdge.targetHandle)
    : null
  const selectedSlot = selectedEdge && selectedSlotGroup
    ? { position: selectedSlotGroup.indexOf(selectedEdge) + 1, count: selectedSlotGroup.length }
    : undefined
  const canUseArtifact = selectedNode !== null && 'artifact_id' in getConfigSchema(selectedNode.data.definition).properties

  const updateRoute = useCallback((patch: { pipeline?: string | null; run?: string | null; bottom?: BottomTab }) => {
    const nextPipeline = patch.pipeline === undefined ? pipelineId ?? null : patch.pipeline
    const nextRun = patch.run === undefined ? runId ?? null : patch.run
    const nextBottom = patch.bottom ?? activeBottomTab
    window.location.hash = workspaceHash(projectId, { pipeline: nextPipeline, run: nextRun, bottom: nextBottom })
  }, [projectId, pipelineId, runId, activeBottomTab])

  const showNotice = useCallback((tone: 'error' | 'success', text: string, id?: string) => {
    const options = id ? { id } : undefined
    if (tone === 'error') toast.error(text, options)
    else toast.success(text, options)
  }, [])
  const queryClient = useQueryClient()
  const edgeStyleSaving = useRef(false)
  const toggleEdgeStyle = useCallback(() => {
    // Serialize toggles: a late failure must not roll back over a newer,
    // already-saved choice.
    if (!appSettings || edgeStyleSaving.current) return
    edgeStyleSaving.current = true
    const previous = appSettings
    const edge_style: EdgeStyle = previous.edge_style === 'bezier' ? 'orthogonal' : 'bezier'
    const next = { ...previous, edge_style }
    queryClient.setQueryData(settingsQueryKey, next)
    void api.settings.update(next)
      .catch((error: unknown) => {
        if (sameJsonValue(queryClient.getQueryData(settingsQueryKey), next)) {
          queryClient.setQueryData(settingsQueryKey, previous)
        }
        showNotice('error', errorMessage(error, 'Could not save connection style.'), 'connection-style')
      })
      .finally(() => { edgeStyleSaving.current = false })
  }, [appSettings, queryClient, showNotice])

  useEffect(() => {
    if (!dirty) return
    const handler = (event: BeforeUnloadEvent) => { event.preventDefault() }
    window.addEventListener('beforeunload', handler)
    return () => window.removeEventListener('beforeunload', handler)
  }, [dirty])

  const recentlyDeletedPipeline = useRef<string | null>(null)
  useEffect(() => {
    if (!context || pipelineId) return
    const deletedId = recentlyDeletedPipeline.current
    if (deletedId && !context.pipelines.some((item) => item.id === deletedId)) {
      recentlyDeletedPipeline.current = null
    }
    // The context can still be the pre-delete cache; never auto-open the
    // pipeline that was just deleted.
    const next = context.pipelines.find((item) => item.id !== recentlyDeletedPipeline.current)
    if (!next) return
    window.location.hash = workspaceHash(projectId, { pipeline: next.id, run: runId, bottom: activeBottomTab })
  }, [context, pipelineId, projectId, runId, activeBottomTab])

  const loadSavedPipeline = useCallback((detail: PipelineDetail) => {
    loadedPipelineId.current = detail.id
    clearIssueFocus()
    setName(detail.name)
    const graph = definitionToGraph(detail.definition, blocks)
    resetGraph(graph)
    setSavedSnapshot(JSON.stringify(graphToDefinition(detail.name, graph.nodes, graph.edges)))
    setSavedRevision(detail.updated_at)
  }, [blocks, clearIssueFocus, resetGraph])

  useLayoutEffect(() => {
    const target = pipelineId ?? 'new'
    if (loadedPipelineId.current === target) return
    const detail = pipelineQuery.data
    if (target !== 'new' && (!detail || pipelineQuery.isLoading || blocks.length === 0)) return
    const apply = () => {
      if (target !== 'new' && detail) {
        loadSavedPipeline(detail)
        return
      }
      loadedPipelineId.current = target
      clearIssueFocus()
      const initialName = uniquePipelineName(context?.pipelines.map((pipeline) => pipeline.name) ?? [])
      setName(initialName)
      resetGraph({ nodes: [], edges: [] })
      setSavedSnapshot(JSON.stringify({ name: initialName, blocks: [], links: [] }))
      setSavedRevision(null)
    }
    if (dirty && loadedPipelineId.current !== null) {
      const previousPipeline = loadedPipelineId.current
      setDialog({
        kind: 'confirm',
        title: 'Unsaved changes',
        message: 'This pipeline has unsaved changes. Discard them and open the other pipeline?',
        confirmLabel: 'Discard changes',
        onConfirm: apply,
        onCancel: () => {
          loadedPipelineId.current = previousPipeline
          updateRoute({ pipeline: previousPipeline, run: runId, bottom: activeBottomTab })
        },
      })
      return
    }
    apply()
  }, [context, pipelineId, pipelineQuery.data, pipelineQuery.isLoading, blocks, dirty, runId, activeBottomTab, updateRoute, resetGraph, clearIssueFocus, loadSavedPipeline])

  function loadLatestPipeline() {
    if (!savedDetail || !pipelineChanged || action) return
    if (dirty) {
      setDialog({
        kind: 'confirm',
        title: 'Load the saved pipeline?',
        message: 'This will discard your unsaved canvas changes. To keep them, cancel and duplicate the pipeline first.',
        confirmLabel: 'Discard and load',
        onConfirm: () => loadSavedPipeline(savedDetail),
      })
      return
    }
    loadSavedPipeline(savedDetail)
  }

  useEffect(() => {
    let cancelled = false
    const timer = window.setTimeout(() => {
      setValidating(true)
      void api.pipelines.validate({ name: draft.name, blocks: draft.blocks, links: draft.links })
        .then((report) => {
          if (cancelled) return
          setValidation(report)
          setValidationError(null)
        })
        .catch((err: unknown) => {
          if (cancelled) return
          setValidation(null)
          setValidationError(errorMessage(err, 'Validation request failed.'))
        })
        .finally(() => {
          if (!cancelled) setValidating(false)
        })
    }, 350)
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [draft])

  useEffect(() => {
    if (!run) return
    const previous = lastRunStatus.current
    if (previous?.id === run.id && previous.status !== 'failed' && run.status === 'failed') {
      toast.error(`Run failed: ${formatName(run.pipeline)}`, { id: `run-${run.id}` })
    }
    lastRunStatus.current = { id: run.id, status: run.status }
  }, [run])

  const runStatus = run?.status
  const refetchContext = contextQuery.refetch
  const previousAgentCanWrite = useRef(agentCanWrite)
  useEffect(() => {
    if (previousAgentCanWrite.current !== agentCanWrite) {
      previousAgentCanWrite.current = agentCanWrite
      void refetchContext()
    }
  }, [agentCanWrite, refetchContext])
  useEffect(() => {
    if (runStatus && !isActiveStatus(runStatus)) void refetchContext()
  }, [run?.id, runStatus, refetchContext])

  const switchPipeline = useCallback((next: string, prepare?: () => void, run?: string) => {
    const go = () => {
      if (runId && savedPipelineId && (pipelineRuns.some((item) => item.id === runId) || live.run?.pipeline_id === savedPipelineId)) {
        rememberRun(JSON.stringify([projectId, savedPipelineId]), runId)
      }
      loadedPipelineId.current = null
      prepare?.()
      updateRoute({ pipeline: next, run: run ?? null, ...(run ? { bottom: 'logs' } : {}) })
    }
    if (!dirty) {
      go()
      return
    }
    setDialog({
      kind: 'confirm',
      title: 'Unsaved changes',
      message: 'This pipeline has unsaved changes. Discard them and open the other pipeline?',
      confirmLabel: 'Discard changes',
      onConfirm: go,
    })
  }, [dirty, live.run?.pipeline_id, pipelineRuns, projectId, rememberRun, runId, savedPipelineId, updateRoute])

  const addBlock = useCallback((definition: BlockDefinition, position?: { x: number; y: number }) => {
    const id = nextBlockId(currentGraph.current.nodes, definition.id.replaceAll('.', '_'))
    const instance = { id, block: definition.id, block_version: definition.version, config: defaultConfig(definition) }
    commitGraph((graph) => ({
      ...graph,
      nodes: [...graph.nodes, createNode(instance, definition, graph.nodes.length, position)],
    }))
    setSelection({ kind: 'node', id })
    clearIssueFocus()
    setRightOpen(true)
  }, [commitGraph, currentGraph, setSelection, clearIssueFocus])

  const updateConfig = useCallback((nodeId: string, key: string, value: unknown) => {
    commitGraph((graph) => {
      const target = graph.nodes.find((node) => node.id === nodeId)
      if (!target || sameJsonValue(target.data.config[key], value)) return graph
      const config = updateBlockConfig(getConfigSchema(target.data.definition), target.data.config, key, value)
      return {
        ...graph,
        nodes: graph.nodes.map((node) => node === target ? { ...node, data: { ...node.data, config } } : node),
      }
    })
  }, [commitGraph])

  const removeCanvasElements = useCallback((targets: readonly CanvasElement[]) => {
    const nodeIds = new Set(targets.filter((target) => target.kind === 'node').map((target) => target.id))
    const edgeIds = new Set(targets.filter((target) => target.kind === 'edge').map((target) => target.id))
    commitGraph((graph) => {
      const nodes = graph.nodes.filter((node) => !nodeIds.has(node.id))
      const edges = graph.edges.filter((edge) =>
        !edgeIds.has(edge.id) && !nodeIds.has(edge.source) && !nodeIds.has(edge.target))
      return nodes.length === graph.nodes.length && edges.length === graph.edges.length ? graph : { nodes, edges }
    })
    setPortFocus((current) => current && nodeIds.has(current.block) ? null : current)
    setIssueFocus((current) => current && nodeIds.has(current.block) ? null : current)
  }, [commitGraph])

  const removeSelection = useCallback(() => {
    removeCanvasElements(selection)
  }, [selection, removeCanvasElements])

  const getCopy = useCallback((targets: readonly CanvasElement[]) => {
    const ids = new Set(targets.filter((target) => target.kind === 'node').map((target) => target.id))
    const nodes = currentGraph.current.nodes.filter((node) => ids.has(node.id))
    if (!nodes.length) return null
    const edges = currentGraph.current.edges.filter((edge) => ids.has(edge.source) && ids.has(edge.target))
    return graphToDefinition('', nodes, edges)
  }, [currentGraph])

  const insertCopy = useCallback((definition: PipelineDefinition, offset: number) => {
    if (definition.blocks.some((block) => !definitions.has(block.block))) return
    commitGraph((graph) => {
      const used = graph.nodes.map(({ id }) => ({ id }))
      const ids = new Map<string, string>()
      const copies = definition.blocks.map((block) => {
        const id = nextBlockId(used, block.id)
        used.push({ id })
        ids.set(block.id, id)
        return {
          ...block,
          id,
          config: structuredClone(block.config),
          position: { x: (block.position?.x ?? 0) + offset, y: (block.position?.y ?? 0) + offset },
        }
      })
      const links = definition.links.flatMap(({ source, target }) => {
        const sourceId = ids.get(source.block)
        const targetId = ids.get(target.block)
        return sourceId && targetId
          ? [{ source: { ...source, block: sourceId }, target: { ...target, block: targetId } }]
          : []
      })
      const copy = definitionToGraph({ ...definition, blocks: copies, links }, blocks)
      return {
        nodes: [
          ...graph.nodes.map((node) => node.selected ? { ...node, selected: false } : node),
          ...copy.nodes.map((node) => ({ ...node, selected: true })),
        ],
        edges: [...graph.edges.map((edge) => edge.selected ? { ...edge, selected: false } : edge), ...copy.edges],
      }
    })
    clearIssueFocus()
  }, [blocks, definitions, commitGraph, clearIssueFocus])

  const copyCanvasElements = useCallback((targets: readonly CanvasElement[]) => {
    const definition = getCopy(targets)
    if (!definition) return
    clipboard.current = { definition: structuredClone(definition), offset: 40 }
    showNotice('success', 'Copied to the canvas clipboard.', 'canvas-copy')
  }, [getCopy, showNotice])

  const duplicateSelection = useCallback(() => {
    const definition = getCopy(selection)
    if (definition) insertCopy(definition, 40)
  }, [getCopy, insertCopy, selection])

  function applyLayout() {
    commitGraph((graph) => {
      const positions = layoutGraph(graph.nodes, graph.edges)
      const next = graph.nodes.map((node) => {
        const position = positions.get(node.id)
        return position && (position.x !== node.position.x || position.y !== node.position.y)
          ? { ...node, position }
          : node
      })
      return next.some((node, index) => node !== graph.nodes[index]) ? { ...graph, nodes: next } : graph
    })
  }

  function changeHistory(action: 'undo' | 'redo') {
    const changed = action === 'undo' ? undo() : redo()
    if (!changed) return
    clearSelection()
  }

  async function persistDraft(redirect: boolean, issues: ValidationIssue[]): Promise<string | null> {
    const errors = issues.filter(
      (issue) => issue.severity === 'error' && issue.code !== INVALID_BLOCK_CONFIG,
    )
    if (errors.length > 0) {
      setDialog({ kind: 'validation', issues: errors })
      clearSelection()
      showBottom()
      updateRoute({ bottom: 'issues' })
      return null
    }
    const currentId = pipelineId && pipelineId !== 'new' ? pipelineId : null
    const payload = { name: name.trim(), definition: draft }
    if (pipelineDeleted) {
      showNotice('error', 'The saved pipeline was deleted. Duplicate your draft to keep it.', 'save-pipeline')
      return null
    }
    if (currentId && (!savedRevision || pipelineChanged)) {
      showNotice('error', 'The saved pipeline changed. Load the latest version or duplicate your draft.', 'save-pipeline')
      return null
    }
    try {
      const saved = await savePipeline.mutateAsync(currentId && savedRevision
        ? { id: currentId, data: payload, revision: savedRevision }
        : { id: null, data: payload })
      const active = activeDraftContext.current
      if (active.projectId === projectId && active.pipelineId === pipelineId &&
          loadedPipelineId.current === (pipelineId ?? 'new')) {
        setSavedSnapshot(JSON.stringify(payload.definition))
        setSavedRevision(saved.updated_at)
        // Adopt the new ID even if the draft changed while saving: the
        // saved snapshot above keeps those edits dirty, but staying on
        // "new" would create a duplicate on the next save.
        if (!currentId && redirect) {
          loadedPipelineId.current = saved.id
          updateRoute({ pipeline: saved.id })
        }
        showNotice('success', 'Pipeline saved.')
      }
      return saved.id
    } catch (err) {
      if (currentId && err instanceof ApiError && (err.status === 412 || err.status === 404)) {
        void pipelineQuery.refetch()
        showNotice('error', err.status === 412
          ? 'The saved pipeline changed. Load the latest version or duplicate your draft.'
          : 'The saved pipeline was deleted. Duplicate your draft to keep it.', 'save-pipeline')
        return null
      }
      showNotice('error', errorMessage(err, 'Could not save the pipeline'), 'save-pipeline')
      return null
    }
  }

  function beginDraftAction(action: 'save' | 'saved' | 'draft') {
    if (pendingActions.current.has(actionKey)) return false
    pendingActions.current.set(actionKey, action)
    setActions(new Map(pendingActions.current))
    return true
  }

  function finishDraftAction() {
    pendingActions.current.delete(actionKey)
    setActions(new Map(pendingActions.current))
  }

  async function saveDraft() {
    if (loadedPipelineId.current !== (pipelineId ?? 'new') || dialog?.kind === 'run-warning' || !beginDraftAction('save')) return
    try {
      const { issues } = await api.pipelines.validate(draft)
      if (activeDraftContext.current !== draftContext) return
      await persistDraft(true, issues)
    } catch (err) {
      if (activeDraftContext.current === draftContext) {
        showNotice('error', errorMessage(err, 'Could not validate the pipeline'), 'save-pipeline')
      }
    } finally {
      finishDraftAction()
    }
  }

  function adoptSavedDraft(savedId: string | null) {
    if (!savedId || savedPipelineId || loadedPipelineId.current !== 'new') return
    const [path, query] = window.location.hash.split('?')
    const params = new URLSearchParams(query)
    if (path !== workspaceHash(projectId, {}) || params.get('pipeline') !== (pipelineId ?? null)) return
    loadedPipelineId.current = savedId
    params.set('pipeline', savedId)
    window.location.hash = `${path}?${params}`
  }

  function reportRunStartFailure(error: unknown, isCurrent: boolean) {
    if (isCurrent && error instanceof ApiError && error.issues.length > 0) {
      setRunRejection({ draft: draftContext, report: { valid: false, issues: error.issues } })
      showBottom()
      updateRoute({ bottom: 'issues' })
      return
    }
    showNotice('error', `${formatName(name)}: ${errorMessage(error, 'Could not start the run')}`, `start-run-${actionKey}`)
  }

  async function submitRun(saveFirst: boolean, isCurrent: () => boolean) {
    let savedId: string | null = null
    try {
      if (!isCurrent()) return
      setRunRejection(null)
      savedId = saveFirst ? await persistDraft(false, []) : null
      if (saveFirst && !savedId) return
      if (!isCurrent()) {
        showNotice('error', 'The pipeline changed. Start the run again to check the current draft.')
        return
      }
      const started = await startRun.mutateAsync(savedId ? { pipeline_id: savedId } : {
        definition: draft,
        project_id: projectId,
        draft_pipeline_id: pipelineId && pipelineId !== 'new' ? pipelineId : undefined,
      })
      const destination = savedId ?? savedPipelineId
      if (destination) rememberRun(JSON.stringify([projectId, destination]), started.run_id)
      if (isCurrent()) {
        // Adopt a just-created pipeline before routing to it, so the load
        // effect does not treat it as fresh and wipe undo history/selection.
        if (savedId) loadedPipelineId.current = savedId
        showBottom()
        updateRoute({ pipeline: savedId ?? undefined, run: started.run_id, bottom: 'logs' })
      } else {
        showNotice('success', `Run submitted: ${formatName(name)}`)
      }
    } catch (err) {
      reportRunStartFailure(err, isCurrent())
    } finally {
      adoptSavedDraft(savedId)
    }
  }

  async function validateAndRun(saveFirst: boolean) {
    if (pipelineRunning || dialog || loadedPipelineId.current !== (pipelineId ?? 'new')) return
    if (!beginDraftAction(saveFirst ? 'saved' : 'draft')) return
    const route = window.location.hash
    const isCurrent = () => window.location.hash === route && activeDraftContext.current === draftContext
    try {
      // The debounced report can still describe the previous canvas.
      const decision = await checkRun(
        () => api.pipelines.validate(draft),
        saveFirst,
      )
      if (decision.kind === 'blocked') {
        if (!isCurrent()) return
        const savedId = decision.saveDraft ? await persistDraft(false, decision.issues) : null
        if (!isCurrent()) {
          adoptSavedDraft(savedId)
          showNotice('error', `Run blocked by validation: ${formatName(name)}`, `start-run-${actionKey}`)
          return
        }
        setDialog({ kind: 'validation', issues: decision.issues })
        clearSelection()
        showBottom()
        if (savedId && (!pipelineId || pipelineId === 'new')) {
          loadedPipelineId.current = savedId
          updateRoute({ pipeline: savedId, bottom: 'issues' })
        } else {
          updateRoute({ bottom: 'issues' })
        }
        return
      }
      if (decision.kind === 'warning') {
        if (!isCurrent()) {
          showNotice('error', `Run needs warning confirmation: ${formatName(name)}`, `start-run-${actionKey}`)
          return
        }
        setDialog({
          kind: 'run-warning',
          issues: decision.issues,
          draft: !saveFirst,
          onConfirm: () => {
            if (!isCurrent()) {
              showNotice('error', 'The pipeline changed. Start the run again to check the current draft.')
              return
            }
            if (beginDraftAction(saveFirst ? 'saved' : 'draft')) {
              void submitRun(saveFirst, isCurrent).finally(finishDraftAction)
            }
          },
        })
        return
      }
      await submitRun(saveFirst, isCurrent)
    } catch (err) {
      showNotice('error', `${formatName(name)}: ${errorMessage(err, 'Could not validate the pipeline')}`, `start-run-${actionKey}`)
    } finally {
      finishDraftAction()
    }
  }

  const startRunFlow = () => void validateAndRun(true)
  const startDraftRunFlow = () => void validateAndRun(false)

  async function cancelActive() {
    if (!run || !running) return
    const id = run.id
    setCancelRequestedFor(id)
    try {
      const cancelledRun = await cancelRun.mutateAsync(id)
      showNotice('success', cancelledRun.status === 'cancelled' ? 'Run cancelled.' : 'Cancellation requested.')
    } catch (err) {
      setCancelRequestedFor((current) => current === id ? null : current)
      showNotice('error', errorMessage(err, 'Could not cancel the run'), 'cancel-run')
    }
  }

  const activeRunsFor = useCallback((savedPipelineId?: string): RunSummary[] => {
    return (context?.runs ?? []).filter((item) =>
      isActiveStatus(item.status) && (!savedPipelineId || item.pipeline_id === savedPipelineId),
    )
  }, [context?.runs])

  const requestDeletePipeline = useCallback((pipeline: PipelineInfo) => {
    setDialog({
      kind: 'confirm',
      title: 'Delete pipeline',
      message: `Delete “${formatName(pipeline.name)}”? This cannot be undone.`,
      confirmLabel: 'Delete pipeline',
      activeRuns: activeRunsFor(pipeline.id),
      onConfirm: async () => {
        await deletePipeline(pipeline.id)
        if (pipeline.id === pipelineId) {
          recentlyDeletedPipeline.current = pipeline.id
          loadedPipelineId.current = null
          setSavedSnapshot(null)
          setSavedRevision(null)
          updateRoute({ pipeline: null, run: null })
        }
      },
    })
  }, [activeRunsFor, deletePipeline, pipelineId, updateRoute])

  function handleOverflow(action: 'import' | 'duplicate' | 'export' | 'delete' | 'settings') {
    if (action === 'import') {
      setDialog({ kind: 'import' })
      return
    }
    if (action === 'duplicate') {
      const sourceRoute = window.location.hash
      void (async () => {
        try {
          const copy = await savePipeline.mutateAsync({
            id: null,
            data: { name: uniquePipelineName(context?.pipelines.map((pipeline) => pipeline.name) ?? [], `${name.trim()} copy`), definition: draft },
          })
          showNotice('success', 'Pipeline duplicated.')
          if (window.location.hash !== sourceRoute || activeDraftContext.current !== draftContext) return
          loadSavedPipeline(copy)
          updateRoute({ pipeline: copy.id, run: null })
        } catch (err) {
          showNotice('error', errorMessage(err, 'Could not duplicate the pipeline'), 'duplicate-pipeline')
        }
      })()
      return
    }
    if (action === 'export') {
      const exportName = draft.name || 'Pipeline'
      const data = serializePipelineDefinition({ ...draft, name: exportName })
      downloadBlob(new Blob([data], { type: 'application/json' }), `${exportName}.json`)
      return
    }
    if (action === 'delete') {
      const pipeline = context?.pipelines.find((item) => item.id === pipelineId)
      if (pipeline) {
        requestDeletePipeline(pipeline)
        return
      }
    }
    setDialog({ kind: 'settings' })
  }

  function loadDraft(definition: PipelineDefinition, draftName: string, selectedRun: string | null) {
    const graph = definitionToGraph(definition, blocks)
    loadedPipelineId.current = 'new'
    setName(draftName)
    resetGraph(graph)
    setSavedSnapshot(null)
    setSavedRevision(null)
    clearSelection()
    clearIssueFocus()
    setRightOpen(true)
    updateRoute({ pipeline: 'new', run: selectedRun, ...(selectedRun ? { bottom: 'logs' } : {}) })
  }

  function importDefinition(definition: PipelineDefinition) {
    loadDraft(definition, uniquePipelineName(context?.pipelines.map((pipeline) => pipeline.name) ?? [], definition.name), null)
  }

  function recordCurrentBlockVersions() {
    const target = activeDraftContext.current
    setDialog({
      kind: 'confirm',
      title: 'Record current block versions?',
      message: 'Review the affected blocks’ settings and results first. This marks the current versions as reviewed without changing any settings or connections. Save the pipeline to keep the change.',
      confirmLabel: 'Record versions',
      onConfirm: () => {
        if (activeDraftContext.current !== target) return
        const versions = new Map(versionChanges.map((change) => [change.id, change.current]))
        commitGraph((graph) => ({
          ...graph,
          nodes: graph.nodes.map((node) => {
            const version = versions.get(node.id)
            return version ? { ...node, data: { ...node.data, blockVersion: version } } : node
          }),
        }))
      },
    })
  }

  async function openRunSnapshot(snapshotRunId: string) {
    const route = window.location.hash
    try {
      const definition = snapshotRunId === run?.id && runDefinition.data
        ? runDefinition.data
        : (await api.runs.snapshot(snapshotRunId)).definition
      if (window.location.hash !== route) return
      const validated = parsePipelineDefinition(JSON.stringify(definition), blocks)
      const open = () => {
        if (window.location.hash === route) loadDraft(validated, validated.name, snapshotRunId)
      }
      if (latestDirty.current) {
        setDialog({
          kind: 'confirm',
          title: 'Unsaved changes',
          message: 'Discard the current edits and reopen the recorded pipeline?',
          confirmLabel: 'Reopen snapshot',
          onConfirm: open,
        })
      } else {
        open()
      }
    } catch (error) {
      if (window.location.hash === route) showNotice('error', errorMessage(error, 'Could not open the snapshot'))
    }
  }

  async function rerunSnapshot(snapshotRunId: string) {
    if (rerun.isPending) return
    const route = window.location.hash
    try {
      const started = await rerun.mutateAsync(snapshotRunId)
      const source = context?.runs.find((item) => item.id === snapshotRunId) ?? (run?.id === snapshotRunId ? run : null)
      if (source?.pipeline_id) rememberRun(JSON.stringify([projectId, source.pipeline_id]), started.run_id)
      if (window.location.hash !== route) return
      showBottom()
      updateRoute({ run: started.run_id, bottom: 'logs' })
    } catch (error) {
      if (window.location.hash === route) showNotice('error', errorMessage(error, 'Could not rerun the snapshot'))
    }
  }

  const openPipeline = useCallback((id: string) => {
    if (id === pipelineId) return
    switchPipeline(id)
  }, [pipelineId, switchPipeline])

  const openFile = useCallback((file: DataFileInfo) => {
    setPreview({ kind: 'file', id: file.id, name: file.name })
    showBottom()
    updateRoute({ bottom: 'preview' })
  }, [showBottom, updateRoute])

  const previewArtifact = useCallback((artifact: ArtifactInfo) => {
    setPreview({
      kind: 'artifact',
      id: artifact.id,
      name: artifact.filename ?? `${artifact.kind} ${artifact.block}`,
      artifactKind: artifact.kind,
    })
    showBottom()
    updateRoute({ bottom: 'preview' })
  }, [showBottom, updateRoute])

  const openRun = useCallback((runSummary: RunSummary) => {
    if (runSummary.pipeline_id && runSummary.pipeline_id !== pipelineId) {
      switchPipeline(runSummary.pipeline_id, () => {
        rememberRun(JSON.stringify([projectId, runSummary.pipeline_id]), runSummary.id)
        showBottom()
      }, runSummary.id)
      return
    }
    if (runSummary.pipeline_id) rememberRun(JSON.stringify([projectId, runSummary.pipeline_id]), runSummary.id)
    showBottom()
    updateRoute({ run: runSummary.id, bottom: 'logs' })
  }, [pipelineId, projectId, rememberRun, showBottom, switchPipeline, updateRoute])

  async function renamePipeline(pipeline: PipelineInfo, nextName: string) {
    // Always rename against the stored definition: renaming the open
    // pipeline must not silently persist unsaved canvas edits, and the
    // local name only changes once the save has succeeded.
    const detail = await api.pipelines.get(pipeline.id)
    const saved = await savePipeline.mutateAsync({
      id: pipeline.id,
      data: { name: nextName, definition: detail.definition },
      revision: detail.updated_at,
    })
    // Adopt a rename only if the open graph was based on the renamed revision.
    if (loadedPipelineId.current === pipeline.id && detail.updated_at === savedRevision) {
      setName(nextName)
      const graph = definitionToGraph(saved.definition, blocks)
      setSavedSnapshot(JSON.stringify(graphToDefinition(nextName, graph.nodes, graph.edges)))
      setSavedRevision(saved.updated_at)
    }
  }

  const requestDeleteFile = useCallback((file: DataFileInfo) => {
    setDialog({
      kind: 'confirm',
      title: 'Delete data file',
      message: `Delete “${file.name}” and its stored bytes? This cannot be undone.`,
      confirmLabel: 'Delete file',
      activeRuns: activeRunsFor(),
      onConfirm: () => deleteDataFile(file.id),
    })
  }, [activeRunsFor, deleteDataFile])

  function requestDeleteProject() {
    setDialog({
      kind: 'confirm',
      title: 'Delete project',
      message: `Delete “${context ? formatProjectName(context.project.name) : projectId}”, all its pipelines, files and runs? This cannot be undone.`,
      confirmLabel: 'Delete project',
      activeRuns: activeRunsFor(),
      onConfirm: async () => {
        await deleteProject.mutateAsync(projectId)
        window.location.hash = '#/projects'
      },
    })
  }

  const selectedNodeId = selectedNode?.id
  const useArtifactId = useCallback((id: string) => {
    if (canUseArtifact && selectedNodeId !== undefined) {
      updateConfig(selectedNodeId, 'artifact_id', id)
      showNotice('success', 'Artifact id added to the selected block.')
      return
    }
    showNotice('error', 'Select a block that accepts an artifact id first.', 'artifact-id')
  }, [canUseArtifact, selectedNodeId, showNotice, updateConfig])

  const focusIssue = useCallback((issue: ValidationIssue) => {
    if (!issue.block || !currentGraph.current.nodes.some((node) => node.id === issue.block)) return
    setSelection({ kind: 'node', id: issue.block })
    setPortFocus(issue.port ? { block: issue.block, port: issue.port, side: issue.side ?? 'input' } : null)
    const field = issue.field_path?.[0]
    setIssueFocus({ block: issue.block, field: typeof field === 'string' ? field : null })
    setRightOpen(true)
  }, [currentGraph, setSelection])

  function newPipeline(nextName: string) {
    switchPipeline('new', () => {
      setDialog(null)
      loadedPipelineId.current = 'new'
      setName(nextName.trim() || uniquePipelineName(context?.pipelines.map((pipeline) => pipeline.name) ?? []))
      resetGraph({ nodes: [], edges: [] })
      clearSelection()
      setSavedSnapshot(null)
      setSavedRevision(null)
    })
  }

  function connect(connection: Connection) {
    commitGraph((graph) => {
      const current = graph.edges
      if (!isConnectionCompatible(connection, graph.nodes, definitions, current)) return graph
      const target = graph.nodes.find((node) => node.id === connection.target)
      const port = target?.data.definition.inputs.find((input) => `in:${input.name}` === connection.targetHandle)
      const slot = port?.repeatable ? crypto.randomUUID() : null
      const next = port && slot
        ? [...current, {
          ...connection,
          id: `slot:${connection.target}:${port.name}:${slot}`,
          data: { slot },
        }]
        : addEdge(connection, current)
      return { ...graph, edges: next }
    })
  }

  const moveSlot = useCallback((id: string, neighborId: string) => {
    commitGraph((graph) => {
      const current = graph.edges
      const index = current.findIndex((edge) => edge.id === id)
      const neighbor = current.findIndex((edge) => edge.id === neighborId)
      if (index < 0 || neighbor < 0 || index === neighbor) return graph
      const next = [...current]
      next[index] = current[neighbor]
      next[neighbor] = current[index]
      return { ...graph, edges: next }
    })
  }, [commitGraph])

  const select = useCallback((next: CanvasElement | null) => {
    setSelection(next)
    clearIssueFocus()
  }, [setSelection, clearIssueFocus])

  function clearSelection() {
    select(null)
  }

  function browseBlocks() {
    clearSelection()
    setRightOpen(true)
  }

  useEffect(() => {
    function handleKey(event: KeyboardEvent) {
      const target = event.target
      if (target instanceof Element && target.closest('input, textarea, select, [contenteditable]:not([contenteditable="false"]), [role="textbox"]')) return
      const modifier = event.metaKey || event.ctrlKey
      const key = event.key.toLowerCase()
      if (!dialog && modifier && !event.altKey && !event.shiftKey && !currentGraph.current.nodes.some((node) => node.dragging)) {
        const hasBlocks = selection.some((element) => element.kind === 'node')
        if (key === 'c' && hasBlocks && !window.getSelection()?.toString()) {
          event.preventDefault()
          copyCanvasElements(selection)
          return
        }
        const copied = clipboard.current
        if (key === 'v' && copied) {
          event.preventDefault()
          insertCopy(copied.definition, copied.offset)
          copied.offset += 40
          return
        }
        if (key === 'd' && hasBlocks) {
          event.preventDefault()
          duplicateSelection()
          return
        }
      }
      if (modifier && key === 'k') { event.preventDefault(); setDialog({ kind: 'command' }); return }
      if (!dialog && modifier && !event.altKey && (key === 'z' || key === 'y')) {
        event.preventDefault()
        changeHistory(key === 'y' || event.shiftKey ? 'redo' : 'undo')
        return
      }
      if (modifier && key === 's') { event.preventDefault(); void saveDraft(); return }
      if (modifier && key === 'enter') { event.preventDefault(); void startDraftRunFlow(); return }
      if (modifier && key === 'b') { event.preventDefault(); setLeftOpen((open) => !open); return }
      if (modifier && key === 'i') { event.preventDefault(); setRightOpen((open) => !open); return }
      if (modifier && key === 'j') { event.preventDefault(); if (bottomOpen) setBottomOpen(false); else showBottom(); return }
      if (modifier && event.shiftKey && key === 'm') { event.preventDefault(); showBottom(); updateRoute({ bottom: 'issues' }); return }
      if (key === '?' && !modifier) { event.preventDefault(); setDialog({ kind: 'shortcuts' }); return }
      if (key === 'escape' && !modifier && !dialog) {
        if (selection.length) clearSelection()
        else if (bottomOpen) setBottomOpen(false)
        return
      }
      if ((key === 'delete' || key === 'backspace') && !modifier && selection.length && !dialog && !currentGraph.current.nodes.some((node) => node.dragging)) {
        event.preventDefault()
        removeSelection()
      }
    }
    window.addEventListener('keydown', handleKey)
    return () => window.removeEventListener('keydown', handleKey)
  })

  return {
    contextQuery,
    context,
    projectId,
    pipelineId: pipelineId ?? null,
    blocks,
    libraryBlocks,
    definitions,
    draft,
    versionChanges,
    recordCurrentBlockVersions,
    edges: displayEdges,
    dirty,
    run,
    running,
    live: live.live && running,
    connecting: live.connecting,
    validation: visibleReport,
    visibleIssues,
    validating: !runStartReport && validating,
    validationError: runStartReport ? null : validationError,
    displayNodes,
    selectedNode,
    selectedEdge,
    selectedSlot,
    selection,
    portFocus,
    issueFocus: issueFocus?.block === selectedNode?.id ? issueFocus : null,
    preview,
    dialog,
    section,
    name,
    leftOpen,
    rightOpen,
    bottomOpen,
    bottomCollapsed,
    activeBottomTab,
    canvasSwitchBehavior,
    edgeStyle,
    toggleEdgeStyle,
    graphResetId,
    canUndo,
    canRedo,
    canUseArtifact,
    nodeCount: nodes.length,
    edgeCount: edges.length,
    pipelineReady,
    pipelineLoadError: pipelineQuery.isError,
    pipelineChanged,
    pipelineDeleted,
    loadLatestPipeline,
    saving: action === 'save',
    starting: action === 'saved' || action === 'draft',
    startingAction: action === 'saved' || action === 'draft' ? action : null,
    pipelineRunning,
    cancelling: selectedRunId !== null && cancelRequestedFor === selectedRunId,
    leftPanel,
    rightPanel,
    bottomPanel,
    setName,
    setSection,
    setLeftOpen,
    setRightOpen,
    toggleBottomCollapsed,
    hideBottom,
    showBottom,
    updateRoute,
    onNodesChange,
    onEdgesChange,
    connect,
    moveSlot,
    select,
    clearSelection,
    browseBlocks,
    addBlock,
    updateConfig,
    removeSelection,
    removeCanvasElements,
    copyCanvasElements,
    duplicateSelection,
    applyLayout,
    undoCanvas: () => changeHistory('undo'),
    redoCanvas: () => changeHistory('redo'),
    saveDraft,
    startRunFlow,
    startDraftRunFlow,
    cancelActive,
    requestDeletePipeline,
    requestDeleteFile,
    requestDeleteProject,
    handleOverflow,
    importDefinition,
    openPipeline,
    openFile,
    previewArtifact,
    openRun,
    renamePipeline,
    useArtifactId,
    focusIssue,
    canFocusRunBlock,
    snapshotReady: Boolean(runDefinition.data),
    snapshotLoadError: runDefinition.isError,
    openRunSnapshot,
    rerunSnapshot,
    rerunningSnapshot: rerun.isPending,
    newPipeline,
    openNewPipelineDialog,
    openRenamePipelineDialog,
    openUploadDialog,
    openCommandDialog: () => setDialog({ kind: 'command' }),
    openShortcutsDialog: () => setDialog({ kind: 'shortcuts' }),
    openImportDialog: (file?: File) => setDialog({ kind: 'import', file }),
    closeDialog: () => setDialog(null),
    renameProjectByName: (nextName: string) => renameProject.mutateAsync(nextName).then(() => undefined),
    cancelRuns: (runs: RunSummary[]) => Promise.all(runs.map((item) => cancelRun.mutateAsync(item.id))).then(() => undefined),
  }
}

export type WorkspaceController = ReturnType<typeof useWorkspaceController>
