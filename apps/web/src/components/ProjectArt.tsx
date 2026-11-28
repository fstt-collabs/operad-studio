import { LayersIcon } from './icons'

export function ProjectArt({ className = '' }: { className?: string }) {
  return (
    <div className={`project-art ${className}`}>
      <span className="iso-shadow" aria-hidden="true" />
      <div className="iso-scene" aria-hidden="true">
        <div className="iso-stack">
          <span className="iso-slab iso-slab--base" />
          <span className="iso-slab iso-slab--mid" />
          <span className="iso-slab iso-slab--top" />
        </div>
        <span className="iso-badge">
          <LayersIcon size={18} />
        </span>
      </div>
    </div>
  )
}
