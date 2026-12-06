import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { addEdge, type Connection, type Edge, type OnEdgesChange } from '@xyflow/react'
import { toast } from 'sonner'
import { api, ApiError } from '@/api/client'
import { checkRun, INVALID_BLOCK_CONFIG } from '@/lib/validation'
import {
  useBlockCatalog,
  useCancelRun,
  useDeleteDataFile,
  useDeletePipeline,
  useDeleteProject,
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
  PipelineInfo,
  RunSummary,
  ValidationIssue,
  ValidationReport,
} from '@/api/types'
import type { CanvasSelection, DialogState, PortFocus, PreviewTarget, ResourceSection, BottomTab } from '@/components/workspace/types'
import { usePanelSize } from './usePanelSize'
import { useCanvasHistory } from './useCanvasHistory'
import { defaultConfig, getConfigSchema } from '@/lib/blocks'
import { errorMessage } from '@/lib/errors'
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
  type EdgeStyle,
} from '@/lib/graph'
import { isActiveStatus } from '@/lib/run'
import { parsePipelineDefinition } from '@/lib/import'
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
  const contextQuery = useProjectContext(projectId)
  const catalogQuery = useBlockCatalog()
  const pipelineQuery = usePipeline(pipelineId ?? null)
  const live = useLiveRun(runId ?? null)

  const savePipeline = useSavePipeline(projectId)
  const { mutateAsync: deletePipeline } = useDeletePipeline(projectId)
  const { mutateAsync: deleteDataFile } = useDeleteDataFile(projectId)
  const deleteProject = useDeleteProject()
  const renameProject = useRenameProject(projectId)
  const startRun = useStartRun(projectId)
  const rerun = useRerunSnapshot(projectId)
  const [checkingDraftRun, setCheckingDraftRun] = useState(false)
  const [checkingSave, setCheckingSave] = useState(false)
  const draftActionPending = useRef(false)
  const [startingAction, setStartingAction] = useState<'saved' | 'draft' | null>(null)
  const cancelRun = useCancelRun(projectId)
  const [cancelRequestedFor, setCancelRequestedFor] = useState<string | null>(null)

  const [name, setName] = useState('New pipeline')
  const {
    nodes, edges, current: currentGraph, update: updateGraph, commit: commitGraph, reset: resetGraph,
    changeNodes: onNodesChange, undo, redo, canUndo, canRedo,
  } = useCanvasHistory()
  const onEdgesChange: OnEdgesChange<Edge> = useCallback((changes) => {
    if (changes.isEmpty()) return
    updateGraph((graph) => ({ ...graph, edges: changes.applyTo(graph.edges) }))
  }, [updateGraph])
  const [savedSnapshot, setSavedSnapshot] = useState<string | null>(null)
  const [selection, setSelection] = useState<CanvasSelection>(null)
  const [portFocus, setPortFocus] = useState<PortFocus>(null)
  const [issueFocus, setIssueFocus] = useState<{ block: string; field: string | null } | null>(null)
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
  const [edgeStyle, setEdgeStyle] = useState<EdgeStyle>(() =>
    window.localStorage.getItem('operad.workspace.edgeStyle') === 'bezier' ? 'bezier' : 'orthogonal',
  )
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
  const lastRunStatus = useRef<{ id: string; status: string } | null>(null)

  const leftPanel = usePanelSize({ key: 'operad.workspace.left', initial: 264, min: 220, max: 380 })
  const rightPanel = usePanelSize({ key: 'operad.workspace.right', initial: 320, min: 260, max: 460, invert: true })
  const bottomPanel = usePanelSize({ key: 'operad.workspace.bottom', initial: 190, min: 120, max: 460, axis: 'y', invert: true })

  const context = contextQuery.data ?? null
  const openNewPipelineDialog = useCallback(() => {
    setDialog({ kind: 'pipeline', mode: 'create', name: uniquePipelineName(context?.pipelines.map((pipeline) => pipeline.name) ?? []) })
  }, [context])
  const blocks = useMemo(() => catalogQuery.data ?? [], [catalogQuery.data])
  const definitions = useMemo(() => new Map(blocks.map((block) => [block.id, block])), [blocks])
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
  const latestDirty = useRef(dirty)
  useLayoutEffect(() => { latestDirty.current = dirty }, [dirty])
  const run = live.run
  const running = live.running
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
  const selectedNode = selection?.kind === 'node' ? displayNodes.find((node) => node.id === selection.id) ?? null : null
  const selectedEdge = selection?.kind === 'edge' ? edges.find((edge) => edge.id === selection.id) ?? null : null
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

  useEffect(() => {
    if (!dirty) return
    const handler = (event: BeforeUnloadEvent) => { event.preventDefault() }
    window.addEventListener('beforeunload', handler)
    return () => window.removeEventListener('beforeunload', handler)
  }, [dirty])

  useEffect(() => {
    if (!context || pipelineId) return
    if (context.pipelines.length === 0) return
    window.location.hash = workspaceHash(projectId, { pipeline: context.pipelines[0].id, run: runId, bottom: activeBottomTab })
  }, [context, pipelineId, projectId, runId, activeBottomTab])

  useEffect(() => {
    const target = pipelineId ?? 'new'
    if (loadedPipelineId.current === target) return
    const detail = pipelineQuery.data
    if (target !== 'new' && (!detail || pipelineQuery.isLoading || blocks.length === 0)) return
    const apply = () => {
      loadedPipelineId.current = target
      setSelection(null)
      setPortFocus(null)
      setIssueFocus(null)
      if (target === 'new' || !detail) {
        const initialName = uniquePipelineName(context?.pipelines.map((pipeline) => pipeline.name) ?? [])
        setName(initialName)
        resetGraph({ nodes: [], edges: [] })
        setSavedSnapshot(JSON.stringify({ name: initialName, blocks: [], links: [] }))
        return
      }
      setName(detail.name)
      const graph = definitionToGraph(detail.definition, blocks)
      resetGraph(graph)
      setSavedSnapshot(JSON.stringify(graphToDefinition(detail.name, graph.nodes, graph.edges)))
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
  }, [context, pipelineId, pipelineQuery.data, pipelineQuery.isLoading, blocks, dirty, runId, activeBottomTab, updateRoute, resetGraph])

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
  useEffect(() => {
    if (runStatus && !isActiveStatus(runStatus)) void refetchContext()
  }, [runStatus, refetchContext])

  const switchPipeline = useCallback((next: string, prepare?: () => void, run?: string) => {
    const go = () => {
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
  }, [dirty, updateRoute])

  const addBlock = useCallback((definition: BlockDefinition, position?: { x: number; y: number }) => {
    const id = nextBlockId(currentGraph.current.nodes, definition.id.replaceAll('.', '_'))
    const instance = { id, block: definition.id, config: defaultConfig(definition) }
    commitGraph((graph) => ({
      ...graph,
      nodes: [...graph.nodes, createNode(instance, definition, graph.nodes.length, position)],
    }))
    setSelection({ kind: 'node', id })
    setPortFocus(null)
    setRightOpen(true)
  }, [commitGraph, currentGraph])

  const updateConfig = useCallback((nodeId: string, key: string, value: unknown) => {
    commitGraph((graph) => {
      const target = graph.nodes.find((node) => node.id === nodeId)
      if (!target || sameJsonValue(target.data.config[key], value)) return graph
      const config = { ...target.data.config }
      if (value === undefined) delete config[key]
      else config[key] = value
      return {
        ...graph,
        nodes: graph.nodes.map((node) => node === target ? { ...node, data: { ...node.data, config } } : node),
      }
    })
  }, [commitGraph])

  const removeCanvasElement = useCallback((target: NonNullable<CanvasSelection>) => {
    if (target.kind === 'node') {
      commitGraph((graph) => {
        if (!graph.nodes.some((node) => node.id === target.id)) return graph
        return {
          nodes: graph.nodes.filter((node) => node.id !== target.id),
          edges: graph.edges.filter((edge) => edge.source !== target.id && edge.target !== target.id),
        }
      })
      setPortFocus((current) => current?.block === target.id ? null : current)
      setIssueFocus((current) => current?.block === target.id ? null : current)
    } else {
      commitGraph((graph) => graph.edges.some((edge) => edge.id === target.id)
        ? { ...graph, edges: graph.edges.filter((edge) => edge.id !== target.id) }
        : graph)
    }
    const remaining = currentGraph.current
    setSelection((current) => {
      if (!current) return null
      const elements = current.kind === 'node' ? remaining.nodes : remaining.edges
      return elements.some((element) => element.id === current.id) ? current : null
    })
  }, [commitGraph, currentGraph])

  const removeSelection = useCallback(() => {
    if (!selection) return
    removeCanvasElement(selection)
    setSelection(null)
    setPortFocus(null)
  }, [selection, removeCanvasElement])

  const duplicateSelection = useCallback(() => {
    const nodes = currentGraph.current.nodes
    const selectedNode = selection?.kind === 'node' ? nodes.find((node) => node.id === selection.id) : undefined
    if (!selectedNode) return
    const id = nextBlockId(nodes, selectedNode.id)
    const { definition, config } = selectedNode.data
    const copy = createNode(
      { id, block: definition.id, config: structuredClone(config) },
      definition,
      nodes.length,
      { x: selectedNode.position.x + 40, y: selectedNode.position.y + 40 },
    )
    commitGraph((graph) => ({ ...graph, nodes: [...graph.nodes, copy] }))
    setSelection({ kind: 'node', id })
    setPortFocus(null)
  }, [selection, commitGraph, currentGraph])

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

  function toggleEdgeStyle() {
    const next: EdgeStyle = edgeStyle === 'bezier' ? 'orthogonal' : 'bezier'
    setEdgeStyle(next)
    window.localStorage.setItem('operad.workspace.edgeStyle', next)
  }

  async function persistDraft(redirect: boolean, issues: ValidationIssue[]): Promise<string | null> {
    const errors = issues.filter(
      (issue) => issue.severity === 'error' && issue.code !== INVALID_BLOCK_CONFIG,
    )
    if (errors.length > 0) {
      setDialog({ kind: 'validation', issues: errors })
      setSelection(null)
      setPortFocus(null)
      showBottom()
      updateRoute({ bottom: 'issues' })
      return null
    }
    const currentId = pipelineId && pipelineId !== 'new' ? pipelineId : null
    const payload = { name: name.trim(), definition: draft }
    try {
      const saved = await savePipeline.mutateAsync({ id: currentId, data: payload })
      const active = activeDraftContext.current
      if (active.projectId !== projectId || active.pipelineId !== pipelineId) return null
      setSavedSnapshot(JSON.stringify(payload.definition))
      if (!currentId && redirect && active === draftContext) {
        loadedPipelineId.current = saved.id
        updateRoute({ pipeline: saved.id })
      }
      showNotice('success', 'Pipeline saved.')
      return saved.id
    } catch (err) {
      showNotice('error', errorMessage(err, 'Could not save the pipeline'), 'save-pipeline')
      return null
    }
  }

  async function saveDraft() {
    if (draftActionPending.current || dialog?.kind === 'run-warning') return
    draftActionPending.current = true
    setCheckingSave(true)
    try {
      const { issues } = await api.pipelines.validate(draft)
      if (activeDraftContext.current !== draftContext) return
      await persistDraft(true, issues)
    } catch (err) {
      if (activeDraftContext.current === draftContext) {
        showNotice('error', errorMessage(err, 'Could not validate the pipeline'), 'save-pipeline')
      }
    } finally {
      draftActionPending.current = false
      setCheckingSave(false)
    }
  }

  function reportRunStartFailure(error: unknown) {
    if (activeDraftContext.current !== draftContext) return
    if (error instanceof ApiError && error.issues.length > 0) {
      setRunRejection({ draft: draftContext, report: { valid: false, issues: error.issues } })
      showBottom()
      updateRoute({ bottom: 'issues' })
      return
    }
    showNotice('error', errorMessage(error, 'Could not start the run'), 'start-run')
  }

  async function proceedWithRun() {
    setStartingAction('saved')
    try {
      setRunRejection(null)
      // Both the direct and warning-confirmed paths have already validated this draft.
      const savedId = await persistDraft(false, [])
      if (!savedId || activeDraftContext.current !== draftContext) return
      try {
        const started = await startRun.mutateAsync({ pipeline_id: savedId })
        if (activeDraftContext.current !== draftContext) return
        showBottom()
        updateRoute({ pipeline: savedId, run: started.run_id, bottom: 'logs' })
      } catch (err) {
        reportRunStartFailure(err)
      }
    } finally {
      setStartingAction(null)
    }
  }

  async function runDraft() {
    setStartingAction('draft')
    try {
      setRunRejection(null)
      const started = await startRun.mutateAsync({
        definition: draft,
        project_id: projectId,
        draft_pipeline_id: pipelineId && pipelineId !== 'new' ? pipelineId : undefined,
      })
      if (activeDraftContext.current !== draftContext) return
      showBottom()
      updateRoute({ run: started.run_id, bottom: 'logs' })
    } catch (err) {
      reportRunStartFailure(err)
    } finally {
      setStartingAction(null)
    }
  }

  async function validateAndRun(saveFirst: boolean) {
    if (draftActionPending.current || savePipeline.isPending || startRun.isPending || running || dialog) return
    draftActionPending.current = true
    setStartingAction(saveFirst ? 'saved' : 'draft')
    setCheckingDraftRun(true)
    try {
      // The debounced report can still describe the previous canvas.
      const decision = await checkRun(
        () => api.pipelines.validate(draft),
        saveFirst,
      )
      if (activeDraftContext.current !== draftContext) return
      if (decision.kind === 'blocked') {
        let savedId: string | null = null
        if (decision.saveDraft) {
          savedId = await persistDraft(false, decision.issues)
          if (activeDraftContext.current !== draftContext) return
        }
        setDialog({ kind: 'validation', issues: decision.issues })
        setSelection(null)
        setPortFocus(null)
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
        setDialog({
          kind: 'run-warning',
          issues: decision.issues,
          draft: !saveFirst,
          onConfirm: () => {
            if (activeDraftContext.current !== draftContext) {
              showNotice('error', 'The pipeline changed. Start the run again to check the current draft.')
              return
            }
            void runCheckedDraft(saveFirst)
          },
        })
        return
      }
      if (saveFirst) await proceedWithRun()
      else await runDraft()
    } catch (err) {
      if (activeDraftContext.current === draftContext) {
        showNotice('error', errorMessage(err, 'Could not validate the pipeline'), saveFirst ? 'start-run' : 'run-draft')
      }
    } finally {
      draftActionPending.current = false
      setStartingAction(null)
      setCheckingDraftRun(false)
    }
  }

  async function runCheckedDraft(saveFirst: boolean) {
    if (draftActionPending.current) return
    draftActionPending.current = true
    setCheckingDraftRun(true)
    try {
      if (saveFirst) await proceedWithRun()
      else await runDraft()
    } finally {
      draftActionPending.current = false
      setCheckingDraftRun(false)
    }
  }

  const startRunFlow = () => void validateAndRun(true)
  const startDraftRunFlow = () => void validateAndRun(false)

  async function cancelActive() {
    if (!runId) return
    try {
      const cancelledRun = await cancelRun.mutateAsync(runId)
      setCancelRequestedFor(runId)
      showNotice('success', cancelledRun.status === 'cancelled' ? 'Run cancelled.' : 'Cancellation requested.')
    } catch (err) {
      setCancelRequestedFor(null)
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
          loadedPipelineId.current = null
          setSavedSnapshot(null)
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
          const graph = definitionToGraph(copy.definition, blocks)
          loadedPipelineId.current = copy.id
          setName(copy.name)
          resetGraph(graph)
          clearSelection()
          setSavedSnapshot(JSON.stringify(graphToDefinition(copy.name, graph.nodes, graph.edges)))
          updateRoute({ pipeline: copy.id, run: null })
        } catch (err) {
          showNotice('error', errorMessage(err, 'Could not duplicate the pipeline'), 'duplicate-pipeline')
        }
      })()
      return
    }
    if (action === 'export') {
      const blob = new Blob([JSON.stringify(draft, null, 2)], { type: 'application/json' })
      const url = URL.createObjectURL(blob)
      const anchor = document.createElement('a')
      anchor.href = url
      anchor.download = `${name.trim() || 'pipeline'}.json`
      anchor.click()
      URL.revokeObjectURL(url)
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
    clearSelection()
    setRightOpen(true)
    updateRoute({ pipeline: 'new', run: selectedRun, ...(selectedRun ? { bottom: 'logs' } : {}) })
  }

  function importDefinition(definition: PipelineDefinition) {
    loadDraft(definition, uniquePipelineName(context?.pipelines.map((pipeline) => pipeline.name) ?? [], definition.name), null)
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
      name: `${artifact.kind} ${artifact.block}`,
      artifactKind: artifact.kind,
    })
    showBottom()
    updateRoute({ bottom: 'preview' })
  }, [showBottom, updateRoute])

  const openRun = useCallback((runSummary: RunSummary) => {
    if (runSummary.pipeline_id && runSummary.pipeline_id !== pipelineId) {
      switchPipeline(runSummary.pipeline_id, showBottom, runSummary.id)
      return
    }
    showBottom()
    updateRoute({ run: runSummary.id, bottom: 'logs' })
  }, [pipelineId, showBottom, switchPipeline, updateRoute])

  async function renamePipeline(pipeline: PipelineInfo, nextName: string) {
    if (pipeline.id === pipelineId) {
      setName(nextName)
      await savePipeline.mutateAsync({ id: pipeline.id, data: { name: nextName, definition: draft } })
      setSavedSnapshot(JSON.stringify({ ...draft, name: nextName }))
      return
    }
    const detail = await api.pipelines.get(pipeline.id)
    await savePipeline.mutateAsync({ id: pipeline.id, data: { name: nextName, definition: detail.definition } })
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
  }, [currentGraph])

  function newPipeline(nextName: string) {
    switchPipeline('new', () => {
      setDialog(null)
      loadedPipelineId.current = 'new'
      setName(nextName.trim() || uniquePipelineName(context?.pipelines.map((pipeline) => pipeline.name) ?? []))
      resetGraph({ nodes: [], edges: [] })
      clearSelection()
      setSavedSnapshot(null)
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

  const select = useCallback((next: CanvasSelection) => {
    setSelection(next)
    setPortFocus(null)
    setIssueFocus(null)
  }, [])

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
        if (selection) { setSelection(null); setPortFocus(null) }
        else if (bottomOpen) setBottomOpen(false)
        return
      }
      if ((key === 'delete' || key === 'backspace') && !modifier && selection && !dialog) {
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
    definitions,
    draft,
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
    edgeStyle,
    canUndo,
    canRedo,
    canUseArtifact,
    nodeCount: nodes.length,
    edgeCount: edges.length,
    saving: checkingSave || savePipeline.isPending,
    starting: checkingDraftRun || startRun.isPending,
    startingAction,
    cancelling: cancelRun.isPending || (runId !== null && cancelRequestedFor === runId),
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
    removeCanvasElement,
    duplicateSelection,
    applyLayout,
    undoCanvas: () => changeHistory('undo'),
    redoCanvas: () => changeHistory('redo'),
    toggleEdgeStyle,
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
    openImportDialog: () => setDialog({ kind: 'import' }),
    closeDialog: () => setDialog(null),
    renameProjectByName: (nextName: string) => renameProject.mutateAsync(nextName).then(() => undefined),
    cancelRuns: (runs: RunSummary[]) => Promise.all(runs.map((item) => cancelRun.mutateAsync(item.id))).then(() => undefined),
  }
}

export type WorkspaceController = ReturnType<typeof useWorkspaceController>
