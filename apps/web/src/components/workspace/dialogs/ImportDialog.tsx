import { useEffect, useRef, useState, type FormEvent } from 'react'
import { FileJson, ClipboardPaste, TriangleAlert } from 'lucide-react'
import { api } from '@/api/client'
import type { BlockDefinition, PipelineDefinition, ProjectContext } from '@/api/types'
import { DialogButtons } from '@/components/common/DialogButtons'
import { FileDropField } from '@/components/common/FileDropField'
import { FormField } from '@/components/common/FormField'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'
import { errorMessage } from '@/lib/errors'
import { parsePipelineDefinition, resolvePipelineResources } from '@/lib/import'
import { INVALID_BLOCK_CONFIG, issueText } from '@/lib/validation'

const MAX_JSON_BYTES = 8 * 1024 ** 2

export function ImportDialog({ blocks, context, dirty, initialFile, onImport, onClose }: {
  blocks: BlockDefinition[]
  context: ProjectContext
  dirty: boolean
  initialFile?: File
  onImport: (definition: PipelineDefinition) => void
  onClose: () => void
}) {
  const [text, setText] = useState('')
  const [file, setFile] = useState(initialFile)
  const [source, setSource] = useState<'file' | 'paste'>('file')
  const [error, setError] = useState<string | null>(null)
  const [checking, setChecking] = useState(false)
  const [review, setReview] = useState<{ definition: PipelineDefinition; warnings: string[] } | null>(null)
  const validation = useRef<AbortController | null>(null)
  const fileError = file?.name.toLowerCase().endsWith('.zip')
    ? 'For project ZIPs, use Import project on the Projects page.'
    : file && file.size > MAX_JSON_BYTES ? 'Pipeline JSON files must be 8 MiB or smaller.' : null
  const canSubmit = source === 'file' ? Boolean(file && !fileError) : Boolean(text.trim())

  useEffect(() => () => validation.current?.abort(), [])

  function resetFeedback() {
    setReview(null)
    setError(null)
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!canSubmit || validation.current) return
    const open = (definition: PipelineDefinition) => {
      onImport(definition)
      onClose()
    }
    if (review) {
      open(review.definition)
      return
    }
    const controller = new AbortController()
    validation.current = controller
    setChecking(true)
    setError(null)
    try {
      const contents = source === 'file' && file ? await file.text() : text
      if (controller.signal.aborted) return
      if (source === 'paste' && new Blob([contents]).size > MAX_JSON_BYTES) {
        throw new Error('Pipeline JSON must be 8 MiB or smaller.')
      }
      const { definition, warnings } = resolvePipelineResources(parsePipelineDefinition(contents, blocks), context)
      const report = await api.pipelines.validate(definition, controller.signal)
      if (controller.signal.aborted) return
      const blocking = report.issues.find(
        (issue) => issue.severity === 'error' && ![INVALID_BLOCK_CONFIG, 'no_blocks'].includes(issue.code),
      )
      if (blocking) throw new Error(issueText(blocking))
      if (definition.blocks.some((block) => block.block_version == null)) {
        warnings.unshift('This definition has blocks with no recorded version. Review their settings before running.')
      }
      warnings.push(...report.issues.map((issue) => `${issue.block ? `${issue.block}: ` : ''}${issueText(issue)}`))
      if (warnings.length || dirty) {
        setReview({ definition, warnings })
      } else {
        open(definition)
      }
    } catch (err) {
      if (!controller.signal.aborted) setError(errorMessage(err, 'Could not import this definition.'))
    } finally {
      validation.current = null
      if (!controller.signal.aborted) setChecking(false)
    }
  }

  return (
    <>
      <DialogHeader>
        <DialogTitle>Import pipeline</DialogTitle>
        <DialogDescription>Open a new draft from a definition. Data files and artifacts aren’t included.</DialogDescription>
      </DialogHeader>
      <form onSubmit={submit} className="flex min-w-0 flex-col gap-4">
        <Tabs value={source} onValueChange={(value) => {
          if (value !== 'file' && value !== 'paste') return
          setSource(value)
          resetFeedback()
        }}>
          <TabsList aria-label="Pipeline import source">
            <TabsTrigger value="file" disabled={checking}><FileJson aria-hidden />JSON file</TabsTrigger>
            <TabsTrigger value="paste" disabled={checking}><ClipboardPaste aria-hidden />Paste JSON</TabsTrigger>
          </TabsList>
          <TabsContent value="file">
            <FileDropField
              id="import-file" label="Choose a pipeline definition" hint="JSON · Up to 8 MiB"
              accept=".json,application/json" file={file} disabled={checking}
              onFile={(selected) => { setFile(selected); resetFeedback() }}
              onError={(message) => { setFile(undefined); setError(message); setReview(null) }}
            />
          </TabsContent>
          <TabsContent value="paste">
            <FormField id="import-text" label="Pipeline definition">
              <Textarea
                id="import-text"
                className="min-h-32 font-mono text-xs"
                rows={6}
                value={text}
                disabled={checking}
                placeholder={'{\n  "name": "Pipeline",\n  "blocks": [],\n  "links": []\n}'}
                aria-invalid={Boolean(error)}
                aria-describedby={error ? 'pipeline-import-error' : undefined}
                onChange={(event) => { setText(event.target.value); resetFeedback() }}
              />
            </FormField>
          </TabsContent>
        </Tabs>
        {(error || (source === 'file' && fileError)) && (
          <Alert variant="destructive" id="pipeline-import-error">
            <TriangleAlert aria-hidden />
            <AlertDescription className="wrap-anywhere">{source === 'file' && fileError ? fileError : error}</AlertDescription>
          </Alert>
        )}
        {review && (
          <Alert>
            <TriangleAlert aria-hidden />
            <AlertTitle>{dirty ? 'Replace unsaved changes?' : 'Review imported pipeline'}</AlertTitle>
            <AlertDescription>
              {dirty && <p>Opening this draft will discard the current canvas edits.</p>}
              {review.warnings.length > 0 && (
                <ul className="max-h-36 list-disc space-y-1 overflow-auto pl-4">
                  {review.warnings.map((warning, index) => <li key={index}>{warning}</li>)}
                </ul>
              )}
            </AlertDescription>
          </Alert>
        )}
        <DialogButtons
          submitLabel={review ? (dirty ? 'Discard changes and import' : 'Import draft') : 'Import'}
          busy={checking}
          busyLabel="Checking…"
          submitDisabled={!canSubmit}
        />
      </form>
    </>
  )
}
