import { useCallback, type CSSProperties } from 'react'
import { ChevronUp, GitCompareArrows, LoaderCircle, PanelRight, TriangleAlert } from 'lucide-react'
import { PanelReveal } from '@/components/common/PanelReveal'
import { ResizeHandle } from '@/components/common/ResizeHandle'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { BottomPanel } from './panels/BottomPanel'
import { BuildSidebar } from './panels/BuildSidebar'
import { ResourceSidebar } from './panels/ResourceSidebar'
import { PipelineCanvas } from './canvas/PipelineCanvas'
import { WorkspaceRail } from './chrome/WorkspaceRail'
import { WorkspaceStatusBar } from './chrome/WorkspaceStatusBar'
import { WorkspaceTopBar } from './chrome/WorkspaceTopBar'
import { DialogHost } from './dialogs/DialogHost'
import { WorkspaceProvider } from './state/WorkspaceProvider'
import { useWorkspace } from './state/workspace-context'
import { useWorkspaceController, type WorkspaceProps } from './state/useWorkspaceController'
import type { BottomTab } from './types'

export function ProjectWorkspace(props: WorkspaceProps) {
  const controller = useWorkspaceController(props)
  return (
    <WorkspaceProvider value={controller}>
      <WorkspaceLayout />
    </WorkspaceProvider>
  )
}

