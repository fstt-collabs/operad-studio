import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties } from 'react'
import { addEdge, useEdgesState, useNodesState, type Connection, type Edge } from '@xyflow/react'
import { ChevronUp, PanelRight } from 'lucide-react'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { api } from '../../api/client'
import {
  useBlockCatalog,
  useCancelRun,
  useDeleteDataFile,
  useDeletePipeline,
  useDeleteProject,
  usePipeline,
  useProjectContext,
  useRenameProject,
  useRun,
  useSavePipeline,
  useStartRun,
} from '../../api/hooks'
import type {
  ArtifactInfo,
  BlockDefinition,
  DataFileInfo,
  PipelineDefinition,
  PipelineInfo,
  RunSummary,
  ValidationIssue,
  ValidationReport,
} from '../../api/types'
import { defaultConfig, getConfigSchema } from '../../lib/blocks'
import { errorMessage } from '../../lib/errors'
import { isActiveStatus } from '../../lib/run'
import { issueSignature, issueText } from '../../lib/validation'
import {
  createNode,
  decorateNodes,
  definitionToGraph,
  styleEdges,
  type EdgeStyle,
  graphToDefinition,
  layoutGraph,
  nextBlockId,
  uniquePipelineName,
  type CanvasNode,
} from '../../lib/graph'
import { useHealth } from '../../hooks/useHealth'
import { BuildSidebar } from './BuildSidebar'
import { BottomPanel } from './BottomPanel'
import { PipelineCanvas } from './PipelineCanvas'
import { ResourceSidebar } from './ResourceSidebar'
import { WorkspaceRail, WorkspaceStatusBar, WorkspaceTopBar, type OverflowAction } from './WorkspaceChrome'
import { WorkspaceDialogs } from './WorkspaceDialogs'
import { usePanelSize } from './usePanelSize'
import type { BottomTab, CanvasSelection, DialogState, PortFocus, PreviewTarget, ResourceSection } from './types'
import './workspace.css'

type Props = {
  projectId: string
  pipelineId?: string
  runId?: string
  bottomTab?: BottomTab
}

function workspaceHash(projectId: string, options: { pipeline?: string | null; run?: string | null; bottom?: BottomTab }): string {
  const params = new URLSearchParams()
  const pipeline = options.pipeline === undefined ? undefined : options.pipeline
  if (pipeline) params.set('pipeline', pipeline)
  if (options.run) params.set('run', options.run)
  if (options.bottom && options.bottom !== 'logs') params.set('bottom', options.bottom)
  const query = params.toString()
  return `#/projects/${encodeURIComponent(projectId)}${query ? `?${query}` : ''}`
}

