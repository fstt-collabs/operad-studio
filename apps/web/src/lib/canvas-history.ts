import type { Edge } from '@xyflow/react'
import type { CanvasNode } from './graph'

export type CanvasGraph = { nodes: CanvasNode[]; edges: Edge[] }

const HISTORY_LIMIT = 100

export function withoutCanvasSelection(graph: CanvasGraph): CanvasGraph {
  const nodes = graph.nodes.some((node) => node.selected)
    ? graph.nodes.map((node) => node.selected ? { ...node, selected: false } : node)
    : graph.nodes
  const edges = graph.edges.some((edge) => edge.selected)
    ? graph.edges.map((edge) => edge.selected ? { ...edge, selected: false } : edge)
    : graph.edges
  return nodes === graph.nodes && edges === graph.edges ? graph : { nodes, edges }
}

export type CanvasPositions = Map<string, CanvasNode['position']>

export function captureCanvasPositions(nodes: CanvasNode[]): CanvasPositions {
  return new Map(nodes.map(({ id, position }) => [id, { ...position }]))
}

export function beforeCanvasMove(graph: CanvasGraph, positions: CanvasPositions): CanvasGraph | null {
  const moved = graph.nodes.some(({ id, position }) => {
    const previous = positions.get(id)
    return previous && (previous.x !== position.x || previous.y !== position.y)
  })
  if (!moved) return null
  return {
    ...graph,
    nodes: graph.nodes.map((node) => ({
      ...node,
      position: positions.get(node.id) ?? node.position,
      dragging: false,
    })),
  }
}

export class CanvasHistory<T extends object> {
  readonly #past: T[] = []
  readonly #future: T[] = []

  get canUndo(): boolean {
    return this.#past.length > 0
  }

  get canRedo(): boolean {
    return this.#future.length > 0
  }

  record(previous: T): void {
    if (this.#past.length === HISTORY_LIMIT) this.#past.shift()
    this.#past.push(previous)
    this.#future.length = 0
  }

  undo(current: T): T | null {
    const previous = this.#past.pop()
    if (!previous) return null
    this.#future.push(current)
    return previous
  }

  redo(current: T): T | null {
    const next = this.#future.pop()
    if (!next) return null
    this.#past.push(current)
    return next
  }

  clear(): void {
    this.#past.length = 0
    this.#future.length = 0
  }
}
