import { SlidersHorizontal } from 'lucide-react'
// Importing the form also loads every block-specific editor registration.
import './editors'
import type { ArtifactInfo, BlockDefinition, DataFileInfo } from '../../../api/types'
import { getConfigSchema } from '../../../lib/blocks'
import {
  ArrayControl,
  BooleanControl,
  EnumControl,
  FieldShell,
  NumberControl,
  ObjectControl,
  ReferenceControl,
  TextControl,
  UnionControl,
} from './controls'
import { InspectorSection } from '../InspectorSection'
import { editorFor, type BlockEditorRegistration } from './registry'
import { descriptionText, describeField, type FieldSpec } from './schema'

type FieldEntry = { key: string; spec: FieldSpec }
type FieldCard = { id: string; label: string; fields: FieldEntry[]; defaultOpen?: boolean }

export function ConfigForm({ definition, config, files, artifacts, onChange, registration }: {
  definition: BlockDefinition
  config: Record<string, unknown>
  files: DataFileInfo[]
  artifacts: ArtifactInfo[]
  onChange: (key: string, value: unknown) => void
  /** Passed by the inspector so both views resolve the same editor. */
  registration?: BlockEditorRegistration
}) {
  const editor = registration ?? editorFor(definition.id)
  const schema = getConfigSchema(definition)
  const fields = Object.entries(schema.properties)
    .map(([key, field]) => ({ key, spec: describeField(key, field, schema.required.includes(key)) }))
    .filter(({ key }) => editor?.fields?.[key]?.hidden !== true)

  const order = editor?.order ?? []
  fields.sort((a, b) => {
    const left = order.indexOf(a.key)
    const right = order.indexOf(b.key)
    if (left < 0 && right < 0) return 0
    if (left < 0) return 1
    if (right < 0) return -1
    return left - right
  })

  const cards = groupFields(fields, editor?.groups)

  return (
    <div className="ws-insp-fields">
      {fields.length === 0 && <p className="ws-meta">This block has no settings.</p>}
      {cards.map((card) => (
        <InspectorSection
          key={card.id}
          title={card.label}
          icon={SlidersHorizontal}
          count={card.fields.length}
          defaultOpen={card.defaultOpen ?? true}
        >
          <div className="ws-insp-field-list">
            {card.fields.map((entry) => (
              <ConfigField
                key={entry.key}
                entry={entry}
                editor={editor}
                config={config}
                files={files}
                artifacts={artifacts}
                onChange={onChange}
              />
            ))}
          </div>
        </InspectorSection>
      ))}
    </div>
  )
}

function groupFields(fields: FieldEntry[], groups: BlockEditorRegistration['groups']): FieldCard[] {
  if (!groups?.length) return [{ id: 'settings', label: 'Settings', fields }]
  const used = new Set<string>()
  const cards: FieldCard[] = groups.flatMap((group) => {
    const entries = group.fields
      .map((key) => fields.find((entry) => entry.key === key))
      .filter((entry): entry is FieldEntry => entry !== undefined)
    entries.forEach((entry) => used.add(entry.key))
    return entries.length > 0
      ? [{ id: group.id, label: group.label, fields: entries, defaultOpen: group.defaultOpen }]
      : []
  })
  const rest = fields.filter((entry) => !used.has(entry.key))
  if (rest.length > 0) cards.push({ id: 'parameters', label: 'Parameters', fields: rest })
  return cards
}

function ConfigField({ entry, editor, config, files, artifacts, onChange }: {
  entry: FieldEntry
  editor: BlockEditorRegistration | undefined
  config: Record<string, unknown>
  files: DataFileInfo[]
  artifacts: ArtifactInfo[]
  onChange: (key: string, value: unknown) => void
}) {
  const { spec } = entry
  const custom = editor?.fields?.[spec.key]
  const displaySpec: FieldSpec = {
    ...spec,
    label: custom?.label ?? spec.label,
    description: custom?.description ?? spec.description,
  }
  const value = config[spec.key]
  const setValue = (next: unknown) => onChange(spec.key, next)
  const describedBy = descriptionText(displaySpec) ? `field-${spec.key}-description` : undefined
  const control = custom?.render
    ? custom.render({ spec, value, config, files, artifacts, setValue, onChange })
    : (
      <GenericControl
        spec={spec}
        value={value}
        files={files}
        artifacts={artifacts}
        describedBy={describedBy}
        onChange={setValue}
      />
    )
  const hasDefault = 'default' in spec.raw
  const resettable = hasDefault && JSON.stringify(value) !== JSON.stringify(spec.raw.default)
  return (
    <FieldShell
      spec={displaySpec}
      inline={custom?.inline ?? spec.kind === 'boolean'}
      resettable={resettable}
      onReset={() => setValue(spec.raw.default)}
    >
      {control}
    </FieldShell>
  )
}

function GenericControl({ spec, value, files, artifacts, describedBy, onChange }: {
  spec: FieldSpec
  value: unknown
  files: DataFileInfo[]
  artifacts: ArtifactInfo[]
  describedBy?: string
  onChange: (value: unknown) => void
}) {
  const props = { spec, value, describedBy, onChange }
  switch (spec.kind) {
    case 'file':
      return <ReferenceControl {...props} choices={files.map((file) => ({ value: file.id, label: file.name }))} />
    case 'artifact':
      return <ReferenceControl {...props} choices={artifacts.map((artifact) => ({ value: artifact.id, label: `${artifact.kind} ${artifact.block}` }))} />
    case 'enum':
      return <EnumControl {...props} />
    case 'boolean':
      return <BooleanControl {...props} />
    case 'integer':
    case 'number':
      return <NumberControl {...props} />
    case 'array':
      return <ArrayControl {...props} />
    case 'object':
      return <ObjectControl {...props} />
    case 'union':
      return <UnionControl {...props} />
    default:
      return <TextControl {...props} />
  }
}
