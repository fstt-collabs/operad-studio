import { memo, useState, type ReactNode } from 'react'
import { ArrowUpRight, ChartNoAxesColumn, CheckCircle2, ChevronRight, CircleDashed, CircleX, Download, FileText, GitBranch, Link2, LoaderCircle, Package, Pencil, Play, Plus, Table2, Trash2, TriangleAlert, Upload, type LucideIcon } from 'lucide-react'
import { api } from '@/api/client'
import type { ArtifactInfo, DataFileInfo, PipelineInfo, ProjectContext, RunStatus, RunSummary } from '@/api/types'
import { EmptyState } from '@/components/common/EmptyState'
import { PanelHeader } from '@/components/common/PanelHeader'
import type { ResourceSection } from '@/components/workspace/types'
import { Button } from '@/components/ui/button'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { ContextMenu, ContextMenuContent, ContextMenuItem, ContextMenuSeparator, ContextMenuTrigger } from '@/components/ui/context-menu'
import { Item, ItemGroup } from '@/components/ui/item'
import { ScrollArea } from '@/components/ui/scroll-area'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { formatBytes } from '@/lib/files'
import { formatDateTime, formatName, formatRelative, plural } from '@/lib/format'
import { isActiveStatus } from '@/lib/run'
import { cn } from '@/lib/utils'

const artifactTypes: Record<string, { label: string; icon: LucideIcon }> = {
  plot: { label: 'Chart', icon: ChartNoAxesColumn },
  'sklearn.model': { label: 'Trained model', icon: Package },
  dataset: { label: 'Dataset', icon: Table2 },
  'dataset.export': { label: 'Exported dataset', icon: Table2 },
}

