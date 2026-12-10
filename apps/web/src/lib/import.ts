import type { BlockDefinition, BlockInstance, Link, PipelineDefinition, PortRef, ProjectContext } from '../api/types'
import { areTypesCompatible } from './blocks.ts'

type UnknownRecord = Record<string, unknown>
const PIPELINE_FORMAT = 'operad-studio/pipeline'
const PIPELINE_VERSION = 1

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
export function serializePipelineDefinition(definition: PipelineDefinition): string {
  return JSON.stringify({ format: PIPELINE_FORMAT, version: PIPELINE_VERSION, definition }, null, 2)
}

export function parsePipelineDefinition(text: string, blocks: BlockDefinition[]): PipelineDefinition {
  let parsed: unknown
  try {
    parsed = JSON.parse(text.replace(/^\uFEFF/, ''), (key, value: unknown): unknown => {
      if (typeof value === 'number' && !Number.isFinite(value)) {
        throw new RangeError(`"${key}" contains a number outside the supported range.`)
      }
      return value
    })
  } catch (error) {
    if (error instanceof RangeError && error.message.endsWith('outside the supported range.')) throw error
    throw new Error('That is not valid JSON.')
  }
  if (!isRecord(parsed)) throw new Error('Expected a JSON object.')
  if (!('format' in parsed)) return parseDefinition(parsed, blocks)
  if (parsed.format !== PIPELINE_FORMAT) {
    throw new Error('This file is not a pipeline definition. Use Import project for project ZIP archives.')
  }
  if (parsed.version !== PIPELINE_VERSION) {
    throw new Error(`Unsupported pipeline format version ${String(parsed.version).slice(0, 40)}. This app supports version ${PIPELINE_VERSION}.`)
  }
  if (!isRecord(parsed.definition)) throw new Error('Expected a pipeline definition object.')
  return parseDefinition(parsed.definition, blocks)
}

export function resolvePipelineResources(
  definition: PipelineDefinition, context: ProjectContext,
): { definition: PipelineDefinition; warnings: string[] } {
  const files = new Set(context.data_files.map((file) => file.id))
  const artifacts = new Set(context.artifacts.filter((artifact) => !artifact.pruned_at).map((artifact) => artifact.id))
  const warnings: string[] = []
  const blocks = definition.blocks.map((block) => {
    const { id } = block
    const config = { ...block.config }
    if (typeof config.file_id === 'string' && config.file_id && !files.has(config.file_id)) {
      warnings.push(`${id}: upload and select a replacement data file in this project.`)
      delete config.file_id
    }
    if (typeof config.artifact_id === 'string' && config.artifact_id && !artifacts.has(config.artifact_id)) {
      warnings.push(`${id}: regenerate or select a replacement artifact in this project.`)
      delete config.artifact_id
    }
    return { ...block, config }
  })
  return { definition: { ...definition, blocks }, warnings }
}

function parseDefinition(parsed: UnknownRecord, blocks: BlockDefinition[]): PipelineDefinition {
  const name = requiredString(parsed.name, 'Name')
  if ([...name].length > 100) throw new Error('Name must be at most 100 characters.')
  if (!Array.isArray(parsed.blocks)) throw new Error('"blocks" must be an array.')
  if (!Array.isArray(parsed.links)) throw new Error('"links" must be an array.')

  const catalog = new Map(blocks.map((block) => [block.id, block]))
  const ids = new Set<string>()

  const instances: BlockInstance[] = parsed.blocks.map((value, index) => {
    const label = `Block ${index + 1}`
    if (!isRecord(value)) throw new Error(`${label} must be an object.`)
    const id = requiredString(value.id, `${label} id`)
    if (!/^[a-z][a-z0-9_]*$/.test(id)) {
      throw new Error(`${label} id "${id}" must start with a lowercase letter and use only lowercase letters, digits, and underscores.`)
    }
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
    const version = value.block_version
    if (version != null && (typeof version !== 'string' || !version.trim() || [...version].length > 100)) {
      throw new Error(`${label} has an invalid block version.`)
    }
    return { id, block, config, position, block_version: version ?? null }
  })

  const byId = new Map(instances.map((instance) => [instance.id, instance]))
  const slots = new Set<string>()
  const seenLinks = new Set<string>()
  const occupiedInputs = new Set<string>()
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
    if (link.source.block === link.target.block) {
      throw new Error(`${label} connects block "${link.source.block}" to itself.`)
    }
    const source = byId.get(link.source.block)
    const target = byId.get(link.target.block)
    const output = source && catalog.get(source.block)?.outputs.find((port) => port.name === link.source.port)
    if (!output) {
      throw new Error(`${label} references unknown output "${link.source.port}" on "${source?.block}".`)
    }
    const input = target && catalog.get(target.block)?.inputs.find((port) => port.name === link.target.port)
    if (!input) {
      throw new Error(`${label} references unknown input "${link.target.port}" on "${target?.block}".`)
    }
    if (link.source.slot) throw new Error(`${label} output cannot reference a slot.`)
    if (Boolean(input.repeatable) !== Boolean(link.target.slot)) {
      throw new Error(`${label} input "${input.name}" ${input.repeatable ? 'requires a slot id' : 'cannot reference a slot'}.`)
    }
    const compatible = [input.data_type, ...(input.alternative_types ?? [])]
      .some((type) => areTypesCompatible(output.data_type, type))
    if (!compatible) {
      throw new Error(
        `${label} connects incompatible types: "${output.name}" cannot feed "${input.name}".`,
      )
    }
    const linkKey = JSON.stringify([
      link.source.block, link.source.port, link.target.block, link.target.port, link.target.slot ?? '',
    ])
    if (seenLinks.has(linkKey)) throw new Error(`${label} duplicates an earlier link.`)
    seenLinks.add(linkKey)
    if (!input.repeatable) {
      const inputKey = JSON.stringify([link.target.block, input.name])
      if (occupiedInputs.has(inputKey)) {
        throw new Error(`${label} is a second link into input "${input.name}" on "${link.target.block}".`)
      }
      occupiedInputs.add(inputKey)
    }
    if (link.target.slot) {
      const key = JSON.stringify([link.target.block, input.name, link.target.slot])
      if (slots.has(key)) throw new Error(`${label} reuses slot "${link.target.slot}" on input "${input.name}".`)
      slots.add(key)
    }
    return link
  })

  const successors = new Map<string, string[]>(instances.map((instance) => [instance.id, []]))
  const incoming = new Map(instances.map(({ id }) => [id, 0]))
  for (const { source, target } of links) {
    successors.get(source.block)?.push(target.block)
    incoming.set(target.block, (incoming.get(target.block) ?? 0) + 1)
  }
  const ready = instances.filter(({ id }) => incoming.get(id) === 0).map(({ id }) => id)
  for (const id of ready) {
    for (const next of successors.get(id) ?? []) {
      const remaining = (incoming.get(next) ?? 0) - 1
      incoming.set(next, remaining)
      if (remaining === 0) ready.push(next)
    }
  }
  if (ready.length !== instances.length) throw new Error('Links form a cycle.')

  return { name, blocks: instances, links }
}
