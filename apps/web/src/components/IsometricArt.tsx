import type { CSSProperties } from 'react'

const palette = ['#6b70a8', '#4c8d84', '#a9824f', '#7c74a6', '#a06b78', '#5b7fa8']
const shapes = ['stack', 'cube', 'tile'] as const

function hashId(id: string): number {
  let hash = 2166136261
  for (const char of id) {
    hash ^= char.charCodeAt(0)
    hash = Math.imul(hash, 16777619)
  }
  return hash >>> 0
}

export function IsometricArt({ id }: { id: string }) {
  const hash = hashId(id)
  const shape = shapes[hash % shapes.length]!
  const color = palette[(hash >>> 8) % palette.length]!

  return (
    <div className="project-art" aria-hidden="true">
      <div className="iso-scene">
        <div
          className={`iso-shape iso-shape--${shape}`}
          style={{ '--accent': color } as CSSProperties}
        >
          {shape === 'stack' ? (
            <div className="iso-stack">
              <span className="iso-slab iso-slab--base" />
              <span className="iso-slab iso-slab--mid" />
              <span className="iso-slab iso-slab--top" />
            </div>
          ) : (
            <>
              <span className="iso-face iso-face--top" />
              <span className="iso-face iso-face--left" />
              <span className="iso-face iso-face--right" />
            </>
          )}
        </div>
      </div>
    </div>
  )
}