export const ResourceSidebar = memo(function ResourceSidebar({ context, section, activePipelineId, activeRunId, activeArtifactId, canUseArtifact, onSection, onOpenPipeline, onCreatePipeline, onRenamePipeline, onDeletePipeline, onUpload, onOpenFile, onUseArtifactId, onDeleteFile, onOpenRun, onOpenRunSnapshot, onRerunSnapshot, rerunningSnapshot, onOpenArtifact, onClose }: {
  context: ProjectContext
  section: ResourceSection
  activePipelineId: string
  activeRunId: string | null
  activeArtifactId: string | null
  canUseArtifact: boolean
  onSection: (section: ResourceSection) => void
  onOpenPipeline: (id: string) => void
  onCreatePipeline: () => void
  onRenamePipeline: (pipeline: PipelineInfo) => void
  onDeletePipeline: (pipeline: PipelineInfo) => void
  onUpload: () => void
  onOpenFile: (file: DataFileInfo) => void
  onUseArtifactId: (id: string) => void
  onDeleteFile: (file: DataFileInfo) => void
  onOpenRun: (run: RunSummary) => void
  onOpenRunSnapshot: (runId: string) => Promise<void>
  onRerunSnapshot: (runId: string) => Promise<void>
  rerunningSnapshot: boolean
  onOpenArtifact: (artifact: ArtifactInfo) => void
  onClose: () => void
}) {
  const pipelineId = activePipelineId && activePipelineId !== 'new' ? activePipelineId : null
  const [limitRunsToPipeline, setLimitRunsToPipeline] = useState(false)
  const viewingProjectRuns = section === 'runs' && (!pipelineId || !limitRunsToPipeline)
  const pipeline = context.pipelines.find((pipeline) => pipeline.id === pipelineId)
  const pipelineName = pipeline ? formatName(pipeline.name) || 'Untitled pipeline' : undefined
  const pipelineRuns = context.runs.filter((run) => run.pipeline_id === pipelineId)
  const runs = viewingProjectRuns ? context.runs : pipelineRuns
  const artifactsRuns = pipelineRuns.map((run, index, history) => ({
    run,
    title: pipelineId ? `Run ${history.length - index}` : formatName(run.pipeline) || 'Untitled pipeline',
  }))
  const artifactsByRun = new Map<string, ArtifactInfo[]>()
  for (const artifact of context.artifacts) {
    if (!artifact.run_id) continue
    const group = artifactsByRun.get(artifact.run_id) ?? []
    group.push(artifact)
    artifactsByRun.set(artifact.run_id, group)
  }
  const artifactGroups = artifactsRuns.flatMap(({ run, title }) => {
    const artifacts = artifactsByRun.get(run.id)
    return artifacts?.length ? [{ run, title, artifacts }] : []
  })
  const expandedRunId = artifactGroups.find(({ run, artifacts }) =>
    run.id === activeRunId || artifacts.some((artifact) => artifact.id === activeArtifactId),
  )?.run.id ?? artifactGroups[0]?.run.id
  const tabs: Array<{ id: ResourceSection; label: string; count: number; icon: LucideIcon }> = [
    { id: 'pipelines', label: 'Pipelines', count: context.pipelines.length, icon: GitBranch },
    { id: 'files', label: 'Files', count: context.data_files.length, icon: FileText },
    { id: 'runs', label: 'Runs', count: runs.length, icon: Play },
    { id: 'artifacts', label: 'Artifacts', count: artifactGroups.reduce((count, group) => count + group.artifacts.length, 0), icon: Package },
  ]
  return (
    <aside
      id="project-resources"
      className="flex w-(--ws-left) min-h-0 flex-none flex-col border-r border-border bg-card max-[899px]:w-[220px] max-[599px]:absolute max-[599px]:inset-y-0 max-[599px]:left-0 max-[599px]:z-[4] max-[599px]:w-[min(85vw,300px)]!"
      aria-label="Project resources"
    >
      <PanelHeader
        title="Resources"
        onClose={onClose}
        closeLabel="Hide project resources"
        action={section !== 'runs' && section !== 'artifacts' ? (
          <Button
            size="xs"
            variant="ghost"
            onClick={section === 'pipelines' ? onCreatePipeline : onUpload}
            aria-label={section === 'pipelines' ? 'New pipeline' : 'Upload data file'}
            title={section === 'pipelines' ? 'New pipeline' : 'Upload data file'}
          >
            {section === 'pipelines' ? <Plus aria-hidden /> : <Upload aria-hidden />}
            {section === 'pipelines' ? 'New' : 'Upload'}
          </Button>
        ) : undefined}
      />
      <Tabs
        value={section}
        onValueChange={(value) => onSection(value as ResourceSection)}
        className="min-h-0 flex-1 gap-0"
      >
        <div className="shrink-0 border-b border-border p-2.5">
          <TabsList aria-label="Project resources" className="grid h-auto! w-full grid-cols-2 gap-1 rounded-lg p-1">
            {tabs.map(({ id, label, count, icon: Icon }) => (
              <TabsTrigger key={id} value={id} className="h-auto min-w-0 justify-start gap-1 px-1.5 py-1.5 text-xs">
                <Icon aria-hidden className="size-3.5" />
                <span className="truncate">{label}</span>
                <span className="ml-auto shrink-0 text-muted-foreground tabular-nums">{count}</span>
              </TabsTrigger>
            ))}
          </TabsList>
        </div>
        <TabsContent key={section} value={section} className="flex min-h-0 flex-col">
          {(section === 'runs' || section === 'artifacts') && (
            <div className="flex shrink-0 items-center gap-2 border-b border-border px-3 py-2 text-xs text-muted-foreground">
              <GitBranch aria-hidden className="size-3.5 shrink-0" />
              <span className="min-w-0 flex-1 truncate font-medium" title={viewingProjectRuns ? undefined : pipelineName}>
                {viewingProjectRuns ? 'Project runs' : pipelineName ?? 'Unlinked history'}
              </span>
              {section === 'runs' && pipelineId && (
                <Button size="xs" variant="ghost" onClick={() => setLimitRunsToPipeline((limit) => !limit)}>
                  {viewingProjectRuns ? 'Current pipeline' : 'All runs'}
                </Button>
              )}
            </div>
          )}
          <ScrollArea className="min-h-0 flex-1" viewportClassName="min-w-0! p-2">
            {section === 'pipelines' && (
              context.pipelines.length === 0 ? <EmptyState variant="inline" description="No pipelines yet." /> : (
                <ItemGroup className="gap-0.5">
                  {context.pipelines.map((pipeline) => (
                    <ResourceItem
                      key={pipeline.id}
                      icon={GitBranch}
                      title={formatName(pipeline.name) || 'Untitled pipeline'}
                      subtitle={`Updated ${formatRelative(pipeline.updated_at)}`}
                      active={pipeline.id === activePipelineId}
                      onClick={() => onOpenPipeline(pipeline.id)}
                      menu={
                        <>
                          <ContextMenuItem onClick={() => onRenamePipeline(pipeline)}>
                            <Pencil aria-hidden className="icon-align" />Rename
                          </ContextMenuItem>
                          <ContextMenuSeparator />
                          <ContextMenuItem variant="destructive" onClick={() => onDeletePipeline(pipeline)}>
                            <Trash2 aria-hidden className="icon-align" />Delete
                          </ContextMenuItem>
                        </>
                      }
                    />
                  ))}
                </ItemGroup>
              )
            )}
            {section === 'files' && (
              context.data_files.length === 0 ? <EmptyState variant="inline" description="No data files yet." /> : (
                <ItemGroup className="gap-0.5">
                  {context.data_files.map((file) => (
                    <ResourceItem
                      key={file.id}
                      icon={FileText}
                      title={file.name}
                      subtitle={<ResourceMetadata items={[formatBytes(file.size), formatRelative(file.created_at)]} />}
                      onClick={() => onOpenFile(file)}
                      menu={
                        <>
                          <ContextMenuItem render={<a href={api.dataFiles.getContentUrl(file.id)} download={file.name} />}>
                            <Download aria-hidden className="icon-align" />Download
                          </ContextMenuItem>
                          <ContextMenuSeparator />
                          <ContextMenuItem variant="destructive" onClick={() => onDeleteFile(file)}>
                            <Trash2 aria-hidden className="icon-align" />Delete
                          </ContextMenuItem>
                        </>
                      }
                    />
                  ))}
                </ItemGroup>
              )
            )}
            {section === 'runs' && (
              runs.length === 0 ? <EmptyState variant="inline" description={viewingProjectRuns ? 'No runs in this project yet.' : 'No runs for this pipeline yet.'} /> : (
                <ItemGroup className="gap-0.5">
                  {runs.map((run, index) => (
                    <ResourceItem
                      key={run.id}
                      icon={Play}
                      title={`Run ${run.id.slice(0, 8)}${viewingProjectRuns ? ` · ${formatName(run.pipeline) || 'Untitled pipeline'}` : ''}`}
                      hint={`${formatDateTime(run.created_at, 'Submission time unavailable')} · ID: ${run.id}`}
                      subtitle={`${index === 0 && run.created_at ? 'Latest · ' : ''}${formatRelative(run.created_at, { fallback: 'Time unavailable' })}`}
                      active={activeRunId === run.id}
                      onClick={() => onOpenRun(run)}
                      actions={
                        <RunIndicators
                          status={run.status}
                          artifacts={artifactsByRun.get(run.id)?.length ?? 0}
                        />
                      }
                      menu={
                        <>
                          <ContextMenuItem onClick={() => void onOpenRunSnapshot(run.id)}>
                            <FileText aria-hidden className="icon-align" />Open snapshot as draft
                          </ContextMenuItem>
                          <ContextMenuItem disabled={rerunningSnapshot || isActiveStatus(run.status)} onClick={() => void onRerunSnapshot(run.id)}>
                            <Play aria-hidden className="icon-align" />Rerun snapshot
                          </ContextMenuItem>
                        </>
                      }
                    />
                  ))}
                </ItemGroup>
              )
            )}
            {section === 'artifacts' && (
              artifactGroups.length === 0 ? <EmptyState variant="inline" description={pipelineId ? 'No artifacts for this pipeline yet.' : 'No artifacts from unlinked runs.'} /> : (
                <div className="space-y-2">
                  {artifactGroups.map(({ run, title, artifacts }) => (
                    <Collapsible key={run.id} defaultOpen={run.id === expandedRunId} className="rounded-md border border-border">
                      <div className="flex min-w-0 items-center gap-1 p-1">
                        <CollapsibleTrigger className="group flex min-w-0 flex-1 items-center gap-2 rounded-sm px-2 py-1.5 text-left hover:bg-muted">
                          <span className="grid size-6 shrink-0 place-items-center text-muted-foreground">
                            <ChevronRight aria-hidden className="size-3.5 group-data-panel-open:rotate-90" />
                          </span>
                          <span className="min-w-0 flex-1">
                            <span className="block truncate text-xs font-medium">{title}</span>
                            <span className="block truncate text-xs text-muted-foreground" title={formatDateTime(run.started_at)}>
                              {formatRelative(run.started_at)}
                            </span>
                          </span>
                          <span
                            className="shrink-0 self-center rounded-sm bg-muted px-1.5 py-0.5 text-xs text-muted-foreground tabular-nums"
                            title={plural(artifacts.length, 'artifact')}
                          >
                            <span aria-hidden>{artifacts.length}</span>
                            <span className="sr-only">{plural(artifacts.length, 'artifact')}</span>
                          </span>
                        </CollapsibleTrigger>
                        <Button variant="ghost" size="icon-xs" onClick={() => onOpenRun(run)} aria-label={`Open ${title} logs`} title="Open run logs">
                          <ArrowUpRight aria-hidden />
                        </Button>
                      </div>
                      <CollapsibleContent className="border-t border-border p-1">
                        <ItemGroup className="gap-0.5">
                          {artifacts.map((artifact) => (
                            <ResourceItem
                              key={artifact.id}
                              icon={artifactTypes[artifact.kind]?.icon ?? Package}
                              title={artifact.filename ?? artifactTypes[artifact.kind]?.label ?? artifact.kind}
                              hint={artifact.kind}
                              subtitle={<ResourceMetadata items={[artifact.block, formatBytes(artifact.size)]} />}
                              active={activeArtifactId === artifact.id}
                              onClick={() => onOpenArtifact(artifact)}
                              menu={
                                <>
                                  {canUseArtifact && (
                                    <>
                                      <ContextMenuItem onClick={() => onUseArtifactId(artifact.id)}>
                                        <Link2 aria-hidden className="icon-align" />Use id in block
                                      </ContextMenuItem>
                                      <ContextMenuSeparator />
                                    </>
                                  )}
                                  <ContextMenuItem render={<a href={api.artifacts.getContentUrl(artifact.id)} download={artifact.filename ?? `artifact-${artifact.id}`} />}>
                                    <Download aria-hidden className="icon-align" />Download
                                  </ContextMenuItem>
                                </>
                              }
                            />
                          ))}
                        </ItemGroup>
                      </CollapsibleContent>
                    </Collapsible>
                  ))}
                </div>
              )
            )}
          </ScrollArea>
        </TabsContent>
      </Tabs>
    </aside>
  )
})

