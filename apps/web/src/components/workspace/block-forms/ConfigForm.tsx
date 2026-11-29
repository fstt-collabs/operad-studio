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
import { overrideFor } from './overrides'
import { describeField, type FieldSpec } from './schema'

export function ConfigForm({ definition, config, files, artifacts, onChange }: {
  definition: BlockDefinition
  config: Record<string, unknown>
  files: DataFileInfo[]
  artifacts: ArtifactInfo[]
  onChange: (key: string, value: unknown) => void
}) {
  const schema = getConfigSchema(definition)
  const fields = Object.entries(schema.properties)
    .map(([key, field]) => describeField(key, field, schema.required.includes(key)))

  return (
    <section className="ws-fields">
      <h3 className="ws-group-title">Settings</h3>
      {fields.length === 0 && <p className="ws-meta">This block has no settings.</p>}
      {fields.map((spec) => {
        const set = (value: unknown) => onChange(spec.key, value)
        const override = overrideFor(definition.id, spec.key)
        const control = override
          ? override({ spec, config, files, artifacts, onChange })
          : <GenericControl spec={spec} config={config} files={files} artifacts={artifacts} onChange={set} />
        return (
          <FieldShell
            key={spec.key}
            spec={spec}
            inline={spec.kind === 'boolean'}
            resettable={'default' in spec.raw}
            onReset={() => set(spec.raw.default)}
          >
            {control}
          </FieldShell>
        )
      })}
    </section>
  )
}

function GenericControl({ spec, config, files, artifacts, onChange }: {
  spec: FieldSpec
  config: Record<string, unknown>
  files: DataFileInfo[]
  artifacts: ArtifactInfo[]
  onChange: (value: unknown) => void
}) {
  const props = { spec, value: config[spec.key], onChange }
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
