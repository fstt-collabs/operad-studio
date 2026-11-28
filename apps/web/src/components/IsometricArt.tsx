import type { CSSProperties } from 'react'

const palette = ['#6b70a8', '#4c8d84', '#a9824f', '#7c74a6', '#a06b78', '#5b7fa8']

function hashId(id: string): number {
  let hash = 0
  for (const char of id) hash = (hash * 31 + char.charCodeAt(0)) % 997
  return hash
}

export function IsometricArt({ id }: { id: string }) {
  const start = hashId(id) % palette.length
  const colors = [0, 2, 4].map((step) => palette[(start + step) % palette.length]!)

  return (
    <div className="project-art" aria-hidden="true">
      <div className="iso-scene">
        {colors.map((color, index) => (
          <div
            key={index}
            className={`iso-object iso-object--${index}`}
            style={{ '--accent': color } as CSSProperties}
          >
            <div className="iso-stack">
              <span className="iso-slab iso-slab--base" />
              <span className="iso-slab iso-slab--mid" />
              <span className="iso-slab iso-slab--top" />
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