const statusIndicators: Record<RunStatus, { icon: LucideIcon; label: string; className: string }> = {
  pending: { icon: CircleDashed, label: 'Queued', className: 'text-muted-foreground' },
  running: { icon: LoaderCircle, label: 'Running', className: 'animate-spin text-primary' },
  succeeded: { icon: CheckCircle2, label: 'Succeeded', className: 'text-success' },
  failed: { icon: TriangleAlert, label: 'Failed', className: 'text-destructive' },
  cancelled: { icon: CircleX, label: 'Cancelled', className: 'text-muted-foreground' },
  skipped: { icon: CircleDashed, label: 'Skipped', className: 'text-muted-foreground' },
}

function RunIndicators({ status, artifacts }: { status: RunStatus; artifacts: number }) {
  const { icon: StatusIcon, label, className } = statusIndicators[status]
  const artifactLabel = plural(artifacts, 'artifact')
  return (
    <span className="flex min-w-7 flex-col items-end justify-between">
      <span className="flex items-center gap-1 text-xs leading-none text-muted-foreground">
        <StatusIcon aria-hidden className={cn('size-3.5', className)} />
        {label}
      </span>
      <span className="sr-only">{artifactLabel}</span>
      <span
        className="flex items-center gap-0.5 text-xs leading-none text-muted-foreground tabular-nums"
        title={artifactLabel}
        aria-hidden
      >
        <Package aria-hidden className="size-3" />
        <span>{artifacts}</span>
      </span>
    </span>
  )
}

