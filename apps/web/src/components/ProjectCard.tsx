import type { CSSProperties } from 'react'
import { LoaderCircle, MoreHorizontal, Pencil, Trash2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import type { ProjectInfo } from '../api/types'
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

type ProjectCardProps = {
  project: ProjectInfo
  deleting?: boolean
  onRename: (project: ProjectInfo) => void
  onDelete: (project: ProjectInfo) => void
}

export function ProjectCard({ project, deleting = false, onRename, onDelete }: ProjectCardProps) {
  const created = new Date(project.created_at).toLocaleDateString(undefined, {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  })

  return (
    <li className="project-card surface" style={{ '--accent': accentFor(project.id) } as CSSProperties}>
      <a className="project-card__link" href={`#/projects/${encodeURIComponent(project.id)}`}>
        <span className="project-art" aria-hidden="true">
          <LayersIcon size={18} />
        </span>
        <span className="project-card__body">
          <span className="project-card__title">{project.name}</span>
          <span className="project-card__meta">Created {created}</span>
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
            <Pencil aria-hidden />
            Rename
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem variant="destructive" onClick={() => onDelete(project)}>
            {deleting ? <LoaderCircle className="animate-spin" aria-hidden /> : <Trash2 aria-hidden />}
            Delete
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </li>
  )
}
