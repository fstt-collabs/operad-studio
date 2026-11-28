import type { CSSProperties } from 'react'
import { LoaderCircle, Trash2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import type { ProjectInfo } from '../api/types'
import { ArrowUpRightIcon } from './icons'
import { ProjectArt } from './ProjectArt'

type ProjectCardProps = {
  project: ProjectInfo
  accent: string
  deleting: boolean
  onDelete: (project: ProjectInfo) => void
}

export function ProjectCard({ project, accent, deleting, onDelete }: ProjectCardProps) {
  const created = new Date(project.created_at).toLocaleDateString(undefined, {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  })

  return (
    <li className="project-card surface" style={{ '--accent': accent } as CSSProperties}>
      <a className="project-card__link" href={`#/projects/${encodeURIComponent(project.id)}`}>
        <ProjectArt />

        <div className="project-card__body">
          <span className="project-card__title">{project.name}</span>
          <span className="project-card__meta">Created {created}</span>
          <span className="project-card__open">
            Open project
            <ArrowUpRightIcon size={13} />
          </span>
        </div>
      </a>

      <Button
        type="button"
        variant="outline"
        size="icon-sm"
        className="project-card__delete"
        aria-label={`Delete ${project.name}`}
        title="Delete project"
        onClick={() => onDelete(project)}
        disabled={deleting}
      >
        {deleting ? (
          <LoaderCircle className="size-3.5 animate-spin" aria-hidden />
        ) : (
          <Trash2 aria-hidden />
        )}
      </Button>
    </li>
  )
}
