import { memo } from 'react'
import { CircleAlert, Copy, GitBranch, Play, Trash2 } from 'lucide-react'
import type { ArtifactInfo, DataFileInfo, ValidationIssue } from '@/api/types'
import { CodeBlock } from '@/components/common/CodeBlock'
import { DangerButton } from '@/components/common/DangerButton'
import { StatusBadge } from '@/components/common/StatusBadge'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { ScrollArea } from '@/components/ui/scroll-area'
import { BlockIdentity } from '@/components/workspace/panels/BlockIdentity'
import { InspectorSection } from '@/components/workspace/panels/InspectorSection'
import { IssueList } from '@/components/workspace/IssueList'
import { formatType } from '@/lib/blocks'
import type { ColumnSchema } from '@/lib/columns'
import { INVALID_BLOCK_CONFIG } from '@/lib/validation'
import type { PipelineNodeData } from '@/lib/graph'
import { ConfigForm } from './block-forms/ConfigForm'
import { editorFor, type BlockEditorContext } from './block-forms/registry'

type BlockInspectorProps = Pick<PipelineNodeData, 'definition' | 'config' | 'runStatus' | 'runError' | 'runOutputs'> & {
  nodeId: string
  files: DataFileInfo[]
  columns: Map<string, ColumnSchema>
  inputTypes: ReadonlyMap<string, string>
  artifacts: ArtifactInfo[]
  issues: ValidationIssue[]
  issueFocus: { field: string | null } | null
  onChange: (key: string, value: unknown) => void
  onDuplicate: () => void
  onRemove: () => void
}

export const BlockInspector = memo(function BlockInspector({ nodeId, definition, config, runStatus, runError, runOutputs, files, columns, inputTypes, artifacts, issues, issueFocus, onChange, onDuplicate, onRemove }: BlockInspectorProps) {
  const configIssues = issues.filter((issue) => issue.block === nodeId && issue.code === INVALID_BLOCK_CONFIG)
  const registration = editorFor(definition.id)
  const context: BlockEditorContext = { definition, config, files, artifacts, onChange }
  const portGroups = [
    { label: 'Inputs', ports: definition.inputs },
    { label: 'Outputs', ports: definition.outputs },
  ]
  const portCount = definition.inputs.length + definition.outputs.length

  return (
    <>
      <ScrollArea className="min-h-0 flex-1" viewportClassName="space-y-3 p-3">
        <section className="space-y-2 px-0.5">
          <BlockIdentity definition={definition} nodeId={nodeId} />
          {definition.description && <p className="pl-[2.625rem] text-xs leading-relaxed text-muted-foreground">{definition.description}</p>}
        </section>

        {runStatus && <BlockRunDetails status={runStatus} error={runError} outputs={runOutputs} />}

        {configIssues.length > 0 && (
          <Alert variant="destructive">
            <CircleAlert aria-hidden />
            <AlertTitle>Invalid block settings</AlertTitle>
            <AlertDescription><IssueList issues={configIssues} /></AlertDescription>
          </Alert>
        )}

        <ConfigForm
          definition={definition}
          config={config}
          files={files}
          columns={columns}
          inputTypes={inputTypes}
          artifacts={artifacts}
          onChange={onChange}
          registration={registration}
          issueFocus={issueFocus}
        />

        {registration?.sections?.map((section) => (
          <InspectorSection key={section.id} title={section.title} icon={section.icon} defaultOpen={section.defaultOpen ?? true} roomy>
            {section.render(context)}
          </InspectorSection>
        ))}

        {portCount > 0 && (
          <InspectorSection title="Ports" icon={GitBranch} count={portCount} defaultOpen={false} roomy>
            <div className="space-y-3">
              {portGroups.filter(({ ports }) => ports.length > 0).map(({ label, ports }) => (
                <div key={label}>
                  <h3 className="mb-1 text-xs font-medium text-muted-foreground">{label}</h3>
                  <dl className="divide-y divide-border">
                    {ports.map((port) => (
                      <div key={port.name} className="grid grid-cols-2 items-baseline gap-2 py-1.5 text-xs wrap-anywhere">
                        <dt className="font-medium">
                          {port.name}
                          {port.repeatable && <span className="text-muted-foreground"> · Repeatable</span>}
                          {port.required && <span className="text-destructive" title="Required"> *</span>}
                        </dt>
                        <dd className="text-right text-muted-foreground">
                          {[port.data_type, ...(port.alternative_types ?? [])].map(formatType).join(' or ')}
                        </dd>
                      </div>
                    ))}
                  </dl>
                </div>
              ))}
            </div>
          </InspectorSection>
        )}
      </ScrollArea>

      <div className="flex flex-wrap gap-2 border-t border-border px-3 py-2">
        <Button size="sm" variant="outline" onClick={onDuplicate}>
          <Copy aria-hidden className="icon-align" />Duplicate
        </Button>
        <DangerButton size="sm" onClick={onRemove}>
          <Trash2 aria-hidden className="icon-align" />Remove
        </DangerButton>
      </div>
    </>
  )
})

function BlockRunDetails({ status, error, outputs }: {
  status: NonNullable<PipelineNodeData['runStatus']>
  error: PipelineNodeData['runError']
  outputs: PipelineNodeData['runOutputs']
}) {
  const entries = Object.entries(outputs ?? {})
  const showError = Boolean(error) || status === 'failed'
  return (
    <InspectorSection key={String(showError)} title="Latest run" icon={Play} actions={<StatusBadge status={status} />} defaultOpen={showError} roomy>
      <div className="space-y-3">
        {error && (
          <Alert variant="destructive" className="border-destructive/25 bg-destructive/5 px-2.5 py-2">
            <CircleAlert aria-hidden />
            <AlertTitle className="text-xs">Run error</AlertTitle>
            <AlertDescription className="text-xs wrap-anywhere whitespace-pre-wrap">{error}</AlertDescription>
          </Alert>
        )}
        {entries.length > 0 ? (
          <div>
            <h3 className="mb-1 text-xs font-medium text-muted-foreground">Outputs</h3>
            <dl className="divide-y divide-border">
              {entries.map(([name, value]) => {
                const structured = value !== null && typeof value === 'object'
                return (
                  <div key={name} className="space-y-1 py-1.5 text-xs wrap-anywhere">
                    <dt className="font-medium">{name}</dt>
                    <dd className="text-muted-foreground">
                      {structured ? <CodeBlock>{JSON.stringify(value, null, 2)}</CodeBlock> : String(value)}
                    </dd>
                  </div>
                )
              })}
            </dl>
          </div>
        ) : !error && (
          <p className="text-xs text-muted-foreground">No outputs yet.</p>
        )}
      </div>
    </InspectorSection>
  )
}
