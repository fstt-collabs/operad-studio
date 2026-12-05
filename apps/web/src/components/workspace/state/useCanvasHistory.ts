import { useCallback, useRef, useState } from 'react'
import type { Edge, OnNodesChange } from '@xyflow/react'
import type { CanvasNode } from '@/lib/graph'

export type CanvasGraph = { nodes: CanvasNode[]; edges: Edge[] }
type GraphEdit = (current: CanvasGraph) => CanvasGraph

const HISTORY_LIMIT = 100

export function useCanvasHistory() {
  const [state, setState] = useState({
    graph: { nodes: [], edges: [] } as CanvasGraph,
    canUndo: false,
    canRedo: false,
  })
  const current = useRef(state.graph)
  const past = useRef<CanvasGraph[]>([])
  const future = useRef<CanvasGraph[]>([])
  const dragStart = useRef<CanvasGraph | null>(null)

  const publish = useCallback((next: CanvasGraph) => {
    current.current = next
    setState({ graph: next, canUndo: past.current.length > 0, canRedo: future.current.length > 0 })
  }, [])

  const update = useCallback((edit: GraphEdit) => publish(edit(current.current)), [publish])

  const remember = useCallback((previous: CanvasGraph) => {
    past.current = [...past.current.slice(1 - HISTORY_LIMIT), previous]
    future.current = []
  }, [])

  const finishDrag = useCallback((graph: CanvasGraph) => {
    const positions = dragStart.current
    dragStart.current = null
    if (!positions) return
    const before = positions.nodes
    const oldPositions = new Map(before.map((node) => [node.id, node.position]))
    if (!graph.nodes.some(({ id, position }) => {
      const old = oldPositions.get(id)
      return old && (old.x !== position.x || old.y !== position.y)
    })) return
    remember({
      ...graph,
      nodes: graph.nodes.map((node) => ({
        ...node,
        position: oldPositions.get(node.id) ?? node.position,
        dragging: false,
      })),
    })
  }, [remember])

  const changeNodes: OnNodesChange<CanvasNode> = useCallback((changes) => {
    const previous = current.current
    const nodes = changes.applyTo(previous.nodes)
    const positions = changes.getByType('position')
    const next = { ...previous, nodes }
    if (positions.length > 0) dragStart.current ??= previous
    if (positions.length > 0 && !nodes.some((node) => node.dragging)) {
      finishDrag(next)
    }
    publish(next)
  }, [finishDrag, publish])

  const commit = useCallback((edit: GraphEdit) => {
    const previous = current.current
    const next = edit(previous)
    if (next.nodes === previous.nodes && next.edges === previous.edges) return
    finishDrag(previous)
    remember({
      ...previous,
      nodes: previous.nodes.some((node) => node.dragging)
        ? previous.nodes.map((node) => node.dragging ? { ...node, dragging: false } : node)
        : previous.nodes,
    })
    publish(next)
  }, [finishDrag, publish, remember])

  const reset = useCallback((next: CanvasGraph) => {
    past.current = []
    future.current = []
    dragStart.current = null
    publish(next)
  }, [publish])

  const undo = useCallback(() => {
    if (current.current.nodes.some((node) => node.dragging)) return false
    const previous = past.current.pop()
    if (!previous) return false
    future.current.push(current.current)
    publish(previous)
    return true
  }, [publish])

  const redo = useCallback(() => {
    if (current.current.nodes.some((node) => node.dragging)) return false
    const next = future.current.pop()
    if (!next) return false
    past.current.push(current.current)
    publish(next)
    return true
  }, [publish])

  return {
    ...state.graph, current, update, changeNodes, commit, reset, undo, redo,
    canUndo: state.canUndo, canRedo: state.canRedo,
  }
}
