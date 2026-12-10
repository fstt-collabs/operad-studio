import { useRef, useState, type FormEvent } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { api } from '@/api/client'
import { queryKeys } from '@/api/keys'
import { navigate } from '@/app/router'
import { DialogButtons } from '@/components/common/DialogButtons'
import { FormField } from '@/components/common/FormField'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { errorMessage } from '@/lib/errors'

export function ProjectImportDialog({ onClose }: { onClose: () => void }) {
  const client = useQueryClient()
  const [file, setFile] = useState<File>()
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<Awaited<ReturnType<typeof api.projects.import>> | null>(null)
  const importing = useRef(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!file || importing.current) return
    if (file.name.toLowerCase().endsWith('.json')) {
      setError('To import pipeline JSON, open a project and choose Import definition from the pipeline menu.')
      return
    }
    if (file.size > 1024 ** 3) {
      setError('The project archive exceeds 1 GiB.')
      return
    }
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
      <DialogContent showCloseButton={!busy}>
        <DialogHeader>
          <DialogTitle>{result ? 'Project imported' : 'Import project'}</DialogTitle>
          <DialogDescription>
            {result
              ? `“${result.project.name}” was created as a new project.`
              : 'Choose an Operad Studio ZIP. Saved pipelines and data files are copied into a new project. Run history and generated artifacts are not included.'}
          </DialogDescription>
        </DialogHeader>
        {result ? (
          <>
            {result.warnings.length > 0 && (
              <div className="space-y-2 text-sm">
                <p className="font-medium">Review before running</p>
                <ul className="max-h-52 list-disc overflow-auto pl-5">
                  {result.warnings.map((warning) => <li key={warning}>{warning}</li>)}
                </ul>
              </div>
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
            <FormField id="project-archive-file" label="Project archive" error={error}>
              <Input id="project-archive-file" type="file" accept=".zip,application/zip" disabled={busy}
                aria-invalid={Boolean(error)}
                onChange={(event) => { setFile(event.target.files?.[0]); setError(null) }} />
            </FormField>
            <FormField id="project-archive-name" label="Project name (optional)">
              <Input id="project-archive-name" value={name} maxLength={100} disabled={busy}
                placeholder="Use the name from the archive"
                onChange={(event) => { setName(event.target.value); setError(null) }} />
            </FormField>
            <DialogButtons submitLabel="Import project" busy={busy} busyLabel="Importing…" submitDisabled={!file} cancelDisabled={busy} />
          </form>
        )}
      </DialogContent>
    </Dialog>
  )
}
