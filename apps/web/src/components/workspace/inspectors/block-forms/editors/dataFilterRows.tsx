import { ArrayControl, TextControl, UnionControl } from '../controls'
import { registerBlockEditor } from '../registry'

// The schema handles visibility; filter operators also need different ways to enter a value.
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
        if (operation === 'contains') {
          return <TextControl spec={spec} value={config[spec.key]} describedBy={describedBy} onChange={setValue} />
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
