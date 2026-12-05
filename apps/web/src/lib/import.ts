import type { BlockDefinition, BlockInstance, Link, PipelineDefinition, PortRef } from '../api/types'

type UnknownRecord = Record<string, unknown>

function isRecord(value: unknown): value is UnknownRecord {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function requiredString(value: unknown, label: string): string {
  if (typeof value !== 'string' || value.trim().length === 0) {
    throw new Error(`${label} must be a non-empty string.`)
  }
  return value.trim()
}

function finiteNumber(value: unknown, label: string): number {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    throw new Error(`${label} must be a finite number.`)
  }
  return value
}

function portRef(value: unknown, label: string): PortRef {
  if (!isRecord(value)) throw new Error(`${label} must be an object.`)
  const slot = value.slot
  if (slot != null && (typeof slot !== 'string' || !/^[a-zA-Z0-9_-]+$/.test(slot))) {
    throw new Error(`${label} slot must contain only letters, numbers, underscores, or hyphens.`)
  }
  return {
    block: requiredString(value.block, `${label} block`),
    port: requiredString(value.port, `${label} port`),
    ...(typeof slot === 'string' ? { slot } : {}),
  }
}

/**
 * Parses a definition exported from the workspace into a shape the canvas can
 * load. Invalid blocks and links are rejected with a readable message instead
 * of being silently dropped later by definitionToGraph.
 */
export function parsePipelineDefinition(text: string, blocks: BlockDefinition[]): PipelineDefinition {
  let parsed: unknown
  try {
    parsed = JSON.parse(text)
  } catch {
    throw new Error('That is not valid JSON.')
  }
  if (!isRecord(parsed)) throw new Error('Expected a JSON object.')
  const name = requiredString(parsed.name, 'Name')
  if (!Array.isArray(parsed.blocks)) throw new Error('"blocks" must be an array.')
  if (!Array.isArray(parsed.links)) throw new Error('"links" must be an array.')

  const catalog = new Map(blocks.map((block) => [block.id, block]))
  const ids = new Set<string>()

  const instances: BlockInstance[] = parsed.blocks.map((value, index) => {
    const label = `Block ${index + 1}`
    if (!isRecord(value)) throw new Error(`${label} must be an object.`)
    const id = requiredString(value.id, `${label} id`)
    if (ids.has(id)) throw new Error(`Duplicate block id "${id}".`)
    ids.add(id)
    const block = requiredString(value.block, `${label} block`)
    if (!catalog.has(block)) throw new Error(`Unknown block "${block}" in ${label}.`)
    const config = value.config == null ? {} : value.config
    if (!isRecord(config)) throw new Error(`${label} config must be an object.`)
    const rawPosition = value.position == null ? null : value.position
    const position = rawPosition === null ? null : {
      x: finiteNumber(isRecord(rawPosition) ? rawPosition.x : undefined, `${label} position x`),
      y: finiteNumber(isRecord(rawPosition) ? rawPosition.y : undefined, `${label} position y`),
    }
    return { id, block, config, position }
  })

  const slots = new Set<string>()
  const links: Link[] = parsed.links.map((value, index) => {
    const label = `Link ${index + 1}`
    if (!isRecord(value)) throw new Error(`${label} must be an object.`)
    const link: Link = {
      source: portRef(value.source, `${label} source`),
      target: portRef(value.target, `${label} target`),
    }
    for (const ref of [link.source, link.target]) {
      if (!ids.has(ref.block)) throw new Error(`${label} references missing block "${ref.block}".`)
    }
    const source = instances.find((instance) => instance.id === link.source.block)
    const target = instances.find((instance) => instance.id === link.target.block)
    if (source && !catalog.get(source.block)?.outputs.some((port) => port.name === link.source.port)) {
      throw new Error(`${label} references unknown output "${link.source.port}" on "${source.block}".`)
    }
    const input = target && catalog.get(target.block)?.inputs.find((port) => port.name === link.target.port)
    if (!input) {
      throw new Error(`${label} references unknown input "${link.target.port}" on "${target?.block}".`)
    }
    if (link.source.slot) throw new Error(`${label} output cannot reference a slot.`)
    if (Boolean(input.repeatable) !== Boolean(link.target.slot)) {
      throw new Error(`${label} input "${input.name}" ${input.repeatable ? 'requires a slot id' : 'cannot reference a slot'}.`)
    }
    if (link.target.slot) {
      const key = JSON.stringify([link.target.block, input.name, link.target.slot])
      if (slots.has(key)) throw new Error(`${label} reuses slot "${link.target.slot}" on input "${input.name}".`)
      slots.add(key)
    }
    return link
  })

  return { name, blocks: instances, links }
}
