import type { Connection, Edge, Node } from '@xyflow/react'
import type {
  BlockDefinition,
  BlockInstance,
  IssueSide,
  Link,
  PipelineDefinition,
  RunStatus,
} from '../api/types'
import { areTypesCompatible } from './blocks.ts'
import { stableJson } from './json.ts'

export type PipelineNodeData = {
  definition: BlockDefinition
  config: Record<string, unknown>
  blockVersion?: string | null
  runStatus?: RunStatus
  runError?: string | null
  runOutputs?: Record<string, unknown>
  hasIssue?: boolean
  focusedPort?: { port: string; side: IssueSide }
  inputGroups?: {
    edges: Edge[]
    moveSlot: (id: string, neighborId: string) => void
    removeSlot: (id: string) => void
    highlightSlot: (id: string | null) => void
  }
}

export type CanvasNode = Node<PipelineNodeData, 'pipelineBlock'>
export type EdgeStyle = 'bezier' | 'orthogonal'

export function styleEdges(edges: Edge[], style: EdgeStyle): Edge[] {
  return edges.map((edge) => {
    if (style === 'bezier') return edge.type === 'default' ? edge : { ...edge, type: 'default' }
    return {
      ...edge,
      type: 'smoothstep',
      pathOptions: { borderRadius: 12, offset: 20 },
    } as Edge
  })
}

export function createNode(
  instance: BlockInstance,
  definition: BlockDefinition,
  index: number,
  position?: { x: number; y: number },
): CanvasNode {
  return {
    id: instance.id,
    type: 'pipelineBlock',
    position: position ?? instance.position ?? { x: (index % 3) * 300, y: Math.floor(index / 3) * 200 },
    data: {
      definition,
      config: instance.config,
      blockVersion: instance.block_version ?? null,
    },
  }
}

/** Stand-in for a block the current catalog no longer contains.

 * Kept on the canvas (with ports synthesized from its links) so its config
 * and wiring survive a round-trip instead of being silently dropped. */
function placeholderDefinition(instanceId: string, blockId: string, links: Link[]): BlockDefinition {
  const ports = (pick: (link: Link) => { block: string; port: string; slot?: string | null }) => {
    const byName = new Map<string, BlockDefinition['inputs'][number]>()
    for (const link of links) {
      const ref = pick(link)
      if (ref.block !== instanceId || byName.has(ref.port)) continue
      byName.set(ref.port, {
        name: ref.port,
        data_type: { kind: 'any' },
        required: false,
        ...(ref.slot ? { repeatable: true } : {}),
      })
    }
    return [...byName.values()]
  }
  return {
    id: blockId,
    name: blockId,
    version: 'unknown',
    description: 'This block is not in the current catalog.',
    category: 'Unknown',
    inputs: ports((link) => link.target),
    outputs: ports((link) => link.source),
    config_schema: { type: 'object', properties: {} },
  }
}

export function definitionToGraph(
  definition: PipelineDefinition,
  definitions: BlockDefinition[],
): { nodes: CanvasNode[]; edges: Edge[] } {
  const byId = new Map(definitions.map((item) => [item.id, item]))
  const positioned = definition.blocks.every((block) => block.position != null)
  const nodes = definition.blocks.map((block, index) =>
    createNode(block, byId.get(block.block) ?? placeholderDefinition(block.id, block.block, definition.links), index))
  const seenEdgeIds = new Map<string, number>()
  const edges: Edge[] = definition.links.map((link) => {
    const baseId = link.target.slot
      ? `slot:${link.target.block}:${link.target.port}:${link.target.slot}`
      : `${link.source.block}:${link.source.port}->${link.target.block}:${link.target.port}`
    const count = (seenEdgeIds.get(baseId) ?? 0) + 1
    seenEdgeIds.set(baseId, count)
    return {
      id: count > 1 ? `${baseId}#${count}` : baseId,
      source: link.source.block,
      sourceHandle: `out:${link.source.port}`,
      target: link.target.block,
      targetHandle: `in:${link.target.port}`,
      data: link.target.slot ? { slot: link.target.slot } : undefined,
    }
  })
  if (positioned) return { nodes, edges }
  const positions = layoutGraph(nodes, edges)
  return {
    nodes: nodes.map((node, index) => definition.blocks[index].position == null
      ? { ...node, position: positions.get(node.id) ?? node.position }
      : node),
    edges,
  }
}

export function graphToDefinition(name: string, nodes: CanvasNode[], edges: Edge[]): PipelineDefinition {
  const links: Link[] = edges.flatMap((edge) => {
    const sourcePort = edge.sourceHandle?.replace(/^out:/, '')
    const targetPort = edge.targetHandle?.replace(/^in:/, '')
    const slot = edge.data?.slot
    if (!sourcePort || !targetPort) return []
    return [{
      source: { block: edge.source, port: sourcePort },
      target: {
        block: edge.target,
        port: targetPort,
        ...(typeof slot === 'string' ? { slot } : {}),
      },
    }]
  })
  return {
    name: name.trim(),
    blocks: nodes.map((node) => ({
      id: node.id,
      block: node.data.definition.id,
      config: node.data.config,
      position: { x: Math.round(node.position.x), y: Math.round(node.position.y) },
      block_version: node.data.blockVersion ?? null,
    })),
    links,
  }
}

