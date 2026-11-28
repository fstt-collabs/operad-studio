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
import { IsometricArt } from './IsometricArt'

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
    <li className="project-card surface">
      <a className="project-card__link" href={`#/projects/${encodeURIComponent(project.id)}`}>
        <IsometricArt id={project.id} />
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
