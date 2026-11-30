import { ArrowLeft, ArrowRight, Copy, GitBranch, Play, Trash2 } from 'lucide-react'
import type { ArtifactInfo, DataFileInfo } from '@/api/types'
import { CodeBlock } from '@/components/common/CodeBlock'
import { DangerButton } from '@/components/common/DangerButton'
import { EmptyState } from '@/components/common/EmptyState'
import { StatusBadge } from '@/components/common/StatusBadge'
import { Button } from '@/components/ui/button'
import { ScrollArea } from '@/components/ui/scroll-area'
import { BlockGlyph } from '@/components/workspace/BlockGlyph'
import { InspectorSection } from '@/components/workspace/panels/InspectorSection'
import { formatType } from '@/lib/blocks'
import type { CanvasNode } from '@/lib/graph'
import { ConfigForm } from './block-forms/ConfigForm'
import { editorFor, type BlockEditorContext } from './block-forms/registry'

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
    <ScrollArea className="min-h-0 flex-1" viewportClassName="space-y-2 px-3 pt-2.5 pb-5">
      <section className="flex min-w-0 items-start gap-2">
        <span className="grid size-8 shrink-0 place-items-center rounded-lg border border-primary/20 bg-primary/10 text-primary">
          <BlockGlyph blockId={definition.id} size={17} />
        </span>
        <div className="min-w-0 flex-1">
          <h2 className="text-sm font-semibold tracking-tight break-words">{definition.name}</h2>
          <p className="mt-0.5 flex flex-wrap items-center gap-1 text-xs text-muted-foreground">
            <span>{node.id}</span>
            <span aria-hidden>·</span>
            <span className="font-mono text-xs break-words">{definition.id}</span>
            <span>v{definition.version}</span>
          </p>
        </div>
        {runStatus && <StatusBadge status={runStatus} className="shrink-0" />}
      </section>
      {definition.description && (
        <p className="text-xs leading-relaxed text-muted-foreground">{definition.description}</p>
      )}

      <InspectorSection title="Ports" icon={GitBranch} count={portCount} defaultOpen={false}>
        <div className="flex flex-col gap-1.5">
          {definition.inputs.length > 0 && (
            <div>
              <h4 className="mb-1 text-xs font-semibold tracking-wide text-muted-foreground">Inputs</h4>
              <ul className="flex list-none flex-col gap-1">
                {definition.inputs.map((port) => (
                  <li key={`in-${port.name}`} className="flex items-baseline justify-between gap-2 text-xs">
                    <span className="inline-flex min-w-0 items-center gap-1 font-medium">
                      <ArrowLeft aria-hidden size={11} className="text-muted-foreground" />
                      {port.name}
                      {port.required && <em title="Required" className="text-destructive not-italic">*</em>}
                    </span>
                    <span className="text-right text-xs break-words text-muted-foreground">
                      {[port.data_type, ...(port.alternative_types ?? [])].map(formatType).join(' or ')}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {definition.outputs.length > 0 && (
            <div>
              <h4 className="mb-1 text-xs font-semibold tracking-wide text-muted-foreground">Outputs</h4>
              <ul className="flex list-none flex-col gap-1">
                {definition.outputs.map((port) => (
                  <li key={`out-${port.name}`} className="flex items-baseline justify-between gap-2 text-xs">
                    <span className="inline-flex min-w-0 items-center gap-1 font-medium">
                      <ArrowRight aria-hidden size={11} className="text-muted-foreground" />
                      {port.name}
                      {port.required && <em title="Required" className="text-destructive not-italic">*</em>}
                    </span>
                    <span className="text-right text-xs break-words text-muted-foreground">
                      {formatType(port.data_type)}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {portCount === 0 && (
            <EmptyState variant="inline" align="start" className="py-0" description="This block has no ports." />
          )}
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
          <div className="flex flex-col items-start gap-1.5">
            <StatusBadge status={runStatus} />
            {runError && <p className="text-xs break-words text-destructive">{runError}</p>}
            {runOutputs && Object.keys(runOutputs).length > 0 && (
              <CodeBlock>{JSON.stringify(runOutputs, null, 2)}</CodeBlock>
            )}
          </div>
        </InspectorSection>
      )}

      <div className="mt-0.5 flex flex-wrap gap-1.5 border-t border-dashed border-border pt-2.5">
        <Button size="sm" variant="outline" onClick={onDuplicate}>
          <Copy aria-hidden className="icon-align" />Duplicate
        </Button>
        <DangerButton size="sm" onClick={onRemove}>
          <Trash2 aria-hidden className="icon-align" />Remove
        </DangerButton>
      </div>
    </ScrollArea>
  )
}
