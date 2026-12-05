import { useCallback, useRef, useState } from 'react'
import type { OnNodesChange } from '@xyflow/react'
import { CanvasHistory, withoutCanvasSelection, type CanvasGraph } from '@/lib/canvas-history'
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
  const dragStart = useRef<CanvasGraph | null>(null)

  const publish = useCallback((next: CanvasGraph) => {
    current.current = next
    setState({ graph: next, canUndo: history.canUndo, canRedo: history.canRedo })
  }, [history])

  const update = useCallback((edit: GraphEdit) => publish(edit(current.current)), [publish])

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
    history.record({
      ...graph,
      nodes: graph.nodes.map((node) => ({
        ...node,
        position: oldPositions.get(node.id) ?? node.position,
        dragging: false,
      })),
    })
  }, [history])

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

  return {
    ...state.graph, current, update, changeNodes, commit, reset, undo, redo,
    canUndo: state.canUndo, canRedo: state.canRedo,
  }
}
