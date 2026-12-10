import { useEffect, useRef, useState, type FormEvent } from 'react'
import { TriangleAlert } from 'lucide-react'
import { useUploadDataFile } from '@/api/hooks'
import { DialogButtons } from '@/components/common/DialogButtons'
import { FileDropField } from '@/components/common/FileDropField'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { errorMessage } from '@/lib/errors'
import { readFileAsBase64 } from '@/lib/files'

export function UploadDialog({ projectId, onClose }: { projectId: string; onClose: () => void }) {
  const upload = useUploadDataFile(projectId)
  const [file, setFile] = useState<File | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const cancelled = useRef(false)
  useEffect(() => {
    cancelled.current = false
    return () => { cancelled.current = true }
  }, [])
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!file || submitting) return
    setSubmitting(true)
    setError(null)
    try {
      const content = await readFileAsBase64(file)
      if (cancelled.current) return
      await upload.mutateAsync({ name: file.name, content })
      if (!cancelled.current) onClose()
    } catch (err) {
      if (!cancelled.current) setError(errorMessage(err, 'Could not upload the data file.'))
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
      <form onSubmit={submit} className="flex flex-col gap-4">
        <FileDropField
          id="upload-file" label="Choose a data file" hint="One file"
          file={file} disabled={submitting || upload.isPending}
          onFile={(selected) => { setFile(selected); setError(null) }}
          onError={(message) => { setFile(null); setError(message) }}
        />
        {error && (
          <Alert variant="destructive">
            <TriangleAlert aria-hidden />
            <AlertDescription className="wrap-anywhere">{error}</AlertDescription>
          </Alert>
        )}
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
