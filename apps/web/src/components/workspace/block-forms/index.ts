// Barrel for the block inspector; ConfigForm loads the editor registry.
export { BlockInspector } from './BlockInspector'
export { ConfigForm } from './ConfigForm'
export { editorFor, registerBlockEditor } from './registry'
export type {
  BlockEditorContext,
  BlockEditorRegistration,
  EditorSection,
  FieldEditorContext,
  FieldEditorConfig,
  FieldGroup,
} from './registry'
