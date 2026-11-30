import type { CSSProperties } from 'react'
import { Activity, FileText, Layers, Pencil, Trash2, Workflow } from 'lucide-react'
import { RowActions } from '@/components/common/RowActions'
import { Spinner } from '@/components/common/Spinner'
import { Stat } from '@/components/common/Stat'
import { DropdownMenuItem, DropdownMenuSeparator } from '@/components/ui/dropdown-menu'
import type { ProjectSummary } from '../../api/types'
import { formatAbsolute, formatDateTime, formatRelative, plural } from '../../lib/format'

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
  onRename: (project: ProjectSummary) => void
  onDelete: (project: ProjectSummary) => void
}

export function ProjectCard({ project, deleting = false, onRename, onDelete }: ProjectCardProps) {
  return (
    <li
      className="surface group/card relative flex transition-[border-color] duration-150 hover:border-accent/40 focus-within:border-ring"
      style={{ '--accent': accentFor(project.id) } as CSSProperties}
    >
      <a
        className="flex min-w-0 flex-1 flex-col justify-between gap-4 rounded-[inherit] p-4 text-inherit no-underline outline-offset-4"
        href={`#/projects/${encodeURIComponent(project.id)}`}
      >
        <span className="flex min-w-0 items-center gap-3 pr-7">
          <span
            className="grid size-10 flex-none place-items-center rounded-xl border border-accent/20 bg-accent/10 text-accent"
            aria-hidden="true"
          >
            <Layers size={20} />
          </span>
          <span className="flex min-w-0 flex-col gap-0.5">
            <span className="text-base font-semibold tracking-tight break-words">{project.name}</span>
            <span className="flex flex-col gap-px text-xs text-muted-foreground">
              <time dateTime={project.created_at} title={formatDateTime(project.created_at)}>
                Created {formatAbsolute(project.created_at)}
              </time>
              <time dateTime={project.modified_at} title={formatDateTime(project.modified_at)}>
                Modified {formatRelative(project.modified_at, { style: 'day', fallback: 'recently' })}
              </time>
            </span>
          </span>
        </span>

        <span className="flex flex-wrap gap-x-3.5 gap-y-1 border-t border-border pt-3">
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
        label={`Actions for ${project.name}`}
        variant="outline"
        triggerClassName="absolute top-2.5 right-2.5 z-[2] opacity-85 transition-opacity group-hover/card:opacity-100 group-focus-within/card:opacity-100"
        contentClassName="w-44"
      >
        <DropdownMenuItem onClick={() => onRename(project)}>
          <Pencil aria-hidden className="icon-align" />
          Rename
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