function WorkspaceLayout() {
  const ws = useWorkspace()
  const { updateRoute, setLeftOpen } = ws
  const changeBottomTab = useCallback((tab: BottomTab) => updateRoute({ bottom: tab }), [updateRoute])
  const closeResources = useCallback(() => setLeftOpen(false), [setLeftOpen])

  if (ws.contextQuery.isLoading) {
    return <div className="grid h-dvh place-items-center text-sm text-muted-foreground" role="status">Loading project…</div>
  }
  if (!ws.context) {
    return (
      <div className="mx-auto mt-12 flex flex-col items-center gap-3 text-sm text-muted-foreground" role="status">
        <p>Project unavailable.</p>
        <a href="#/projects" className="text-primary underline underline-offset-4">Back to projects</a>
      </div>
    )
  }

  const style = {
    '--ws-left': `${ws.leftPanel.size}px`,
    '--ws-right': `${ws.rightPanel.size}px`,
    '--ws-bottom': `${ws.bottomPanel.size}px`,
  } as CSSProperties

  const runInfo = ws.run ? {
    status: ws.run.status,
    done: ws.run.blocks.filter((block) => ['succeeded', 'failed', 'skipped', 'cancelled'].includes(block.status)).length,
    total: ws.run.blocks.length,
    blockStatuses: ws.run.blocks.map((block) => block.status),
    startedAt: ws.run.started_at,
    finishedAt: ws.run.finished_at,
  } : null
  const preview = ws.preview?.kind === 'artifact' && ws.context.artifacts.some(
    (artifact) => artifact.id === ws.preview?.id && artifact.pruned_at,
  ) ? { ...ws.preview, pruned: true } : ws.preview

  return (
    <div
      className="grid h-dvh min-h-0 grid-cols-[3.5rem_minmax(0,1fr)] bg-background max-[599px]:grid-cols-1 max-[599px]:grid-rows-[auto_minmax(0,1fr)]"
      style={style}
    >
      <WorkspaceRail
        leftOpen={ws.leftOpen}
        onToggleResources={() => ws.setLeftOpen((open) => !open)}
        onCommand={ws.openCommandDialog}
        onShortcuts={ws.openShortcutsDialog}
      />
      <div className="flex min-h-0 min-w-0 flex-col">
        <WorkspaceTopBar
          key={ws.pipelineId ?? 'new'}
          projectName={ws.context.project.name}
          pipelineName={ws.name}
          hasPipeline={ws.pipelineId !== null && ws.pipelineId !== 'new'}
          pipelineReady={ws.pipelineReady}
          saving={ws.saving}
          starting={ws.starting}
          startingAction={ws.startingAction}
          dirty={ws.dirty}
          saveBlocked={ws.pipelineChanged || ws.pipelineDeleted}
          running={ws.pipelineRunning}
          onNameChange={ws.setName}
          onSave={ws.saveDraft}
          onRun={ws.startRunFlow}
          onRunDraft={ws.startDraftRunFlow}
          onOverflow={ws.handleOverflow}
        />
        {(ws.pipelineChanged || ws.pipelineDeleted) && (
          <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 border-b bg-muted/50 px-3 py-2">
            <p role="status" className="flex min-w-0 items-center gap-2 text-xs">
              <GitCompareArrows className="size-4 shrink-0 text-primary" aria-hidden />
              <span>{ws.pipelineDeleted ? 'The saved pipeline was deleted.' : 'The saved pipeline changed outside this canvas.'}
                {ws.dirty && ' Your draft is still here.'}</span>
            </p>
            <div className="flex flex-wrap gap-1.5">
              {(ws.dirty || ws.pipelineDeleted) && (
                <Button size="xs" variant="ghost" disabled={ws.saving || ws.starting} onClick={() => ws.handleOverflow('duplicate')}>
                  Duplicate draft
                </Button>
              )}
              {!ws.pipelineDeleted && (
                <Button size="xs" variant="outline" disabled={ws.saving || ws.starting} onClick={ws.loadLatestPipeline}>
                  Load latest
                </Button>
              )}
            </div>
          </div>
        )}
        {ws.pipelineReady && ws.versionChanges.length > 0 && (
          <Alert className="rounded-none border-x-0 border-t-0 bg-muted/30">
            <TriangleAlert aria-hidden />
            <div className="min-w-0 space-y-1.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <AlertTitle>Review block versions</AlertTitle>
                <Button variant="outline" size="sm" onClick={ws.recordCurrentBlockVersions}>Record current versions</Button>
              </div>
              <AlertDescription>
                <ul className="max-h-24 space-y-1 overflow-auto">
                  {ws.versionChanges.map((change) => (
                    <li className="wrap-anywhere" key={change.id}>
                      <span className="font-medium text-foreground">{change.name}</span>
                      {' · '}{change.id}{' · '}
                      {change.recorded ? `${change.recorded} → ${change.current}` : `Unrecorded → ${change.current}`}
                    </li>
                  ))}
                </ul>
              </AlertDescription>
            </div>
          </Alert>
        )}
        <div className="flex min-h-0 min-w-0 flex-1 flex-col">
          <div className="relative flex min-h-0 min-w-0 flex-1">
            {ws.leftOpen && (
              <>
                <ResourceSidebar
                  context={ws.context}
                  section={ws.section}
                  activePipelineId={ws.pipelineId ?? ''}
                  activeRunId={ws.run?.id ?? null}
                  activeArtifactId={ws.preview?.kind === 'artifact' ? ws.preview.id : null}
                  onSection={ws.setSection}
                  onOpenPipeline={ws.openPipeline}
                  onCreatePipeline={ws.openNewPipelineDialog}
                  onRenamePipeline={ws.openRenamePipelineDialog}
                  onDeletePipeline={ws.requestDeletePipeline}
                  onUpload={ws.openUploadDialog}
                  canUseArtifact={ws.canUseArtifact}
                  onOpenFile={ws.openFile}
                  onUseArtifactId={ws.useArtifactId}
                  onDeleteFile={ws.requestDeleteFile}
                  onOpenRun={ws.openRun}
                  onOpenRunSnapshot={ws.openRunSnapshot}
                  onRerunSnapshot={ws.rerunSnapshot}
                  rerunningSnapshot={ws.rerunningSnapshot}
                  onOpenArtifact={ws.previewArtifact}
                  onClose={closeResources}
                />
                <ResizeHandle panel={ws.leftPanel} orientation="vertical" label="Resize resources" expandKey="ArrowRight" />
              </>
            )}
            <div className="flex min-h-0 min-w-0 flex-1 flex-col">
              <div className="flex min-h-0 min-w-0 flex-1 flex-col">
                <div className="relative flex min-h-0 flex-1 flex-col" inert={!ws.pipelineReady}>
                  <PipelineCanvas
                    nodes={ws.displayNodes}
                    edges={ws.edges}
                    validation={ws.validation}
                    runStatus={runInfo?.status ?? null}
                    progress={runInfo ? { done: runInfo.done, total: runInfo.total } : null}
                    graphResetId={ws.graphResetId}
                    switchViewBehavior={ws.canvasSwitchBehavior}
                    edgeStyle={ws.edgeStyle}
                    onToggleEdgeStyle={ws.toggleEdgeStyle}
                    contentReady={ws.pipelineReady}
                    portFocus={ws.portFocus}
                    issueFocus={ws.issueFocus}
                    onNodesChange={ws.onNodesChange}
                    onEdgesChange={ws.onEdgesChange}
                    onConnect={ws.connect}
                    onMoveSlot={ws.moveSlot}
                    selection={ws.selection}
                    onSelect={ws.select}
                    onCopy={ws.copyCanvasElements}
                    onRemove={ws.removeCanvasElements}
                    onAddBlockAt={ws.addBlock}
                    onBrowse={ws.browseBlocks}
                    onImport={ws.openImportDialog}
                    onLayout={ws.applyLayout}
                    onUndo={ws.undoCanvas}
                    onRedo={ws.redoCanvas}
                    canUndo={ws.canUndo}
                    canRedo={ws.canRedo}
                    definitions={ws.definitions}
                  />
                  {!ws.pipelineReady && (
                    <div className="absolute inset-0 z-10 grid place-items-center bg-background/65 backdrop-blur-[2px]" role="status">
                      <div className="flex items-center gap-2 rounded-md border border-border bg-card/95 px-3 py-2 text-sm text-muted-foreground shadow-sm">
                        {ws.pipelineLoadError ? <PanelRight className="size-4 text-destructive" aria-hidden /> : <LoaderCircle className="size-4 animate-spin text-primary" aria-hidden />}
                        {ws.pipelineLoadError ? 'Pipeline could not be opened' : 'Opening pipeline…'}
                      </div>
                    </div>
                  )}
                </div>
              </div>
              {ws.bottomOpen && !ws.bottomCollapsed && (
                <ResizeHandle panel={ws.bottomPanel} orientation="horizontal" label="Resize output" expandKey="ArrowUp" />
              )}
              {ws.bottomOpen && (
                <BottomPanel
                  tab={ws.activeBottomTab}
                  onTabChange={changeBottomTab}
                  run={ws.run}
                  running={ws.running}
                  cancelling={ws.cancelling}
                  onCancelRun={() => void ws.cancelActive()}
                  live={ws.live}
                   preview={preview}
                  issues={ws.visibleIssues}
                  validating={ws.validating}
                  validationError={ws.validationError}
                  collapsed={ws.bottomCollapsed}
                  onToggle={ws.toggleBottomCollapsed}
                  onClose={ws.hideBottom}
                  onFocusIssue={ws.focusIssue}
                  canFocusRunBlock={ws.canFocusRunBlock}
                  snapshotReady={ws.snapshotReady}
                  snapshotLoadError={ws.snapshotLoadError}
                  rerunning={ws.rerunningSnapshot}
                  onOpenSnapshot={() => { if (ws.run) void ws.openRunSnapshot(ws.run.id) }}
                  onRerunSnapshot={() => { if (ws.run) void ws.rerunSnapshot(ws.run.id) }}
                />
              )}
              {!ws.bottomOpen && (
                <PanelReveal side="bottom" onClick={ws.showBottom} label="Show output">
                  <ChevronUp />
                </PanelReveal>
              )}
            </div>
            {!ws.rightOpen && (
              <PanelReveal side="right" onClick={() => ws.setRightOpen(true)} label="Show pipeline builder">
                <PanelRight />
              </PanelReveal>
            )}
            {ws.rightOpen && (
              <>
                <ResizeHandle panel={ws.rightPanel} orientation="vertical" label="Resize builder" expandKey="ArrowLeft" />
                <BuildSidebar
                  pipelineReady={ws.pipelineReady}
                  blocks={ws.libraryBlocks}
                  dataFiles={ws.context.data_files}
                   artifacts={ws.context.artifacts.filter((artifact) => !artifact.pruned_at)}
                  selection={ws.selection}
                  selectedNode={ws.selectedNode}
                  draft={ws.draft}
                  selectedEdge={ws.selectedEdge}
                  selectedSlot={ws.selectedSlot}
                  issues={ws.visibleIssues}
                  issueFocus={ws.issueFocus}
                  onAddBlock={ws.addBlock}
                  onUpdateConfig={ws.updateConfig}
                  onRemove={ws.removeSelection}
                  onCopy={() => ws.copyCanvasElements(ws.selection)}
                  onDuplicate={ws.duplicateSelection}
                  onBack={ws.clearSelection}
                  onClose={() => ws.setRightOpen(false)}
                />
              </>
            )}
          </div>
        </div>
        <WorkspaceStatusBar
          dirty={ws.dirty}
          issues={ws.visibleIssues}
          run={runInfo}
          nodeCount={ws.nodeCount}
          edgeCount={ws.edgeCount}
          live={ws.live}
          onIssues={() => { ws.showBottom(); ws.updateRoute({ bottom: 'issues' }) }}
          onOutput={ws.showBottom}
          onRun={() => { ws.showBottom(); if (ws.run) ws.updateRoute({ run: ws.run.id, bottom: 'logs' }) }}
        />
      </div>
      <DialogHost
        dirty={ws.dirty}
        dialog={ws.dialog}
        onClose={ws.closeDialog}
        projectId={ws.projectId}
        projectName={ws.context.project.name}
        context={ws.context}
        blocks={ws.blocks}
        libraryBlocks={ws.libraryBlocks}
        validation={ws.validation}
        selectedNode={ws.selectedNode}
        onNewPipeline={ws.newPipeline}
        onRenamePipeline={ws.renamePipeline}
        onRenameProject={ws.renameProjectByName}
        onRequestDeleteProject={ws.requestDeleteProject}
        onCancelRuns={ws.cancelRuns}
        onOpenPipeline={ws.openPipeline}
        onOpenFile={ws.openFile}
        onOpenArtifact={ws.previewArtifact}
        onOpenRun={ws.openRun}
        onAddBlock={ws.addBlock}
        onSave={ws.saveDraft}
        onUpload={ws.openUploadDialog}
        onNewPipelineDialog={ws.openNewPipelineDialog}
        onFocusIssue={ws.focusIssue}
        onImport={ws.importDefinition}
      />
    </div>
  )
}
