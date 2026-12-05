import { useCallback, useRef, useState } from 'react'
import type { Edge } from '@xyflow/react'
import type { CanvasNode } from '@/lib/graph'

export type CanvasGraph = { nodes: CanvasNode[]; edges: Edge[] }
type GraphEdit = (current: CanvasGraph) => CanvasGraph

const HISTORY_LIMIT = 100

export function useCanvasHistory() {
  const [graph, setGraph] = useState<CanvasGraph>({ nodes: [], edges: [] })
  const current = useRef(graph)
  const past = useRef<CanvasGraph[]>([])
  const future = useRef<CanvasGraph[]>([])

  const publish = useCallback((next: CanvasGraph) => {
    current.current = next
    setGraph(next)
  }, [])

  const update = useCallback((edit: GraphEdit) => publish(edit(current.current)), [publish])

  const remember = useCallback((previous: CanvasGraph) => {
    past.current = [...past.current.slice(1 - HISTORY_LIMIT), previous]
    future.current = []
  }, [])

  const commit = useCallback((edit: GraphEdit) => {
    const previous = current.current
    const next = edit(previous)
    if (next.nodes === previous.nodes && next.edges === previous.edges) return
    remember(previous)
    publish(next)
  }, [publish, remember])

  const reset = useCallback((next: CanvasGraph) => {
    past.current = []
    future.current = []
    publish(next)
  }, [publish])

  const undo = useCallback(() => {
    const previous = past.current.pop()
    if (!previous) return
    future.current.push(current.current)
    publish(previous)
  }, [publish])

  const redo = useCallback(() => {
    const next = future.current.pop()
    if (!next) return
    past.current.push(current.current)
    publish(next)
  }, [publish])

  return {
    ...graph, current, update, remember, commit, reset, undo, redo,
    canUndo: past.current.length > 0, canRedo: future.current.length > 0,
  }
}
