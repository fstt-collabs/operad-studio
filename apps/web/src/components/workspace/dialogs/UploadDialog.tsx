import { useEffect, useRef, useState, type FormEvent } from 'react'
import { toast } from 'sonner'
import { useUploadDataFile } from '@/api/hooks'
import { DialogButtons } from '@/components/common/DialogButtons'
import { FormField } from '@/components/common/FormField'
import { DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { errorMessage } from '@/lib/errors'
import { formatBytes, readFileAsBase64 } from '@/lib/files'

export function UploadDialog({ projectId, onClose }: { projectId: string; onClose: () => void }) {
  const upload = useUploadDataFile(projectId)
  const [file, setFile] = useState<File | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const cancelled = useRef(false)
  useEffect(() => {
    cancelled.current = false
    return () => { cancelled.current = true }
  }, [])
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!file || submitting) return
    setSubmitting(true)
    try {
      const content = await readFileAsBase64(file)
      if (cancelled.current) return
      await upload.mutateAsync({ name: file.name, content })
      if (!cancelled.current) onClose()
    } catch (err) {
      if (!cancelled.current) toast.error(errorMessage(err), { id: 'upload-file' })
    } finally {
      if (!cancelled.current) setSubmitting(false)
    }
  }
  return (
    <>
      <DialogHeader>
        <DialogTitle>Upload data file</DialogTitle>
        <DialogDescription>The file stays on this machine under the project's data directory.</DialogDescription>
      </DialogHeader>
      <form onSubmit={(event) => void submit(event)} className="flex flex-col gap-6">
        <FormField id="upload-file" label="File" required>
          <Input id="upload-file" type="file" onChange={(event) => setFile(event.target.files?.[0] ?? null)} required />
        </FormField>
        {file && <p className="text-xs text-muted-foreground">{file.name} {formatBytes(file.size)}</p>}
        <DialogButtons
          submitLabel="Upload"
          busy={submitting || upload.isPending}
          busyLabel="Uploading…"
          submitDisabled={!file}
        />
      </form>
    </>
  )
}
