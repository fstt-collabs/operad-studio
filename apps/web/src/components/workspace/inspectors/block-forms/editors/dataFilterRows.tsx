import { ArrayControl, NoValueControl, UnionControl } from '../controls'
import { registerBlockEditor } from '../registry'

// The comparison value only makes sense for some filter operations, and its
// type changes with the operation, so the schema alone cannot describe it.
registerBlockEditor({
  blocks: ['data.filter_rows'],
  fields: {
    value: {
      render: ({ spec, config, setValue, describedBy }) => {
        const operation = config.operation
        if (operation === 'in' || operation === 'not_in') {
          return (
            <ArrayControl
              spec={{ ...spec, itemsType: 'string' }}
              value={config[spec.key]}
              describedBy={describedBy}
              onChange={setValue}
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
            describedBy={describedBy}
            onChange={setValue}
          />
        )
      },
    },
  },
})
