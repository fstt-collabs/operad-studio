import { useEffect, useLayoutEffect, useRef } from 'react'
import { SlidersHorizontal } from 'lucide-react'
import './editors'
import type { ArtifactInfo, BlockDefinition, DataFileInfo } from '@/api/types'
import { InspectorSection } from '@/components/workspace/panels/InspectorSection'
import { configValue, getConfigSchema, isConfigFieldVisible } from '@/lib/blocks'
import { schemaForField, type ColumnSchema } from '@/lib/columns'
import { sameJsonValue } from '@/lib/json'
import { ColumnSuggestions } from './ColumnSuggestions'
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
import { editorFor, type BlockEditorRegistration } from './registry'
import { descriptionText, describeField, type FieldSpec } from './schema'

type FieldEntry = { key: string; spec: FieldSpec }
type FieldCard = { id: string; label: string; fields: FieldEntry[]; defaultOpen?: boolean }

export function ConfigForm({ definition, config, inputTypes, files, columns, artifacts, onChange, registration, issueFocus }: {
  definition: BlockDefinition
  config: Record<string, unknown>
  inputTypes: ReadonlyMap<string, string>
  files: DataFileInfo[]
  columns: Map<string, ColumnSchema>
  artifacts: ArtifactInfo[]
  onChange: (key: string, value: unknown) => void
  registration?: BlockEditorRegistration
  issueFocus: { field: string | null } | null
}) {
  const container = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!issueFocus?.field) return
    const field = CSS.escape(issueFocus.field)
    const frame = window.requestAnimationFrame(() => {
      const wrapper = container.current?.querySelector<HTMLElement>(`[data-config-field="${field}"]`)
      const control = wrapper?.querySelector<HTMLElement>(`#field-${field}`)
      control?.focus()
      if (!control || document.activeElement !== control) wrapper?.focus()
    })
    return () => window.cancelAnimationFrame(frame)
  }, [issueFocus])

  const editor = registration ?? editorFor(definition.id)
  const schema = getConfigSchema(definition)
  const fields = Object.entries(schema.properties)
    .flatMap(([key, field]) => {
      const visible = isConfigFieldVisible(schema, config, key, inputTypes)
      const needsReset = field['x-clear-when-hidden'] && config[key] !== undefined
        && !sameJsonValue(config[key], field.default)
      if (editor?.fields?.[key]?.hidden || (!visible && !needsReset && issueFocus?.field !== key)) return []
      const required = schema.required.includes(key) || (visible && field['x-required-when-visible'] === true)
      return [{ key, spec: describeField(key, field, required) }]
    })
  const displayedConfig = { ...config }
  for (const key of Object.keys(schema.properties)) {
    const value = configValue(schema, config, key)
    if (value !== undefined) displayedConfig[key] = value
  }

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
    <div ref={container} className="flex flex-col gap-3">
      {cards.map((card) => (
        <InspectorSection
          key={card.id}
          title={card.label}
          icon={SlidersHorizontal}
          defaultOpen={card.defaultOpen ?? true}
          reveal={card.fields.some(({ key }) => key === issueFocus?.field) ? issueFocus : null}
          roomy
        >
          {card.fields.length === 0 ? (
            <p className="text-xs text-muted-foreground">This block has no settings.</p>
          ) : (
            <div className="flex flex-col gap-3.5">
              {card.fields.map((entry) => (
                <ConfigField
                  key={entry.key}
                  entry={entry}
                  columnSchema={schemaForField(definition.id, entry.key, columns)}
                  editor={editor}
                  config={displayedConfig}
                  files={files}
                  artifacts={artifacts}
                  onChange={onChange}
                />
              ))}
            </div>
          )}
        </InspectorSection>
      ))}
    </div>
  )
}

function groupFields(fields: FieldEntry[], groups: BlockEditorRegistration['groups']): FieldCard[] {
  if (!groups?.length || fields.length === 0) return [{ id: 'settings', label: 'Settings', fields }]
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

function ConfigField({ entry, columnSchema, editor, config, files, artifacts, onChange }: {
  entry: FieldEntry
  columnSchema?: ColumnSchema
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
    ? custom.render({ spec, value, config, files, artifacts, setValue, onChange, describedBy })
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
  const multiple = spec.kind === 'array' && spec.itemsType === 'string'
  const columnControl = !custom?.render && !spec.itemsEnum?.length && (spec.kind === 'text' || multiple)
  const picker = columnControl ? columnSchema : undefined
  const fieldControl = useRef<HTMLDivElement>(null)
  const controlFocused = useRef(false)
  const hasPicker = picker !== undefined
  useLayoutEffect(() => {
    // Keep focus on the field if async schema discovery replaces its control.
    const wrapper = fieldControl.current
    if (wrapper && controlFocused.current && wrapper.ownerDocument.activeElement === wrapper.ownerDocument.body) {
      wrapper.querySelector<HTMLElement>(`#field-${spec.key}`)?.focus()
    }
  }, [hasPicker, spec.key])
  const hasDefault = 'default' in spec.raw
  const resettable = hasDefault && !sameJsonValue(value, spec.raw.default)
  const empty = value === undefined || value === null || value === ''
    || (typeof value === 'object' && Object.keys(value).length === 0)
  const status = displaySpec.required ? undefined : empty
    ? 'Optional'
    : hasDefault && !resettable ? 'Default' : undefined
  return (
    <FieldShell
      spec={displaySpec}
      inline={custom?.inline ?? spec.kind === 'boolean'}
      status={status}
      resettable={resettable}
      onReset={() => setValue(undefined)}
    >
      {columnControl ? (
        <div
          ref={fieldControl}
          className="min-w-0"
          onFocus={() => { controlFocused.current = true }}
          onBlur={(event) => { controlFocused.current = event.currentTarget.contains(event.relatedTarget) }}
        >
          {picker ? (
            <ColumnSuggestions
              id={`field-${spec.key}`}
              label={displaySpec.label}
              required={spec.required}
              describedBy={describedBy}
              schema={picker}
              value={value}
              multiple={multiple}
              onClear={!multiple && !spec.required ? () => setValue(spec.nullable ? null : undefined) : undefined}
              onChange={setValue}
            />
          ) : control}
        </div>
      ) : control}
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
