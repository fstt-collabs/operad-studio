import type { CSSProperties } from 'react'
import { LoaderCircle, Trash2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import type { ProjectInfo } from '../api/types'

const accents = ['#6b70a8', '#4c8d84', '#a9824f', '#7c74a6']

function accentFor(id: string): string {
  let hash = 0
  for (const char of id) hash = (hash + char.charCodeAt(0)) % 997
  return accents[hash % accents.length]!
}

type ProjectCardProps = {
  project: ProjectInfo
  deleting: boolean
  onDelete: (project: ProjectInfo) => void
}

export function ProjectCard({ project, deleting, onDelete }: ProjectCardProps) {
  const created = new Date(project.created_at).toLocaleDateString(undefined, {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  })

  return (
    <li className="project-card surface" style={{ '--accent': accentFor(project.id) } as CSSProperties}>
      <a className="project-card__link" href={`#/projects/${encodeURIComponent(project.id)}`}>
        <div className="project-card__body">
          <span className="project-card__title">{project.name}</span>
          <span className="project-card__meta">Created {created}</span>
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
