import { useCallback, useRef, useState } from 'react'
import { applyNodeChanges, type Edge, type OnNodesChange } from '@xyflow/react'
import type { CanvasNode } from '@/lib/graph'

export type CanvasGraph = { nodes: CanvasNode[]; edges: Edge[] }
type GraphEdit = (current: CanvasGraph) => CanvasGraph

const HISTORY_LIMIT = 100

export function useCanvasHistory() {
  const [graph, setGraph] = useState<CanvasGraph>({ nodes: [], edges: [] })
  const current = useRef(graph)
  const past = useRef<CanvasGraph[]>([])
  const future = useRef<CanvasGraph[]>([])
  const dragStart = useRef<CanvasGraph | null>(null)

  const publish = useCallback((next: CanvasGraph) => {
    current.current = next
    setGraph(next)
  }, [])

  const update = useCallback((edit: GraphEdit) => publish(edit(current.current)), [publish])

  const remember = useCallback((previous: CanvasGraph) => {
    past.current = [...past.current.slice(1 - HISTORY_LIMIT), previous]
    future.current = []
  }, [])

  const changeNodes: OnNodesChange<CanvasNode> = useCallback((changes) => {
    const previous = current.current
    const nodes = applyNodeChanges(changes, previous.nodes)
    const positions = changes.filter((change) => change.type === 'position')
    if (positions.some((change) => change.dragging)) dragStart.current ??= previous
    if (positions.length > 0 && !nodes.some((node) => node.dragging)) {
      const before = dragStart.current ?? previous
      dragStart.current = null
      const oldPositions = new Map(before.nodes.map((node) => [node.id, node.position]))
      if (nodes.some(({ id, position }) => {
        const old = oldPositions.get(id)
        return old && (old.x !== position.x || old.y !== position.y)
      })) remember({ ...before, nodes: before.nodes.map((node) => ({ ...node, dragging: false })) })
    }
    publish({ ...previous, nodes })
  }, [publish, remember])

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
    dragStart.current = null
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
    ...graph, current, update, changeNodes, commit, reset, undo, redo,
    canUndo: past.current.length > 0, canRedo: future.current.length > 0,
  }
}
