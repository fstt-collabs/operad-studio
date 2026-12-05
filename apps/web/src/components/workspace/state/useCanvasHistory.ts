import { useCallback, useRef, useState } from 'react'
import type { OnNodesChange } from '@xyflow/react'
import {
  beforeCanvasMove,
  CanvasHistory,
  captureCanvasPositions,
  withoutCanvasSelection,
  type CanvasGraph,
  type CanvasPositions,
} from '@/lib/canvas-history'
import type { CanvasNode } from '@/lib/graph'

type GraphEdit = (current: CanvasGraph) => CanvasGraph

export function useCanvasHistory() {
  const [state, setState] = useState({
    graph: { nodes: [], edges: [] } as CanvasGraph,
    canUndo: false,
    canRedo: false,
  })
  const current = useRef(state.graph)
  const [history] = useState(() => new CanvasHistory<CanvasGraph>())
  const dragStart = useRef<CanvasPositions | null>(null)

  const publish = useCallback((next: CanvasGraph) => {
    current.current = next
    setState({ graph: next, canUndo: history.canUndo, canRedo: history.canRedo })
  }, [history])

  const update = useCallback((edit: GraphEdit) => publish(edit(current.current)), [publish])

  const finishDrag = useCallback((graph: CanvasGraph) => {
    const positions = dragStart.current
    dragStart.current = null
    const previous = positions && beforeCanvasMove(graph, positions)
    if (previous) history.record(previous)
  }, [history])

  const changeNodes: OnNodesChange<CanvasNode> = useCallback((changes) => {
    if (changes.isEmpty()) return
    const previous = current.current
    const nodes = changes.applyTo(previous.nodes)
    const positions = changes.getByType('position')
    const next = { ...previous, nodes }
    if (positions.length > 0) dragStart.current ??= captureCanvasPositions(previous.nodes)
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
    history.record({
      ...previous,
      nodes: previous.nodes.some((node) => node.dragging)
        ? previous.nodes.map((node) => node.dragging ? { ...node, dragging: false } : node)
        : previous.nodes,
    })
    publish(next)
  }, [finishDrag, history, publish])

  const reset = useCallback((next: CanvasGraph) => {
    history.clear()
    dragStart.current = null
    publish(next)
  }, [history, publish])

  const undo = useCallback(() => {
    if (current.current.nodes.some((node) => node.dragging)) return false
    const previous = history.undo(current.current)
    if (!previous) return false
    publish(withoutCanvasSelection(previous))
    return true
  }, [history, publish])

  const redo = useCallback(() => {
    if (current.current.nodes.some((node) => node.dragging)) return false
    const next = history.redo(current.current)
    if (!next) return false
    publish(withoutCanvasSelection(next))
    return true
  }, [history, publish])

  const dragging = state.graph.nodes.some((node) => node.dragging)
  return {
    ...state.graph, current, update, changeNodes, commit, reset, undo, redo,
    canUndo: !dragging && state.canUndo, canRedo: !dragging && state.canRedo,
  }
}
