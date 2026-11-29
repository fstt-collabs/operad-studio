import type { ReactNode } from 'react'
import type { ArtifactInfo, DataFileInfo } from '../../../api/types'
import { ArrayControl, NoValueControl, UnionControl } from './controls'
import type { FieldSpec } from './schema'

export type OverrideContext = {
  spec: FieldSpec
  config: Record<string, unknown>
  files: DataFileInfo[]
  artifacts: ArtifactInfo[]
  onChange: (key: string, value: unknown) => void
}

type Override = (context: OverrideContext) => ReactNode

const overrides: Record<string, Override> = {
  'data.filter_rows.value': ({ spec, config, onChange }) => {
    const operation = config.operation
    if (operation === 'in' || operation === 'not_in') {
      return (
        <ArrayControl
          spec={{ ...spec, itemsType: 'string' }}
          value={config[spec.key]}
          onChange={(value) => onChange(spec.key, value)}
        />
      )
    }
    if (operation === 'is_missing' || operation === 'not_missing') {
      return <NoValueControl>No comparison value needed for this operation.</NoValueControl>
    }
    return (
      <UnionControl
        spec={{ ...spec, numericText: true }}
        value={config[spec.key]}
        onChange={(value) => onChange(spec.key, value)}
      />
    )
  },
}

export function overrideFor(blockId: string, key: string): Override | undefined {
  return overrides[`${blockId}.${key}`]
}
