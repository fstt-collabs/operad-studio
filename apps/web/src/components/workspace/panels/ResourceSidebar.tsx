import type { ReactNode } from 'react'
import { Download, Link2, Pencil, Plus, Trash2 } from 'lucide-react'
import { api } from '@/api/client'
import type { ArtifactInfo, DataFileInfo, PipelineInfo, ProjectContext, RunSummary } from '@/api/types'
import { EmptyState } from '@/components/common/EmptyState'
import { PanelHeader } from '@/components/common/PanelHeader'
import { StatusBadge } from '@/components/common/StatusBadge'
import type { ResourceSection } from '@/components/workspace/types'
import { Button } from '@/components/ui/button'
import { ContextMenu, ContextMenuContent, ContextMenuItem, ContextMenuSeparator, ContextMenuTrigger } from '@/components/ui/context-menu'
import { Item, ItemActions, ItemContent, ItemDescription, ItemGroup, ItemTitle } from '@/components/ui/item'
import { ScrollArea } from '@/components/ui/scroll-area'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { formatBytes } from '@/lib/files'
import { formatRelative } from '@/lib/format'
import { cn } from '@/lib/utils'

export function ResourceSidebar({ context, section, activePipelineId, canUseArtifact, onSection, onOpenPipeline, onCreatePipeline, onRenamePipeline, onDeletePipeline, onUpload, onOpenFile, onUseArtifactId, onDeleteFile, onOpenRun, onOpenArtifact }: {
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
}) {
  const tabs: Array<{ id: ResourceSection; label: string; count: number }> = [
    { id: 'pipelines', label: 'Pipelines', count: context.pipelines.length },
    { id: 'files', label: 'Files', count: context.data_files.length },
    { id: 'runs', label: 'Runs', count: context.runs.length },
    { id: 'artifacts', label: 'Artifacts', count: context.artifacts.length },
  ]
  return (
    <aside
      className="flex w-(--ws-left) min-h-0 flex-none flex-col border-r border-border bg-card max-[899px]:w-[220px] max-[599px]:absolute max-[599px]:inset-y-0 max-[599px]:left-0 max-[599px]:z-[4] max-[599px]:w-[min(85vw,300px)]!"
      aria-label="Project resources"
    >
      <PanelHeader
        title="Project"
        action={section !== 'runs' && section !== 'artifacts' ? (
          <Button
            size="xs"
            variant="ghost"
            onClick={section === 'pipelines' ? onCreatePipeline : onUpload}
            aria-label={section === 'pipelines' ? 'New pipeline' : 'Upload data file'}
            title={section === 'pipelines' ? 'New pipeline' : 'Upload data file'}
          >
            <Plus aria-hidden className="icon-align" />
            {section === 'pipelines' ? 'New' : 'Upload'}
          </Button>
        ) : undefined}
      />
      <Tabs
        value={section}
        onValueChange={(value) => onSection(value as ResourceSection)}
        className="gap-0 border-b border-border"
      >
        <TabsList className="grid h-auto! w-full grid-cols-2 gap-1 rounded-lg bg-muted p-1">
          {tabs.map((tab) => (
            <TabsTrigger key={tab.id} value={tab.id} className="h-auto justify-between rounded-md px-1.5 py-1 text-xs">
              {tab.label}
              <span className="tabular-nums opacity-75">{tab.count}</span>
            </TabsTrigger>
          ))}
        </TabsList>
      </Tabs>
      <ScrollArea className="min-h-0 flex-1" viewportClassName="min-w-0! px-1.5 pt-1.5 pb-2.5">
        {section === 'pipelines' && (
          context.pipelines.length === 0 ? <EmptyState variant="inline" description="No pipelines yet." /> : (
            <ItemGroup className="gap-0.5">
              {context.pipelines.map((pipeline) => (
                <ResourceItem
                  key={pipeline.id}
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
                  title={file.name}
                  subtitle={`${formatBytes(file.size)} ${formatRelative(file.created_at)}`}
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
                  title={artifact.kind}
                  hint={artifact.block}
                  subtitle={`${artifact.block} ${formatBytes(artifact.size)}`}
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
    </aside>
  )
}

function ResourceItem({ title, subtitle, hint, active = false, onClick, actions, menu }: {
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
      role="listitem"
      size="xs"
      data-active={active}
      className={cn(
        'flex-nowrap gap-1 rounded-md px-1 py-0.5 hover:bg-muted',
        active && 'bg-secondary hover:bg-secondary',
      )}
    >
      <ItemContent className="min-w-0">
        <button
          type="button"
          className="flex w-full min-w-0 flex-col items-start gap-0.5 px-1.5 py-1 text-left"
          onClick={onClick}
          title={hint ?? title}
        >
          <ItemTitle className="block w-full truncate text-sm">{title}</ItemTitle>
          {subtitle && <ItemDescription className="block w-full truncate">{subtitle}</ItemDescription>}
        </button>
      </ItemContent>
      {actions && <ItemActions className="shrink-0 pr-0.5">{actions}</ItemActions>}
    </Item>
  )

  if (!menu) return item

  return (
    <ContextMenu>
      <ContextMenuTrigger render={item} />
      <ContextMenuContent className="w-44">{menu}</ContextMenuContent>
    </ContextMenu>
  )
}
