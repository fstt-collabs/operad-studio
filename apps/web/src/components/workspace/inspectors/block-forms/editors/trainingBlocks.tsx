import { registerBlockEditor } from '../registry'

// Training blocks share the same leading fields; keep those together and let
// the remaining schema fields fall through to the generic "Parameters" card.
registerBlockEditor({
  families: ['model.', 'deep_learning.'],
  order: ['target', 'features', 'task'],
  groups: [
    { id: 'data', label: 'Data & target', fields: ['target', 'features', 'task'] },
  ],
})
