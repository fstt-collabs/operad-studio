import type { CSSProperties } from 'react'
import { Activity, FileText, LoaderCircle, MoreHorizontal, Pencil, Trash2, Workflow } from 'lucide-react'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import type { ProjectSummary } from '../api/types'
import { LayersIcon } from './icons'

const palette = ['#6b70a8', '#4c8d84', '#a9824f', '#7c74a6', '#a06b78', '#5b7fa8']

function accentFor(id: string): string {
  let hash = 2166136261
  for (const char of id) {
    hash ^= char.charCodeAt(0)
    hash = Math.imul(hash, 16777619)
  }
  return palette[(hash >>> 8) % palette.length]!
}

function relativeDate(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return 'recently'
  const days = Math.floor((Date.now() - date.getTime()) / 86_400_000)
  if (days <= 0) return 'today'
  if (days === 1) return 'yesterday'
  if (days < 7) return `${days} days ago`
  return date.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })
}

function absoluteDate(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? 'unknown'
    : date.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })
}

function dateTitle(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? 'Date unavailable'
    : date.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

function plural(count: number, noun: string): string {
  return `${noun}${count === 1 ? '' : 's'}`
}

type ProjectCardProps = {
  project: ProjectSummary
  deleting?: boolean
  onRename: (project: ProjectSummary) => void
  onDelete: (project: ProjectSummary) => void
}

export function ProjectCard({ project, deleting = false, onRename, onDelete }: ProjectCardProps) {

  return (
    <li className="project-card surface" style={{ '--accent': accentFor(project.id) } as CSSProperties}>
      <a className="project-card__link" href={`#/projects/${encodeURIComponent(project.id)}`}>
        <span className="project-card__head">
          <span className="project-art" aria-hidden="true">
            <LayersIcon size={20} />
          </span>
          <span className="project-card__heading">
            <span className="project-card__title">{project.name}</span>
            <span className="project-card__dates">
              <time dateTime={project.created_at} title={dateTitle(project.created_at)}>
                Created {absoluteDate(project.created_at)}
              </time>
              <time dateTime={project.modified_at} title={dateTitle(project.modified_at)}>
                Modified {relativeDate(project.modified_at)}
              </time>
            </span>
          </span>
        </span>

        <span className="project-card__stats">
          <span className="project-card__stat">
            <Workflow size={13} aria-hidden className="icon-align" />
            <strong>{project.pipeline_count}</strong> {plural(project.pipeline_count, 'pipeline')}
          </span>
          <span className="project-card__stat">
            <FileText size={13} aria-hidden className="icon-align" />
            <strong>{project.data_file_count}</strong> {plural(project.data_file_count, 'file')}
          </span>
          <span className="project-card__stat">
            <Activity size={13} aria-hidden className="icon-align" />
            <strong>{project.run_count}</strong> {plural(project.run_count, 'run')}
          </span>
        </span>
      </a>

      <DropdownMenu>
        <DropdownMenuTrigger
          render={
            <Button
              type="button"
              variant="outline"
              size="icon-sm"
              className="project-card__menu"
              aria-label={`Actions for ${project.name}`}
              title="Project actions"
              disabled={deleting}
            />
          }
        >
          <MoreHorizontal aria-hidden />
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuItem onClick={() => onRename(project)}>
            <Pencil aria-hidden className="icon-align" />
            Rename
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem variant="destructive" onClick={() => onDelete(project)}>
            {deleting ? <LoaderCircle className="animate-spin icon-align" aria-hidden /> : <Trash2 aria-hidden className="icon-align" />}
            Delete
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </li>
  )
}
