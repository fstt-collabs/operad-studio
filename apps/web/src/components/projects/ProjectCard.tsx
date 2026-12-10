import type { CSSProperties } from 'react'
import { Activity, FileDown, FileText, Layers, Pencil, Trash2, Workflow } from 'lucide-react'
import { RowActions } from '@/components/common/RowActions'
import { Spinner } from '@/components/common/Spinner'
import { Stat } from '@/components/common/Stat'
import { DropdownMenuItem, DropdownMenuSeparator } from '@/components/ui/dropdown-menu'
import type { ProjectSummary } from '../../api/types'
import { formatAbsolute, formatDateTime, formatProjectName, formatRelative, plural } from '../../lib/format'

const palette = ['#6b70a8', '#4c8d84', '#a9824f', '#7c74a6', '#a06b78', '#5b7fa8']

function accentFor(id: string): string {
  let hash = 2166136261
  for (const char of id) {
    hash ^= char.charCodeAt(0)
    hash = Math.imul(hash, 16777619)
  }
  return palette[(hash >>> 8) % palette.length]!
}

type ProjectCardProps = {
  project: ProjectSummary
  deleting?: boolean
  exporting?: boolean
  onRename: (project: ProjectSummary) => void
  onExport: (project: ProjectSummary) => void
  onDelete: (project: ProjectSummary) => void
}

export function ProjectCard({ project, deleting = false, exporting = false, onRename, onExport, onDelete }: ProjectCardProps) {
  return (
    <li
      className="surface relative flex min-h-36 transition-[border-color] duration-150 hover:border-accent/40 focus-within:border-ring"
      style={{ '--accent': accentFor(project.id) } as CSSProperties}
    >
      <a
        className="flex min-w-0 flex-1 flex-col justify-between gap-4 rounded-[inherit] p-5 text-inherit no-underline outline-offset-2"
        href={`#/projects/${encodeURIComponent(project.id)}`}
      >
        <span className="flex min-w-0 items-center gap-3 pr-7">
          <span
            className="grid size-11 flex-none place-items-center rounded-xl border border-accent/20 bg-accent/10 text-accent"
            aria-hidden="true"
          >
            <Layers size={20} />
          </span>
          <span className="flex min-w-0 flex-col gap-0.5">
            <span className="text-base font-semibold wrap-anywhere">{formatProjectName(project.name)}</span>
            <span className="flex flex-wrap gap-x-2 gap-y-0.5 text-xs text-muted-foreground">
              <time dateTime={project.last_activity_at} title={formatDateTime(project.last_activity_at)}>
                Active {formatRelative(project.last_activity_at, { style: 'day', fallback: 'recently' })}
              </time>
              <time dateTime={project.created_at} title={formatDateTime(project.created_at)}>
                Created {formatAbsolute(project.created_at)}
              </time>
            </span>
          </span>
        </span>

        <span className="flex flex-wrap gap-x-4 gap-y-1 border-t border-border pt-3">
          <Stat
            icon={<Workflow size={13} aria-hidden className="icon-align text-accent/60" />}
            value={project.pipeline_count}
            label={plural(project.pipeline_count, 'pipeline')}
          />
          <Stat
            icon={<FileText size={13} aria-hidden className="icon-align text-accent/60" />}
            value={project.data_file_count}
            label={plural(project.data_file_count, 'file')}
          />
          <Stat
            icon={<Activity size={13} aria-hidden className="icon-align text-accent/60" />}
            value={project.run_count}
            label={plural(project.run_count, 'run')}
          />
        </span>
      </a>

      <RowActions
        label={`Actions for ${formatProjectName(project.name)}`}
        triggerClassName="absolute top-3 right-3 z-[2]"
        contentClassName="w-44"
      >
        <DropdownMenuItem onClick={() => onRename(project)}>
          <Pencil aria-hidden className="icon-align" />
          Rename
        </DropdownMenuItem>
        <DropdownMenuItem onClick={() => onExport(project)} disabled={exporting}>
          {exporting ? <Spinner /> : <FileDown aria-hidden className="icon-align" />}
          {exporting ? 'Exporting…' : 'Export project'}
          {!exporting && <span aria-hidden className="ml-auto text-[11px] text-muted-foreground">ZIP</span>}
        </DropdownMenuItem>
        <DropdownMenuSeparator />
        <DropdownMenuItem variant="destructive" onClick={() => onDelete(project)} disabled={deleting}>
          {deleting ? <Spinner /> : <Trash2 aria-hidden className="icon-align" />}
          Delete
        </DropdownMenuItem>
      </RowActions>
    </li>
  )
}
