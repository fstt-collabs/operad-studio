import { useRef, useState, type PointerEvent as ReactPointerEvent } from 'react'

function clamp(value: number, min: number, max: number): number {
  return Math.max(min, Math.min(max, value))
}

export function usePanelSize(options: {
  key: string
  initial: number
  min: number
  max: number
  axis?: 'x' | 'y'
  invert?: boolean
}) {
  const { key, initial, min, max, axis = 'x', invert = false } = options
  const [size, setSize] = useState(() => {
    try {
      const stored = Number(localStorage.getItem(key))
      if (Number.isFinite(stored) && stored > 0) return clamp(stored, min, max)
    } catch {
      // Storage can be unavailable; the default still works.
    }
    return initial
  })
  const start = useRef({ position: 0, size: 0 })
  const latest = useRef(size)

  function begin(event: ReactPointerEvent<HTMLDivElement>) {
    if (event.button !== 0) return
    event.preventDefault()
    event.currentTarget.setPointerCapture(event.pointerId)
    start.current = { position: axis === 'x' ? event.clientX : event.clientY, size: latest.current }
  }

  function move(event: ReactPointerEvent<HTMLDivElement>) {
    if (!event.currentTarget.hasPointerCapture(event.pointerId)) return
    const position = axis === 'x' ? event.clientX : event.clientY
    const delta = invert ? start.current.position - position : position - start.current.position
    const next = clamp(start.current.size + delta, min, max)
    latest.current = next
    setSize(next)
  }

  function end(event: ReactPointerEvent<HTMLDivElement>) {
    if (!event.currentTarget.hasPointerCapture(event.pointerId)) return
    event.currentTarget.releasePointerCapture(event.pointerId)
    try {
      localStorage.setItem(key, String(latest.current))
    } catch {
      // Persistence is best-effort.
    }
  }

  function nudge(delta: number) {
    const next = clamp(latest.current + delta, min, max)
    latest.current = next
    setSize(next)
    try {
      localStorage.setItem(key, String(next))
    } catch {
      // Persistence is best-effort.
    }
  }

  return { size, begin, move, end, nudge }
}
