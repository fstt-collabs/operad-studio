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

const accents = ['#6b70a8', '#4c8d84', '#a9824f', '#7c74a6']

function accentFor(id: string): string {
  let hash = 0
  for (const char of id) hash = (hash + char.charCodeAt(0)) % 997
  return accents[hash % accents.length]!
}

export type CardVariant = 'stripe' | 'gradient' | 'dot' | 'plain'

type ProjectCardProps = {
  project: ProjectInfo
  variant?: CardVariant
  deleting?: boolean
  onRename: (project: ProjectInfo) => void
  onDelete: (project: ProjectInfo) => void
}

export function ProjectCard({
  project,
  variant = 'stripe',
  deleting = false,
  onRename,
  onDelete,
}: ProjectCardProps) {
  const created = new Date(project.created_at).toLocaleDateString(undefined, {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  })

  return (
    <li
      className="project-card surface"
      data-variant={variant}
      style={{ '--accent': accentFor(project.id) } as CSSProperties}
    >
      <a className="project-card__link" href={`#/projects/${encodeURIComponent(project.id)}`}>
        <div className="project-card__body">
          <span className="project-card__title">
            {variant === 'dot' && <span className="project-card__dot" aria-hidden="true" />}
            {project.name}
          </span>
          <span className="project-card__meta">Created {created}</span>
        </div>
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
