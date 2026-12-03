import { memo, type ReactNode } from 'react'
import { Download, FileText, GitBranch, Link2, Package, Pencil, Play, Plus, Trash2, Upload, type LucideIcon } from 'lucide-react'
import { api } from '@/api/client'
import type { ArtifactInfo, DataFileInfo, PipelineInfo, ProjectContext, RunSummary } from '@/api/types'
import { EmptyState } from '@/components/common/EmptyState'
import { PanelHeader } from '@/components/common/PanelHeader'
import { StatusBadge } from '@/components/common/StatusBadge'
import type { ResourceSection } from '@/components/workspace/types'
import { Button } from '@/components/ui/button'
import { ContextMenu, ContextMenuContent, ContextMenuItem, ContextMenuSeparator, ContextMenuTrigger } from '@/components/ui/context-menu'
import { Item, ItemGroup } from '@/components/ui/item'
import { ScrollArea } from '@/components/ui/scroll-area'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { formatBytes } from '@/lib/files'
import { formatRelative } from '@/lib/format'
import { cn } from '@/lib/utils'

export const ResourceSidebar = memo(function ResourceSidebar({ context, section, activePipelineId, canUseArtifact, onSection, onOpenPipeline, onCreatePipeline, onRenamePipeline, onDeletePipeline, onUpload, onOpenFile, onUseArtifactId, onDeleteFile, onOpenRun, onOpenArtifact, onClose }: {
  context: ProjectContext
  section: ResourceSection
  activePipelineId: string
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
  onOpenArtifact: (artifact: ArtifactInfo) => void
  onClose: () => void
}) {
  const tabs: Array<{ id: ResourceSection; label: string; count: number; icon: LucideIcon }> = [
    { id: 'pipelines', label: 'Pipelines', count: context.pipelines.length, icon: GitBranch },
    { id: 'files', label: 'Files', count: context.data_files.length, icon: FileText },
    { id: 'runs', label: 'Runs', count: context.runs.length, icon: Play },
    { id: 'artifacts', label: 'Artifacts', count: context.artifacts.length, icon: Package },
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
          <ScrollArea className="min-h-0 flex-1" viewportClassName="min-w-0! p-2">
            {section === 'pipelines' && (
              context.pipelines.length === 0 ? <EmptyState variant="inline" description="No pipelines yet." /> : (
                <ItemGroup className="gap-0.5">
                  {context.pipelines.map((pipeline) => (
                    <ResourceItem
                      key={pipeline.id}
                      icon={GitBranch}
                      title={pipeline.name}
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
                      subtitle={`${formatBytes(file.size)} · ${formatRelative(file.created_at)}`}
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
              context.runs.length === 0 ? <EmptyState variant="inline" description="No runs yet." /> : (
                <ItemGroup className="gap-0.5">
                  {context.runs.map((run) => (
                    <ResourceItem
                      key={run.id}
                      icon={Play}
                      title={run.pipeline}
                      subtitle={formatRelative(run.started_at, { fallback: 'Waiting to start' })}
                      onClick={() => onOpenRun(run)}
                      actions={<StatusBadge status={run.status} />}
                    />
                  ))}
                </ItemGroup>
              )
            )}
            {section === 'artifacts' && (
              context.artifacts.length === 0 ? <EmptyState variant="inline" description="No artifacts yet." /> : (
                <ItemGroup className="gap-0.5">
                  {context.artifacts.map((artifact) => (
                    <ResourceItem
                      key={artifact.id}
                      icon={Package}
                      title={artifact.kind}
                      hint={artifact.block}
                      subtitle={`${artifact.block} · ${formatBytes(artifact.size)}`}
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
                          <ContextMenuItem render={<a href={api.artifacts.getContentUrl(artifact.id)} download={`artifact-${artifact.id}`} />}>
                            <Download aria-hidden className="icon-align" />Download
                          </ContextMenuItem>
                        </>
                      }
                    />
                  ))}
                </ItemGroup>
              )
            )}
          </ScrollArea>
        </TabsContent>
      </Tabs>
    </aside>
  )
})

function ResourceItem({ icon: Icon, title, subtitle, hint, active = false, onClick, actions, menu }: {
  icon: LucideIcon
  title: string
  subtitle?: string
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
      title={hint ? `${title} · ${hint}` : title}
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
      {actions && <span className="shrink-0">{actions}</span>}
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
