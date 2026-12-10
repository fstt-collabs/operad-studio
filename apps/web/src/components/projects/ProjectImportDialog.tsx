import { useRef, useState, type FormEvent } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { CircleCheck, TriangleAlert } from 'lucide-react'
import { api } from '@/api/client'
import { queryKeys } from '@/api/keys'
import { navigate } from '@/app/router'
import { DialogButtons } from '@/components/common/DialogButtons'
import { FileDropField } from '@/components/common/FileDropField'
import { FormField } from '@/components/common/FormField'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { errorMessage } from '@/lib/errors'

export function ProjectImportDialog({ initialFile, onClose }: { initialFile?: File; onClose: () => void }) {
  const client = useQueryClient()
  const [file, setFile] = useState(initialFile)
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<Awaited<ReturnType<typeof api.projects.import>> | null>(null)
  const importing = useRef(false)
  const fileError = file?.name.toLowerCase().endsWith('.json')
    ? 'For pipeline JSON, use Import definition inside a project.'
    : file && file.size > 1024 ** 3 ? 'The project archive exceeds 1 GiB.' : null

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!file || fileError || importing.current) return
    importing.current = true
    setBusy(true)
    setError(null)
    try {
      const imported = await api.projects.import(file, name.trim())
      void client.invalidateQueries({ queryKey: queryKeys.projects })
      setResult(imported)
    } catch (err) {
      setError(errorMessage(err, 'Could not import the project.'))
    } finally {
      importing.current = false
      setBusy(false)
    }
  }

  return (
    <Dialog open onOpenChange={(open) => { if (!open && !importing.current) onClose() }}>
      <DialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto" showCloseButton={!busy}>
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            {result && <CircleCheck aria-hidden className="size-5 text-primary" />}
            {result ? 'Project imported' : 'Import project'}
          </DialogTitle>
          <DialogDescription>
            {result
              ? `“${result.project.name}” was created as a new project.`
              : 'Restore saved pipelines and data files into a new project. Run history and generated artifacts are excluded.'}
          </DialogDescription>
        </DialogHeader>
        {result ? (
          <>
            {result.warnings.length > 0 && (
              <Alert>
                <TriangleAlert aria-hidden />
                <AlertTitle>Review before running</AlertTitle>
                <AlertDescription>
                  <ul className="max-h-48 list-disc space-y-1 overflow-auto pl-4">
                    {result.warnings.map((warning) => <li key={warning}>{warning}</li>)}
                  </ul>
                </AlertDescription>
              </Alert>
            )}
            <DialogFooter>
              <Button variant="outline" onClick={onClose}>Done</Button>
              <Button onClick={() => { onClose(); navigate(`/projects/${encodeURIComponent(result.project.id)}`) }}>
                Open project
              </Button>
            </DialogFooter>
          </>
        ) : (
          <form onSubmit={submit} className="flex flex-col gap-5">
            <FileDropField
              id="project-archive-file" label="Choose a project archive" hint="ZIP · Up to 1 GiB"
              accept=".zip,application/zip" file={file} disabled={busy}
              onFile={(selected) => { setFile(selected); setError(null) }}
              onError={(message) => { setFile(undefined); setError(message) }}
            />
            <FormField id="project-archive-name" label="Project name (optional)">
              <Input id="project-archive-name" value={name} maxLength={100} disabled={busy}
                placeholder="Use the name from the archive"
                onChange={(event) => { setName(event.target.value); setError(null) }} />
            </FormField>
            {(fileError || error) && (
              <Alert variant="destructive">
                <TriangleAlert aria-hidden />
                <AlertDescription className="wrap-anywhere">{fileError || error}</AlertDescription>
              </Alert>
            )}
            <DialogButtons submitLabel="Import project" busy={busy} busyLabel="Importing…" submitDisabled={!file || Boolean(fileError)} cancelDisabled={busy} />
          </form>
        )}
      </DialogContent>
    </Dialog>
  )
}
