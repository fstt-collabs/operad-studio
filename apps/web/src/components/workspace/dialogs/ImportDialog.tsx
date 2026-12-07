import { useRef, useState, type FormEvent } from 'react'
import type { BlockDefinition, PipelineDefinition } from '@/api/types'
import { DialogButtons } from '@/components/common/DialogButtons'
import { FormField } from '@/components/common/FormField'
import { DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { errorMessage } from '@/lib/errors'
import { parsePipelineDefinition } from '@/lib/import'

export function ImportDialog({ blocks, onImport, onClose }: {
  blocks: BlockDefinition[]
  onImport: (definition: PipelineDefinition) => void
  onClose: () => void
}) {
  const [text, setText] = useState('')
  const [error, setError] = useState<string | null>(null)
  const readGeneration = useRef(0)

  async function readFile(file: File | undefined) {
    if (!file) return
    const generation = ++readGeneration.current
    try {
      const contents = await file.text()
      if (generation !== readGeneration.current) return
      setText(contents)
      setError(null)
    } catch (err) {
      if (generation === readGeneration.current) {
        setError(errorMessage(err, 'Could not read this file.'))
      }
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    try {
      const definition = parsePipelineDefinition(text, blocks)
      onImport(definition)
      onClose()
    } catch (err) {
      setError(errorMessage(err, 'Could not import this definition.'))
    }
  }

  return (
    <>
      <DialogHeader>
        <DialogTitle>Import pipeline definition</DialogTitle>
        <DialogDescription>Choose a JSON file exported from Operad Studio, or paste its contents below. Blocks and ports must match this project's block catalog.</DialogDescription>
      </DialogHeader>
      <form onSubmit={submit} className="flex flex-col gap-6">
        <FormField id="import-file" label="JSON file">
          <Input id="import-file" type="file" accept="application/json,.json" onChange={(event) => void readFile(event.target.files?.[0])} />
        </FormField>
        <FormField id="import-text" label="Definition" error={error}>
          <Textarea
            id="import-text"
            className="max-h-[45vh] font-mono text-xs"
            rows={10}
            value={text}
            placeholder={'{\n  "name": "Pipeline",\n  "blocks": [],\n  "links": []\n}'}
            aria-invalid={Boolean(error)}
            onChange={(event) => { readGeneration.current++; setText(event.target.value); setError(null) }}
          />
        </FormField>
        <DialogButtons submitLabel="Import" submitDisabled={text.trim().length === 0} />
      </form>
    </>
  )
}
