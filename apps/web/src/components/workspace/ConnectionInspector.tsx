import type { Edge } from '@xyflow/react'
import { ArrowRight, Trash2, Workflow } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { InspectorSection } from './InspectorSection'

export function ConnectionInspector({ edge, onRemove }: { edge: Edge; onRemove: () => void }) {
  const sourcePort = edge.sourceHandle?.replace(/^out:/, '') ?? '—'
  const targetPort = edge.targetHandle?.replace(/^in:/, '') ?? '—'
  return (
    <div className="ws-right-scroll ws-inspector">
      <section className="ws-insp-identity">
        <span className="ws-insp-identity-icon"><Workflow aria-hidden size={17} /></span>
        <div className="ws-insp-identity-text">
          <h2 className="ws-insp-identity-title">Connection</h2>
          <p className="ws-insp-meta"><span>link</span><span aria-hidden>·</span><span className="ws-mono">{edge.id}</span></p>
        </div>
      </section>
      <InspectorSection title="Endpoints" icon={ArrowRight}>
        <div className="ws-insp-endpoints">
          <div className="ws-insp-endpoint">
            <span className="ws-insp-endpoint-label">From</span>
            <span className="ws-mono">{edge.source}</span>
            <ArrowRight aria-hidden size={11} />
            <span className="ws-insp-endpoint-port">{sourcePort}</span>
          </div>
          <div className="ws-insp-endpoint">
            <span className="ws-insp-endpoint-label">To</span>
            <span className="ws-mono">{edge.target}</span>
            <ArrowRight aria-hidden size={11} />
            <span className="ws-insp-endpoint-port">{targetPort}</span>
          </div>
        </div>
      </InspectorSection>
      <div className="ws-insp-actions">
        <Button size="sm" variant="destructive" className="ws-danger" onClick={onRemove}><Trash2 aria-hidden className="icon-align" />Remove link</Button>
      </div>
    </div>
  )
}