function ResourceMetadata({ items }: { items: [string, string] }) {
  return (
    <span className="flex min-w-0 items-baseline justify-between gap-3">
      <span className="truncate">{items[0]}</span>
      <span className="shrink-0 text-right tabular-nums">{items[1]}</span>
    </span>
  )
}

function ResourceItem({ icon: Icon, title, subtitle, hint, active = false, onClick, actions, menu }: {
  icon: LucideIcon
  title: string
  subtitle?: ReactNode
  hint?: string
  active?: boolean
  onClick: () => void
  actions?: ReactNode
  menu?: ReactNode
}) {
  const item = (
    <Item
      render={<button type="button" />}
      size="xs"
      aria-current={active ? 'true' : undefined}
      onClick={onClick}
      title={hint ? `${title} (${hint})` : title}
      className={cn(
        'flex-nowrap gap-2 px-2 py-1.5 text-left hover:bg-muted focus-visible:bg-muted',
        active && 'border-primary/25 bg-primary/10 hover:bg-primary/10 focus-visible:bg-primary/10',
      )}
    >
      <span className={cn('grid size-7 shrink-0 place-items-center rounded-md bg-muted text-muted-foreground', active && 'bg-primary/10 text-primary')}>
        <Icon aria-hidden className="size-3.5" />
      </span>
      <span className="min-w-0 flex-1">
        <span className="block truncate text-sm leading-tight font-medium">{title}</span>
        {subtitle && <span className="mt-0.5 block truncate text-xs leading-tight text-muted-foreground">{subtitle}</span>}
      </span>
      {actions && <span className="flex shrink-0 self-stretch">{actions}</span>}
    </Item>
  )

  return (
    <div role="listitem">
      {menu ? (
        <ContextMenu>
          <ContextMenuTrigger render={item} />
          <ContextMenuContent className="w-44">{menu}</ContextMenuContent>
        </ContextMenu>
      ) : item}
    </div>
  )
}
