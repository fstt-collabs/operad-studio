import { ArrowLeft, ArrowRight, Copy, GitBranch, Play, Trash2 } from 'lucide-react'
import type { ArtifactInfo, DataFileInfo, RunStatus } from '../../../api/types'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { formatType } from '../../../lib/blocks'
import type { CanvasNode } from '../../../lib/graph'
import { BlockGlyph } from '../BlockGlyph'
import { InspectorSection } from '../InspectorSection'
import { ConfigForm } from './ConfigForm'
import { editorFor, type BlockEditorContext } from './registry'

export function BlockInspector({ node, files, artifacts, onChange, onDuplicate, onRemove }: {
  node: CanvasNode
  files: DataFileInfo[]
  artifacts: ArtifactInfo[]
  onChange: (key: string, value: unknown) => void
  onDuplicate: () => void
  onRemove: () => void
}) {
  const { definition, config, runStatus, runError, runOutputs } = node.data
  const registration = editorFor(definition.id)
  const context: BlockEditorContext = { definition, node, config, files, artifacts, onChange }
  const portCount = definition.inputs.length + definition.outputs.length

  return (
    <div className="ws-right-scroll ws-inspector">
      <section className="ws-insp-identity">
        <span className="ws-insp-identity-icon"><BlockGlyph blockId={definition.id} size={17} /></span>
        <div className="ws-insp-identity-text">
          <h2 className="ws-insp-identity-title">{definition.name}</h2>
          <p className="ws-insp-meta">
            <span>{node.id}</span>
            <span aria-hidden>·</span>
            <span className="ws-mono">{definition.id}</span>
            <span>v{definition.version}</span>
          </p>
        </div>
        {runStatus && <RunBadge status={runStatus} />}
      </section>
      {definition.description && <p className="ws-description">{definition.description}</p>}

      <InspectorSection title="Ports" icon={GitBranch} count={portCount} defaultOpen={false}>
        <div className="ws-insp-ports">
          {definition.inputs.length > 0 && (
            <div className="ws-insp-port-group">
              <h4 className="ws-insp-port-heading">Inputs</h4>
              <ul>
                {definition.inputs.map((port) => (
                  <li key={`in-${port.name}`}>
                    <span className="ws-insp-port-name"><ArrowLeft aria-hidden size={11} />{port.name}{port.required && <em title="Required">*</em>}</span>
                    <span className="ws-insp-port-type">{[port.data_type, ...(port.alternative_types ?? [])].map(formatType).join(' or ')}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {definition.outputs.length > 0 && (
            <div className="ws-insp-port-group">
              <h4 className="ws-insp-port-heading">Outputs</h4>
              <ul>
                {definition.outputs.map((port) => (
                  <li key={`out-${port.name}`}>
                    <span className="ws-insp-port-name"><ArrowRight aria-hidden size={11} />{port.name}{port.required && <em title="Required">*</em>}</span>
                    <span className="ws-insp-port-type">{formatType(port.data_type)}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {portCount === 0 && <p className="ws-meta">This block has no ports.</p>}
        </div>
      </InspectorSection>

      <ConfigForm
        definition={definition}
        config={config}
        files={files}
        artifacts={artifacts}
        onChange={onChange}
        registration={registration}
      />

      {registration?.sections?.map((section) => (
        <InspectorSection key={section.id} title={section.title} icon={section.icon} defaultOpen={section.defaultOpen ?? true}>
          {section.render(context)}
        </InspectorSection>
      ))}

      {runStatus && (
        <InspectorSection title="Latest run" icon={Play} defaultOpen>
          <div className="ws-insp-run">
            <RunBadge status={runStatus} />
            {runError && <p className="ws-error">{runError}</p>}
            {runOutputs && Object.keys(runOutputs).length > 0 && (
              <pre className="ws-code">{JSON.stringify(runOutputs, null, 2)}</pre>
            )}
          </div>
        </InspectorSection>
      )}

      <div className="ws-insp-actions">
        <Button size="sm" variant="outline" onClick={onDuplicate}><Copy aria-hidden className="icon-align" />Duplicate</Button>
        <Button size="sm" variant="destructive" className="ws-danger" onClick={onRemove}><Trash2 aria-hidden className="icon-align" />Remove</Button>
      </div>
    </div>
  )
}

function RunBadge({ status }: { status: RunStatus }) {
  return <Badge variant={status === 'succeeded' ? 'default' : status === 'failed' ? 'destructive' : 'secondary'} className="ws-insp-status">{status}</Badge>
}