export function ProjectWorkspace({ projectId, pipelineId, runId, bottomTab }: Props) {
  const contextQuery = useProjectContext(projectId)
  const catalogQuery = useBlockCatalog()
  const selectedPipelineId = pipelineId ?? null
  const pipelineQuery = usePipeline(selectedPipelineId)
  const runQuery = useRun(runId ?? null)
  const { health, offline } = useHealth()

  const savePipeline = useSavePipeline(projectId)
  const deletePipeline = useDeletePipeline(projectId)
  const deleteDataFile = useDeleteDataFile(projectId)
  const deleteProject = useDeleteProject()
  const renameProject = useRenameProject(projectId)
  const startRun = useStartRun(projectId)
  const cancelRun = useCancelRun(projectId)

  const [name, setName] = useState('New pipeline')
  const [nodes, setNodes, onNodesChange] = useNodesState<CanvasNode>([])
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([])
  const [savedSnapshot, setSavedSnapshot] = useState<string | null>(null)
  const [selection, setSelection] = useState<CanvasSelection>(null)
  const [portFocus, setPortFocus] = useState<PortFocus>(null)
  const [previousPositions, setPreviousPositions] = useState<Map<string, { x: number; y: number }> | null>(null)
  const [section, setSection] = useState<ResourceSection>('pipelines')
  const [leftOpen, setLeftOpen] = useState(() => window.innerWidth >= 900)
  const [dialog, setDialog] = useState<DialogState>(null)
  const [validation, setValidation] = useState<ValidationReport | null>(null)
  const [validating, setValidating] = useState(false)
  const [preview, setPreview] = useState<PreviewTarget>(null)
  const [rightOpen, setRightOpen] = useState(() => window.innerWidth >= 900)
  const [bottomOpen, setBottomOpen] = useState(true)
  const [bottomCollapsed, setBottomCollapsed] = useState(false)
  const [edgeStyle, setEdgeStyle] = useState<EdgeStyle>(() =>
    window.localStorage.getItem('operad.workspace.edgeStyle') === 'bezier' ? 'bezier' : 'orthogonal',
  )
  const activeBottomTab: BottomTab = bottomTab ?? 'logs'

  function showBottom() {
    setBottomOpen(true)
    setBottomCollapsed(false)
  }

  const loadedPipelineId = useRef<string | null>(null)
  const validationRequest = useRef(0)
  const notifiedIssues = useRef<Set<string>>(new Set())
  const lastRunStatus = useRef<{ id: string; status: string } | null>(null)

  const leftPanel = usePanelSize({ key: 'operad.workspace.left', initial: 264, min: 220, max: 380 })
  const rightPanel = usePanelSize({ key: 'operad.workspace.right', initial: 320, min: 260, max: 460, invert: true })
  const bottomPanel = usePanelSize({ key: 'operad.workspace.bottom', initial: 190, min: 120, max: 460, axis: 'y', invert: true })

  const context = contextQuery.data ?? null
  const blocks = useMemo(() => catalogQuery.data ?? [], [catalogQuery.data])
  const definitions = useMemo(() => new Map(blocks.map((block) => [block.id, block])), [blocks])
  const draft = useMemo(() => graphToDefinition(name, nodes, edges), [name, nodes, edges])
  const dirty = savedSnapshot === null || JSON.stringify(draft) !== savedSnapshot
  const run = runQuery.data ?? null
  const running = run ? isActiveStatus(run.status) : false
  const noBlocksIssue = validation?.issues.find((issue) => issue.code === 'no_blocks') ?? null
  const visibleIssues = useMemo(() => validation?.issues ?? [], [validation])

  const displayNodes = useMemo(() => decorateNodes(nodes, run?.blocks ?? []), [nodes, run?.blocks])
  const selectedNode = selection?.kind === 'node' ? displayNodes.find((node) => node.id === selection.id) ?? null : null
  const selectedEdge = selection?.kind === 'edge' ? edges.find((edge) => edge.id === selection.id) ?? null : null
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
      setPreviousPositions(null)
      if (target === 'new' || !detail) {
        const initialName = uniquePipelineName(context?.pipelines.map((pipeline) => pipeline.name) ?? [])
        setName(initialName)
        setNodes([])
        setEdges([])
        setSavedSnapshot(JSON.stringify({ name: initialName, blocks: [], links: [] }))
        return
      }
      setName(detail.name)
      const graph = definitionToGraph(detail.definition, blocks)
      setNodes(graph.nodes)
      setEdges(styleEdges(graph.edges, edgeStyle))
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
  }, [context, pipelineId, pipelineQuery.data, pipelineQuery.isLoading, blocks, dirty, edgeStyle, runId, activeBottomTab, updateRoute, setEdges, setNodes])

  useEffect(() => {
    const requestId = ++validationRequest.current
    const timer = window.setTimeout(() => {
      setValidating(true)
      void api.pipelines.validate({ name: draft.name, blocks: draft.blocks, links: draft.links })
        .then((report) => {
          if (validationRequest.current !== requestId) return
          setValidation(report)
          toast.dismiss('validation-failed')
        })
        .catch((err: unknown) => {
          if (validationRequest.current !== requestId) return
          setValidation(null)
          toast.error(errorMessage(err, 'Could not validate the pipeline'), { id: 'validation-failed' })
        })
        .finally(() => {
          if (validationRequest.current === requestId) setValidating(false)
        })
    }, 350)
    return () => window.clearTimeout(timer)
  }, [draft])

  useEffect(() => {
    const issues = validation?.issues ?? []
    const signatures = new Set(issues.map(issueSignature))
    for (const issue of issues) {
      const signature = issueSignature(issue)
      if (notifiedIssues.current.has(signature)) continue
      const options = { id: `issue-${signature}` }
      if (issue.severity === 'error') toast.error(issueText(issue), options)
      else toast.warning(issueText(issue), options)
    }
    notifiedIssues.current = signatures
  }, [validation])

  useEffect(() => {
    if (!run) return
    const previous = lastRunStatus.current
    if (previous?.id === run.id && previous.status !== 'failed' && run.status === 'failed') {
      toast.error(`Run failed: ${run.pipeline}`, { id: `run-${run.id}` })
    }
    lastRunStatus.current = { id: run.id, status: run.status }
  }, [run])

  const runStatus = run?.status
  const refetchContext = contextQuery.refetch
  useEffect(() => {
    if (runStatus && !isActiveStatus(runStatus)) void refetchContext()
  }, [runStatus, refetchContext])

  function switchPipeline(next: string, prepare?: () => void) {
    const go = () => {
      loadedPipelineId.current = null
      prepare?.()
      updateRoute({ pipeline: next, run: null })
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
  }

  function addBlock(definition: BlockDefinition, position?: { x: number; y: number }) {
    const id = nextBlockId(nodes)
    const instance = { id, block: definition.id, config: defaultConfig(definition) }
    setNodes((current) => [...current, createNode(instance, definition, current.length, position)])
    setSelection({ kind: 'node', id })
    setPortFocus(null)
    setRightOpen(true)
  }

  function updateConfig(nodeId: string, key: string, value: unknown) {
    setNodes((current) => current.map((node) => {
      if (node.id !== nodeId) return node
      const config = { ...node.data.config }
      if (value === undefined) delete config[key]
      else config[key] = value
      return { ...node, data: { ...node.data, config } }
    }))
  }

  function removeSelection() {
    if (!selection) return
    if (selection.kind === 'node') {
      setNodes((current) => current.filter((node) => node.id !== selection.id))
      setEdges((current) => current.filter((edge) => edge.source !== selection.id && edge.target !== selection.id))
    } else {
      setEdges((current) => current.filter((edge) => edge.id !== selection.id))
    }
    setSelection(null)
    setPortFocus(null)
  }

  function duplicateSelection() {
    if (!selectedNode) return
    const id = nextBlockId(nodes)
    const copy: CanvasNode = {
      ...selectedNode,
      id,
      position: { x: selectedNode.position.x + 40, y: selectedNode.position.y + 40 },
      data: {
        definition: selectedNode.data.definition,
        config: { ...selectedNode.data.config },
      },
    }
    setNodes((current) => [...current, copy])
    setSelection({ kind: 'node', id })
    setPortFocus(null)
  }

  function applyLayout() {
    setPreviousPositions(new Map(nodes.map((node) => [node.id, node.position])))
    const positions = layoutGraph(nodes, edges)
    setNodes((current) => current.map((node) => ({ ...node, position: positions.get(node.id) ?? node.position })))
  }

  function undoLayout() {
    if (!previousPositions) return
    setNodes((current) => current.map((node) => ({ ...node, position: previousPositions.get(node.id) ?? node.position })))
    setPreviousPositions(null)
  }

  function toggleEdgeStyle() {
    const next: EdgeStyle = edgeStyle === 'bezier' ? 'orthogonal' : 'bezier'
    setEdgeStyle(next)
    window.localStorage.setItem('operad.workspace.edgeStyle', next)
    setEdges((current) => styleEdges(current, next))
  }

  async function persistDraft(redirect: boolean): Promise<string | null> {
    const errors = (validation?.issues ?? []).filter((issue) => issue.severity === 'error')
    const blocking = errors.filter((issue) => issue.code !== 'no_blocks')
    if (blocking.length > 0) {
      setDialog({ kind: 'validation', issues: blocking })
      setSelection(null)
      setPortFocus(null)
      showBottom()
      updateRoute({ bottom: 'issues' })
      toast.error(`Fix ${blocking.length} validation error${blocking.length === 1 ? '' : 's'} before saving.`, { id: 'save-pipeline' })
      return null
    }
    if (errors.length > 0) {
      toast.error(noBlocksIssue?.message ?? 'Add at least one block before saving.', { id: 'save-pipeline' })
      return null
    }
    const currentId = pipelineId && pipelineId !== 'new' ? pipelineId : null
    const payload = { name: name.trim(), definition: draft }
    try {
      const saved = await savePipeline.mutateAsync({ id: currentId, data: payload })
      setSavedSnapshot(JSON.stringify(payload.definition))
      if (!currentId && redirect) {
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

  async function proceedWithRun() {
    const savedId = await persistDraft(false)
    if (!savedId) return
    try {
      const started = await startRun.mutateAsync({ pipeline_id: savedId })
      showBottom()
      updateRoute({ run: started.run_id, bottom: 'logs' })
    } catch (err) {
      showNotice('error', errorMessage(err, 'Could not start the run'), 'start-run')
    }
  }

  function startRunFlow() {
    if ((validation?.issues ?? []).some((issue) => issue.severity === 'error')) {
      void persistDraft(false)
      return
    }
    const warnings = (validation?.issues ?? []).filter((issue) => issue.severity === 'warning')
    if (warnings.length > 0) {
      setDialog({ kind: 'run-warning', issues: warnings })
      return
    }
    void proceedWithRun()
  }

  async function cancelActive() {
    if (!runId) return
    try {
      await cancelRun.mutateAsync(runId)
      showNotice('success', 'Run cancelled.')
    } catch (err) {
      showNotice('error', errorMessage(err, 'Could not cancel the run'), 'cancel-run')
    }
  }

  function activeRunsFor(pipelineName?: string): RunSummary[] {
    return (context?.runs ?? []).filter((item) =>
      isActiveStatus(item.status) && (!pipelineName || item.pipeline === pipelineName),
    )
  }

  function requestDeletePipeline(pipeline: PipelineInfo) {
    setDialog({
      kind: 'confirm',
      title: 'Delete pipeline',
      message: `Delete “${pipeline.name}”? This cannot be undone.`,
      confirmLabel: 'Delete pipeline',
      activeRuns: activeRunsFor(pipeline.name),
      onConfirm: async () => {
        await deletePipeline.mutateAsync(pipeline.id)
        if (pipeline.id === pipelineId) {
          loadedPipelineId.current = null
          setSavedSnapshot(null)
          updateRoute({ pipeline: null, run: null })
        }
      },
    })
  }

  function handleOverflow(action: OverflowAction) {
    if (action === 'import') {
      setDialog({ kind: 'import' })
      return
    }
    if (action === 'duplicate') {
      void (async () => {
        try {
          const copy = await savePipeline.mutateAsync({
            id: null,
            data: { name: uniquePipelineName(context?.pipelines.map((pipeline) => pipeline.name) ?? [], `${name.trim()} copy`), definition: draft },
          })
          loadedPipelineId.current = copy.id
          updateRoute({ pipeline: copy.id, run: null })
          showNotice('success', 'Pipeline duplicated.')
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

  function importDefinition(definition: PipelineDefinition) {
    const graph = definitionToGraph(definition, blocks)
    loadedPipelineId.current = 'new'
    setName(uniquePipelineName(context?.pipelines.map((pipeline) => pipeline.name) ?? [], definition.name))
    setNodes(graph.nodes)
    setEdges(styleEdges(graph.edges, edgeStyle))
    setSavedSnapshot(null)
    setSelection(null)
    setPortFocus(null)
    setRightOpen(true)
    updateRoute({ pipeline: 'new', run: null })
  }

  function openPipeline(id: string) {
    if (id === pipelineId) return
    switchPipeline(id)
  }

  function openFile(file: DataFileInfo) {
    setPreview({ kind: 'file', id: file.id, name: file.name })
    showBottom()
    updateRoute({ bottom: 'preview' })
  }

  function previewArtifact(artifact: ArtifactInfo) {
    setPreview({
      kind: 'artifact',
      id: artifact.id,
      name: `${artifact.kind} ${artifact.block}`,
      artifactKind: artifact.kind,
    })
    showBottom()
    updateRoute({ bottom: 'preview' })
  }

  function openRun(runSummary: RunSummary) {
    showBottom()
    updateRoute({ run: runSummary.id, bottom: 'logs' })
  }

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

  function requestDeleteFile(file: DataFileInfo) {
    setDialog({
      kind: 'confirm',
      title: 'Delete data file',
      message: `Delete “${file.name}” and its stored bytes? This cannot be undone.`,
      confirmLabel: 'Delete file',
      activeRuns: activeRunsFor(),
      onConfirm: () => deleteDataFile.mutateAsync(file.id),
    })
  }

  function requestDeleteProject() {
    setDialog({
      kind: 'confirm',
      title: 'Delete project',
      message: `Delete “${context?.project.name ?? projectId}”, all its pipelines, files and runs? This cannot be undone.`,
      confirmLabel: 'Delete project',
      activeRuns: activeRunsFor(),
      onConfirm: async () => {
        await deleteProject.mutateAsync(projectId)
        window.location.hash = '#/projects'
      },
    })
  }

  function useArtifactId(id: string) {
    if (canUseArtifact && selectedNode) {
      updateConfig(selectedNode.id, 'artifact_id', id)
      showNotice('success', 'Artifact id added to the selected block.')
      return
    }
    showNotice('error', 'Select a block that accepts an artifact id first.', 'artifact-id')
  }

  function focusIssue(issue: ValidationIssue) {
    if (!issue.block) {
      setSelection(null)
      setPortFocus(null)
      setRightOpen(true)
      return
    }
    setSelection({ kind: 'node', id: issue.block })
    setPortFocus(issue.port ? { block: issue.block, port: issue.port, side: issue.side ?? 'input' } : null)
    setRightOpen(true)
  }

  useEffect(() => {
    function handleKey(event: KeyboardEvent) {
      const target = event.target
      if (target instanceof Element && target.closest('input, textarea, select, [contenteditable="true"]')) return
      const modifier = event.metaKey || event.ctrlKey
      const key = event.key.toLowerCase()
      if (modifier && key === 'k') { event.preventDefault(); setDialog({ kind: 'command' }); return }
      if (modifier && key === 's') { event.preventDefault(); void persistDraft(true); return }
      if (modifier && key === 'enter') { event.preventDefault(); startRunFlow(); return }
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
      if ((key === 'delete' || key === 'backspace') && !modifier && selection) {
        event.preventDefault()
        removeSelection()
      }
    }
    window.addEventListener('keydown', handleKey)
    return () => window.removeEventListener('keydown', handleKey)
  })

  if (contextQuery.isLoading) {
    return <div className="ws-loading" role="status">Loading project…</div>
  }
  if (!context || contextQuery.isError) {
    return (
      <div className="ws-fatal" role="status">
        <p>Project unavailable.</p>
        <a href="#/projects" className="ws-fatal-link">Back to projects</a>
      </div>
    )
  }

  const style = {
    '--ws-left': `${leftPanel.size}px`,
    '--ws-right': `${rightPanel.size}px`,
    '--ws-bottom': `${bottomPanel.size}px`,
  } as CSSProperties

  const runInfo = run ? {
    status: run.status,
    done: run.blocks.filter((block) => ['succeeded', 'failed', 'skipped', 'cancelled'].includes(block.status)).length,
    total: run.blocks.length,
    startedAt: run.started_at,
    finishedAt: run.finished_at,
  } : null

  return (
    <div className="ws-shell" style={style}>
      <WorkspaceRail
        leftOpen={leftOpen}
        onToggleResources={() => setLeftOpen((open) => !open)}
        onProjects={() => { window.location.hash = '#/projects' }}
        onCommand={() => setDialog({ kind: 'command' })}
        onShortcuts={() => setDialog({ kind: 'shortcuts' })}
        health={health}
        offline={offline}
      />
      <div className="ws-frame">
        <WorkspaceTopBar
          key={pipelineId ?? 'new'}
          projectName={context.project.name}
          pipelineName={name}
          hasPipeline={pipelineId !== null && pipelineId !== 'new'}
          saving={savePipeline.isPending}
          starting={startRun.isPending}
          onNameChange={setName}
          onSave={() => void persistDraft(true)}
          onRun={startRunFlow}
          onOverflow={handleOverflow}
        />
        <div className="ws-body">
          <div className="ws-workarea">
            {leftOpen && (
            <>
              <ResourceSidebar
                context={context}
                section={section}
                activePipelineId={pipelineId ?? ''}
                onSection={setSection}
                onOpenPipeline={openPipeline}
                onCreatePipeline={() => setDialog({ kind: 'pipeline', mode: 'create', name: uniquePipelineName(context.pipelines.map((pipeline) => pipeline.name)) })}
                onRenamePipeline={(pipeline) => setDialog({ kind: 'pipeline', mode: 'rename', pipeline, name: pipeline.name })}
                onDeletePipeline={requestDeletePipeline}
                onUpload={() => setDialog({ kind: 'upload' })}
                onOpenFile={(file) => setDialog({ kind: 'file', file })}
                onDeleteFile={requestDeleteFile}
                onOpenRun={(item) => setDialog({ kind: 'run', run: item })}
                onOpenArtifact={(artifact) => setDialog({ kind: 'artifact', artifact })}
              />
              <div className="ws-resizer" role="separator" aria-label="Resize resources" aria-orientation="vertical" tabIndex={0}
                onPointerDown={leftPanel.begin} onPointerMove={leftPanel.move} onPointerUp={leftPanel.end} onPointerCancel={leftPanel.end}
                onKeyDown={(event) => {
                  if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return
                  event.preventDefault()
                  leftPanel.nudge(event.key === 'ArrowRight' ? 16 : -16)
                }} />
            </>
          )}
          <div className="ws-center-stack">
            <div className="ws-center">
              <PipelineCanvas
                nodes={displayNodes}
                edges={edges}
                validation={validation}
                running={running}
                resetKey={pipelineId ?? 'new'}
                portFocus={portFocus}
                onNodesChange={onNodesChange}
                onEdgesChange={onEdgesChange}
                onConnect={(connection: Connection) => setEdges((current) => styleEdges(addEdge({ ...connection, animated: true }, current), edgeStyle))}
                onSelect={(next) => { setSelection(next); setPortFocus(null) }}
                onAddBlockAt={addBlock}
                onBrowse={() => { setSelection(null); setPortFocus(null); setRightOpen(true) }}
                onImport={() => setDialog({ kind: 'import' })}
                onLayout={applyLayout}
                onUndoLayout={undoLayout}
                canUndoLayout={previousPositions !== null}
                edgeStyle={edgeStyle}
                onToggleEdgeStyle={toggleEdgeStyle}
                definitions={definitions}
              />
            </div>
            {bottomOpen && !bottomCollapsed && (
              <div className="ws-resizer ws-resizer-horizontal" role="separator" aria-label="Resize output" aria-orientation="horizontal" tabIndex={0}
                onPointerDown={bottomPanel.begin} onPointerMove={bottomPanel.move} onPointerUp={bottomPanel.end} onPointerCancel={bottomPanel.end}
                onKeyDown={(event) => {
                  if (event.key !== 'ArrowUp' && event.key !== 'ArrowDown') return
                  event.preventDefault()
                  bottomPanel.nudge(event.key === 'ArrowUp' ? 16 : -16)
                }} />
            )}
            {bottomOpen && (
              <BottomPanel
                tab={activeBottomTab}
                onTabChange={(tab) => updateRoute({ bottom: tab })}
                run={run}
                running={running}
                preview={preview}
                issues={visibleIssues}
                validating={validating}
                collapsed={bottomCollapsed}
                onToggle={() => setBottomCollapsed((collapsed) => !collapsed)}
                onClose={() => setBottomOpen(false)}
                onFocusIssue={focusIssue}
              />
            )}
            {!bottomOpen && (
              <Button
                className="ws-output-reveal"
                size="icon-sm"
                variant="ghost"
                onClick={showBottom}
                aria-label="Show output"
                title="Show output (Ctrl+J)"
              >
                <ChevronUp />
              </Button>
            )}
          </div>
          {!rightOpen && (
            <Button
              className="ws-builder-reveal"
              size="icon-sm"
              variant="ghost"
              onClick={() => setRightOpen(true)}
              aria-label="Show pipeline builder"
              title="Show pipeline builder (Ctrl+I)"
            >
              <PanelRight />
            </Button>
          )}
          {rightOpen && (
            <>
              <div className="ws-resizer" role="separator" aria-label="Resize builder" aria-orientation="vertical" tabIndex={0}
                onPointerDown={rightPanel.begin} onPointerMove={rightPanel.move} onPointerUp={rightPanel.end} onPointerCancel={rightPanel.end}
                onKeyDown={(event) => {
                  if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return
                  event.preventDefault()
                  rightPanel.nudge(event.key === 'ArrowLeft' ? 16 : -16)
                }} />
              <BuildSidebar
                blocks={blocks}
                dataFiles={context.data_files}
                artifacts={context.artifacts}
                selection={selection}
                selectedNode={selectedNode}
                selectedEdge={selectedEdge}
                onAddBlock={addBlock}
                onUpdateConfig={updateConfig}
                onRemove={removeSelection}
                onDuplicate={duplicateSelection}
                onBack={() => { setSelection(null); setPortFocus(null) }}
                onClose={() => setRightOpen(false)}
              />
            </>
          )}
          </div>
        </div>
        <WorkspaceStatusBar
          dirty={dirty}
          issues={visibleIssues}
          run={runInfo}
          nodeCount={nodes.length}
          edgeCount={edges.length}
          version={health?.version ?? '—'}
          onCancel={() => void cancelActive()}
          onIssues={() => { showBottom(); updateRoute({ bottom: 'issues' }) }}
          onOutput={() => showBottom()}
          onRun={() => { showBottom(); if (run) setDialog({ kind: 'run', run }) }}
        />
      </div>
      <WorkspaceDialogs
        dialog={dialog}
        onClose={() => setDialog(null)}
        projectId={projectId}
        projectName={context.project.name}
        context={context}
        blocks={blocks}
        validation={validation}
        selectedNode={selectedNode}
        canUseArtifact={canUseArtifact}
        onNewPipeline={(nextName) => {
          switchPipeline('new', () => {
            setDialog(null)
            loadedPipelineId.current = 'new'
            setName(nextName.trim() || uniquePipelineName(context.pipelines.map((pipeline) => pipeline.name)))
            setNodes([])
            setEdges([])
            setSavedSnapshot(null)
          })
        }}
        onRenamePipeline={(nextName) => {
          const current = context.pipelines.find((pipeline) => pipeline.id === pipelineId)
          if (!current) return Promise.resolve()
          return renamePipeline(current, nextName)
        }}
        onStartRun={() => void proceedWithRun()}
        onRenameProject={(nextName) => renameProject.mutateAsync(nextName).then(() => undefined)}
        onRequestDeleteProject={requestDeleteProject}
        onCancelRuns={(runs) => Promise.all(runs.map((item) => cancelRun.mutateAsync(item.id))).then(() => undefined)}
        onOpenPipeline={openPipeline}
        onOpenFile={openFile}
        onOpenArtifact={(artifact) => setDialog({ kind: 'artifact', artifact })}
        onPreviewArtifact={previewArtifact}
        onOpenRun={openRun}
        onAddBlock={addBlock}
        onSave={() => void persistDraft(true)}
        onUpload={() => setDialog({ kind: 'upload' })}
        onNewPipelineDialog={() => setDialog({ kind: 'pipeline', mode: 'create', name: uniquePipelineName(context.pipelines.map((pipeline) => pipeline.name)) })}
        onUseArtifactId={useArtifactId}
        onFocusIssue={focusIssue}
        onImport={importDefinition}
      />
    </div>
  )
}