export function samePipelineGraph(left: PipelineDefinition, right: PipelineDefinition): boolean {
  const serialize = (definition: PipelineDefinition) => {
    const blocks = definition.blocks
      .map(({ id, block, config }) => ({ id, block, config }))
      .sort((a, b) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0))
    // Link order is semantic only within a repeatable input, so stable-sort
    // by target (and source for plain links) while keeping the relative
    // order of repeatable links to the same target untouched.
    const links = definition.links
      .map((link) => ({
        group: link.target.slot
          ? `repeatable:${link.target.block}:${link.target.port}`
          : `link:${link.target.block}:${link.target.port}:${link.source.block}:${link.source.port}`,
        link,
      }))
      .sort((a, b) => (a.group < b.group ? -1 : a.group > b.group ? 1 : 0))
      .map(({ link }) => link)
    return stableJson({ blocks, links })
  }
  return serialize(left) === serialize(right)
}

export function uniquePipelineName(used: string[], base = 'New pipeline'): string {
  const names = new Set(used.map((name) => name.trim().toLowerCase()))
  const chars = [...base]
  let name = chars.slice(0, 100).join('').trimEnd()
  let index = 2
  while (names.has(name.toLowerCase())) {
    const suffix = ` ${index++}`
    name = `${chars.slice(0, 100 - suffix.length).join('').trimEnd()}${suffix}`
  }
  return name
}

export function nextBlockId(nodes: readonly Pick<CanvasNode, 'id'>[], base = 'block'): string {
  const used = new Set(nodes.map((node) => node.id))
  const clean = base.trim().toLowerCase().replace(/[^a-z0-9_]+/g, '_').replace(/^_+|_+$/g, '')
  const normalized = /^[a-z]/.test(clean) ? clean : clean ? `block_${clean}` : 'block'
  if (!used.has(normalized)) return normalized
  let index = 2
  while (used.has(`${normalized}_${index}`)) index += 1
  return `${normalized}_${index}`
}

export function layoutGraph(nodes: CanvasNode[], edges: Edge[]): Map<string, { x: number; y: number }> {
  const incoming = new Map(nodes.map((node) => [node.id, 0]))
  const outgoing = new Map(nodes.map((node) => [node.id, [] as string[]]))
  for (const edge of edges) {
    if (!outgoing.has(edge.source) || !incoming.has(edge.target)) continue
    outgoing.get(edge.source)?.push(edge.target)
    incoming.set(edge.target, (incoming.get(edge.target) ?? 0) + 1)
  }
  const ready = nodes.filter((node) => incoming.get(node.id) === 0).map((node) => node.id)
  const ranks = new Map(ready.map((id) => [id, 0]))
  for (const id of ready) {
    for (const target of outgoing.get(id) ?? []) {
      const remaining = (incoming.get(target) ?? 0) - 1
      incoming.set(target, remaining)
      ranks.set(target, Math.max(ranks.get(target) ?? 0, (ranks.get(id) ?? 0) + 1))
      if (remaining === 0) ready.push(target)
    }
  }
  const unresolved = ready.reduce((rank, id) => Math.max(rank, (ranks.get(id) ?? 0) + 1), 0)
  const columnWidth = nodes.reduce((width, node) => Math.max(width, node.measured?.width ?? 0), 224) + 80
  const bottoms = new Map<number, number>()
  return new Map(nodes.map((node) => {
    const rank = incoming.get(node.id) === 0 ? (ranks.get(node.id) ?? 0) : unresolved
    const y = bottoms.get(rank) ?? 0
    const { inputs, outputs } = node.data.definition
    const portRows = Math.max(inputs.length, outputs.length)
    // Estimate the header, footer, and port rows before React Flow measures the block.
    const estimatedHeight = 82 + (portRows > 0 ? 9 + portRows * 28 : 0)
    bottoms.set(rank, y + (node.measured?.height ?? estimatedHeight) + 48)
    return [node.id, { x: rank * columnWidth, y }]
  }))
}

export function isConnectionCompatible(
  connection: Connection | Edge,
  nodes: CanvasNode[],
  definitions: Map<string, BlockDefinition>,
  edges: Edge[],
): boolean {
  if (!connection.source || !connection.target || !connection.sourceHandle || !connection.targetHandle) return false
  const sourceNode = nodes.find((node) => node.id === connection.source)
  const targetNode = nodes.find((node) => node.id === connection.target)
  if (!sourceNode || !targetNode || sourceNode.id === targetNode.id) return false
  const sourceName = connection.sourceHandle.replace(/^out:/, '')
  const targetName = connection.targetHandle.replace(/^in:/, '')
  const sourcePort = definitions.get(sourceNode.data.definition.id)?.outputs.find((port) => port.name === sourceName)
  const targetPort = definitions.get(targetNode.data.definition.id)?.inputs.find((port) => port.name === targetName)
  if (!sourcePort || !targetPort) return false
  if (!targetPort.repeatable && edges.some(
    (edge) => edge.target === connection.target && edge.targetHandle === connection.targetHandle,
  )) return false
  return [targetPort.data_type, ...(targetPort.alternative_types ?? [])]
    .some((type) => areTypesCompatible(sourcePort.data_type, type))
}

type Decoration = { signature: string; node: CanvasNode }
const decorationCache = new WeakMap<CanvasNode, Decoration>()

export function decorateNodes(
  nodes: CanvasNode[],
  blocks: Array<{ block: string; status: RunStatus; error: string | null; outputs: Record<string, unknown> }>,
): CanvasNode[] {
  const byBlock = new Map(blocks.map((block) => [block.block, block]))
  return nodes.map((node) => {
    const result = byBlock.get(node.id)
    if (!result) return node
    const signature = `${result.status}|${result.error}|${JSON.stringify(result.outputs)}`
    const cached = decorationCache.get(node)
    if (cached && cached.signature === signature) return cached.node
    const decorated: CanvasNode = {
      ...node,
      data: {
        ...node.data,
        runStatus: result.status,
        runError: result.error,
        runOutputs: result.outputs,
      },
    }
    decorationCache.set(node, { signature, node: decorated })
    return decorated
  })
}
