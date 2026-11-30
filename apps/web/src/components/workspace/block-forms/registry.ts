import type { ReactNode } from 'react'
import type { LucideIcon } from 'lucide-react'
import type { ArtifactInfo, BlockDefinition, DataFileInfo } from '../../../api/types'
import type { CanvasNode } from '../../../lib/graph'
import type { FieldSpec } from './schema'

/** Everything a block-specific section may need to render itself. */
export type BlockEditorContext = {
  definition: BlockDefinition
  node: CanvasNode
  config: Record<string, unknown>
  files: DataFileInfo[]
  artifacts: ArtifactInfo[]
  /** Change one value in the block's config. */
  onChange: (key: string, value: unknown) => void
}

/** Props given to a control that replaces the generic field control. */
export type FieldEditorContext = {
  spec: FieldSpec
  value: unknown
  config: Record<string, unknown>
  files: DataFileInfo[]
  artifacts: ArtifactInfo[]
  /** Change this field only. */
  setValue: (value: unknown) => void
  /** Change any field, for editors that span more than one config key. */
  onChange: (key: string, value: unknown) => void
}

export type FieldEditor = (context: FieldEditorContext) => ReactNode

export type FieldEditorConfig = {
  label?: string
  description?: string
  /** Hide the field but keep its stored value. */
  hidden?: boolean
  /** Lay the control out beside its label, like a switch. */
  inline?: boolean
  render?: FieldEditor
}

export type FieldGroup = {
  id: string
  label: string
  fields: string[]
  defaultOpen?: boolean
}

export type EditorSection = {
  id: string
  title: string
  icon?: LucideIcon
  defaultOpen?: boolean
  render: (context: BlockEditorContext) => ReactNode
}

/**
 * A block editor is declarative: it orders, relabels, groups or replaces
 * schema fields, and can add extra sections. The generic schema form is the
 * fallback, so a block only needs a registration when its UI needs a touch.
 */
export type BlockEditorRegistration = {
  /** Exact block ids, e.g. ['data.filter_rows']. */
  blocks?: string[]
  /** Prefix matches for a whole family, e.g. ['viz.']. Longest prefix wins. */
  families?: string[]
  /** Field order; unlisted fields keep their schema order and come last. */
  order?: string[]
  fields?: Record<string, FieldEditorConfig>
  /** Group fields into cards; ungrouped fields land in "Other". */
  groups?: FieldGroup[]
  /** Extra cards shown after the settings. */
  sections?: EditorSection[]
}

const registrations: BlockEditorRegistration[] = []

export function registerBlockEditor(registration: BlockEditorRegistration): void {
  registrations.push(registration)
}

function longestFamily(registration: BlockEditorRegistration): number {
  return (registration.families ?? []).reduce((longest, prefix) => Math.max(longest, prefix.length), 0)
}

export function editorFor(blockId: string): BlockEditorRegistration | undefined {
  // Later registrations can override earlier ones for the same block.
  const exact = [...registrations].reverse().find((item) => item.blocks?.includes(blockId))
  if (exact) return exact
  const families = registrations.filter((item) => item.families?.some((prefix) => blockId.startsWith(prefix)))
  if (families.length === 0) return undefined
  return families.reduce((best, current) => longestFamily(current) > longestFamily(best) ? current : best)
}
