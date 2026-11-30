import type { ReactNode } from 'react'
import { Download, Eye, MoreHorizontal, Pencil, Plus, Trash2 } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import { Item, ItemActions, ItemContent, ItemDescription, ItemGroup, ItemTitle } from '@/components/ui/item'
import { cn } from '@/lib/utils'
import { api } from '../../api/client'
import type { ArtifactInfo, DataFileInfo, PipelineInfo, ProjectContext, RunSummary } from '../../api/types'
import { formatBytes, formatRelative, isTextPreview } from '../../lib/files'
import { runStatusVariant } from '../../lib/run'
import type { ResourceSection } from './types'

export function ResourceSidebar({ context, section, activePipelineId, onSection, onOpenPipeline, onCreatePipeline, onRenamePipeline, onDeletePipeline, onUpload, onOpenFile, onDeleteFile, onOpenRun, onOpenArtifact }: {
  context: ProjectContext
  section: ResourceSection
  activePipelineId: string
  onSection: (section: ResourceSection) => void
  onOpenPipeline: (id: string) => void
  onCreatePipeline: () => void
  onRenamePipeline: (pipeline: PipelineInfo) => void
  onDeletePipeline: (pipeline: PipelineInfo) => void
  onUpload: () => void
  onOpenFile: (file: DataFileInfo) => void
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
    <aside className="ws-left" aria-label="Project resources">
      <div className="ws-panel-head">
        <span className="ws-panel-title">Project</span>
        {section !== 'runs' && section !== 'artifacts' && (
          <Button
            size="xs"
            variant="ghost"
            onClick={section === 'pipelines' ? onCreatePipeline : onUpload}
            aria-label={section === 'pipelines' ? 'New pipeline' : 'Upload data file'}
            title={section === 'pipelines' ? 'New pipeline' : 'Upload data file'}
          >
            <Plus aria-hidden className="icon-align" />{section === 'pipelines' ? 'New' : 'Upload'}
          </Button>
        )}
      </div>
      <div className="ws-section-switch" role="tablist" aria-label="Resource type">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={section === tab.id}
            className={section === tab.id ? 'ws-section-tab is-active' : 'ws-section-tab'}
            onClick={() => onSection(tab.id)}
          >
            {tab.label} <span>{tab.count}</span>
          </button>
        ))}
      </div>
      <div className="ws-resource-list">
        {section === 'pipelines' && (
          context.pipelines.length === 0 ? <Empty text="No pipelines yet." /> : (
            <ItemGroup className="gap-0.5">
              {context.pipelines.map((pipeline) => (
                <ResourceItem
                  key={pipeline.id}
                  title={pipeline.name}
                  subtitle={`Updated ${formatRelative(pipeline.updated_at)}`}
                  active={pipeline.id === activePipelineId}
                  onClick={() => onOpenPipeline(pipeline.id)}
                  actions={
                    <RowMenu>
                      <DropdownMenuItem onClick={() => onRenamePipeline(pipeline)}><Pencil aria-hidden className="icon-align" />Rename</DropdownMenuItem>
                      <DropdownMenuSeparator />
                      <DropdownMenuItem variant="destructive" onClick={() => onDeletePipeline(pipeline)}><Trash2 aria-hidden className="icon-align" />Delete</DropdownMenuItem>
                    </RowMenu>
                  }
                />
              ))}
            </ItemGroup>
          )
        )}
        {section === 'files' && (
          context.data_files.length === 0 ? <Empty text="No data files yet." /> : (
            <ItemGroup className="gap-0.5">
              {context.data_files.map((file) => (
                <ResourceItem
                  key={file.id}
                  title={file.name}
                  subtitle={`${formatBytes(file.size)} ${formatRelative(file.created_at)}`}
                  onClick={() => onOpenFile(file)}
                  actions={
                    <RowMenu>
                      {isTextPreview(file.name) && (
                        <DropdownMenuItem onClick={() => onOpenFile(file)}><Eye aria-hidden className="icon-align" />Preview</DropdownMenuItem>
                      )}
                      <DropdownMenuItem render={<a href={api.dataFiles.getContentUrl(file.id)} download={file.name} />}>
                        <Download aria-hidden className="icon-align" />Download
                      </DropdownMenuItem>
                      <DropdownMenuSeparator />
                      <DropdownMenuItem variant="destructive" onClick={() => onDeleteFile(file)}><Trash2 aria-hidden className="icon-align" />Delete</DropdownMenuItem>
                    </RowMenu>
                  }
                />
              ))}
            </ItemGroup>
          )
        )}
        {section === 'runs' && (
          context.runs.length === 0 ? <Empty text="No runs yet." /> : (
            <ItemGroup className="gap-0.5">
              {context.runs.map((run) => (
                <ResourceItem
                  key={run.id}
                  title={run.pipeline}
                  subtitle={formatRelative(run.started_at)}
                  onClick={() => onOpenRun(run)}
                  actions={<Badge variant={runStatusVariant(run.status)}>{run.status}</Badge>}
                />
              ))}
            </ItemGroup>
          )
        )}
        {section === 'artifacts' && (
          context.artifacts.length === 0 ? <Empty text="No artifacts yet." /> : (
            <ItemGroup className="gap-0.5">
              {context.artifacts.map((artifact) => (
                <ResourceItem
                  key={artifact.id}
                  title={artifact.kind}
                  hint={artifact.block}
                  subtitle={`${artifact.block} ${formatBytes(artifact.size)}`}
                  onClick={() => onOpenArtifact(artifact)}
                  actions={
                    <RowMenu>
                      <DropdownMenuItem onClick={() => onOpenArtifact(artifact)}><Eye aria-hidden className="icon-align" />Preview</DropdownMenuItem>
                      <DropdownMenuItem render={<a href={api.artifacts.getContentUrl(artifact.id)} download={`artifact-${artifact.id}`} />}>
                        <Download aria-hidden className="icon-align" />Download
                      </DropdownMenuItem>
                    </RowMenu>
                  }
                />
              ))}
            </ItemGroup>
          )
        )}
      </div>
    </aside>
  )
}

function ResourceItem({ title, subtitle, hint, active = false, onClick, actions }: {
  title: string
  subtitle?: string
  hint?: string
  active?: boolean
  onClick: () => void
  actions?: ReactNode
}) {
  return (
    <Item
      role="listitem"
      size="xs"
      data-active={active}
      className={cn(
        'flex-nowrap gap-1 px-1 py-0.5 hover:bg-muted',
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
          <ItemTitle className="block w-full truncate text-[.82rem]">{title}</ItemTitle>
          {subtitle && <ItemDescription className="line-clamp-1 break-words">{subtitle}</ItemDescription>}
        </button>
      </ItemContent>
      {actions && <ItemActions className="shrink-0 pr-0.5">{actions}</ItemActions>}
    </Item>
  )
}

function RowMenu({ children }: { children: ReactNode }) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger render={<Button size="icon-xs" variant="ghost" aria-label="More actions" title="More actions" />}>
        <MoreHorizontal />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-40">{children}</DropdownMenuContent>
    </DropdownMenu>
  )
}

function Empty({ text }: { text: string }) {
  return <p className="ws-empty">{text}</p>
}
