import { useEffect, useRef, useState, type FormEvent } from 'react'
import { api } from '@/api/client'
import type { BlockDefinition, PipelineDefinition, ProjectContext } from '@/api/types'
import { DialogButtons } from '@/components/common/DialogButtons'
import { FormField } from '@/components/common/FormField'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { errorMessage } from '@/lib/errors'
import { parsePipelineDefinition, resolvePipelineResources } from '@/lib/import'
import { INVALID_BLOCK_CONFIG, issueText } from '@/lib/validation'

export function ImportDialog({ blocks, context, dirty, onImport, onClose }: {
  blocks: BlockDefinition[]
  context: ProjectContext
  dirty: boolean
  onImport: (definition: PipelineDefinition) => void
  onClose: () => void
}) {
  const [text, setText] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [reading, setReading] = useState(false)
  const [checking, setChecking] = useState(false)
  const [review, setReview] = useState<{ definition: PipelineDefinition; warnings: string[] } | null>(null)
  const readGeneration = useRef(0)
  const validation = useRef<AbortController | null>(null)

  useEffect(() => () => {
    readGeneration.current++
    validation.current?.abort()
  }, [])

  async function readFile(file: File | undefined) {
    if (!file) return
    const generation = ++readGeneration.current
    setReview(null)
    setError(null)
    setReading(true)
    try {
      if (file.size > 8 * 1024 ** 2) throw new Error('Pipeline JSON files must be 8 MiB or smaller.')
      if (file.name.toLowerCase().endsWith('.zip')) throw new Error('Use Import project on the Projects page for ZIP archives.')
      const contents = await file.text()
      if (generation !== readGeneration.current) return
      setText(contents)
      setError(null)
    } catch (err) {
      if (generation === readGeneration.current) {
        setText('')
        setError(errorMessage(err, 'Could not read this file.'))
      }
    } finally {
      if (generation === readGeneration.current) setReading(false)
    }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (reading || validation.current) return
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
      if (new Blob([text]).size > 8 * 1024 ** 2) throw new Error('Pipeline JSON must be 8 MiB or smaller.')
      const { definition, warnings } = resolvePipelineResources(parsePipelineDefinition(text, blocks), context)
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
        <DialogTitle>Import pipeline definition</DialogTitle>
        <DialogDescription>Choose a pipeline JSON file or paste its contents. It opens as a new draft. Data files and artifacts are not included.</DialogDescription>
      </DialogHeader>
      <form onSubmit={submit} className="flex flex-col gap-6">
        <FormField id="import-file" label="JSON file">
          <Input id="import-file" type="file" accept="application/json,.json" disabled={checking} onChange={(event) => void readFile(event.target.files?.[0])} />
        </FormField>
        <FormField id="import-text" label="Definition" error={error}>
          <Textarea
            id="import-text"
            className="max-h-[45vh] font-mono text-xs"
            rows={10}
            value={text}
            disabled={checking || reading}
            placeholder={'{\n  "name": "Pipeline",\n  "blocks": [],\n  "links": []\n}'}
            aria-invalid={Boolean(error)}
            onChange={(event) => { setText(event.target.value); setError(null); setReview(null) }}
          />
        </FormField>
        {review && (
          <Alert>
            <AlertTitle>{dirty ? 'Replace unsaved changes?' : 'Review imported pipeline'}</AlertTitle>
            <AlertDescription>
              {dirty && <p>Opening this draft will discard the current canvas edits.</p>}
              {review.warnings.length > 0 && (
                <ul className="max-h-36 list-disc overflow-auto pl-4">
                  {review.warnings.map((warning, index) => <li key={index}>{warning}</li>)}
                </ul>
              )}
            </AlertDescription>
          </Alert>
        )}
        <DialogButtons
          submitLabel={review ? (dirty ? 'Discard changes and import' : 'Import draft') : 'Import'}
          busy={reading || checking}
          busyLabel={reading ? 'Reading…' : 'Checking…'}
          submitDisabled={!text.trim()}
        />
      </form>
    </>
  )
}
