import { useState, type FormEvent } from 'react'
import { LoaderCircle } from 'lucide-react'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { api } from '../api/client'
import type { ProjectInfo } from '../api/types'

type RenameProjectDialogProps = {
  project: ProjectInfo | null
  open: boolean
  onOpenChange: (open: boolean) => void
  onRenamed: (project: ProjectInfo) => void
}

export function RenameProjectDialog({
  project,
  open,
  onOpenChange,
  onRenamed,
}: RenameProjectDialogProps) {
  const [name, setName] = useState(project?.name ?? '')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  function handleOpenChange(next: boolean) {
    if (next) setError(null)
    onOpenChange(next)
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const trimmed = name.trim()
    if (!project || !trimmed || saving) return

    setSaving(true)
    setError(null)
    try {
      const updated = await api.projects.rename(project.id, { name: trimmed })
      onRenamed(updated)
      handleOpenChange(false)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not rename the project')
    } finally {
      setSaving(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogContent aria-label="Rename project">
        <DialogHeader>
          <DialogTitle>Rename project</DialogTitle>
          <DialogDescription>Give this project a different name.</DialogDescription>
        </DialogHeader>

        <form className="flex flex-col gap-4" onSubmit={(event) => void submit(event)}>
          <div className="flex flex-col gap-1.5">
            <label htmlFor="rename-project-name" className="text-sm font-medium">
              Project name
            </label>
            <Input
              id="rename-project-name"
              autoFocus
              autoComplete="off"
              maxLength={100}
              value={name}
              onChange={(event) => setName(event.target.value)}
              aria-invalid={Boolean(error)}
              aria-describedby={error ? 'rename-project-error' : undefined}
            />
            {error && (
              <p id="rename-project-error" role="alert" className="text-sm text-destructive">
                {error}
              </p>
            )}
          </div>

          <DialogFooter>
            <DialogClose render={<Button type="button" variant="outline" disabled={saving} />}>
              Cancel
            </DialogClose>
            <Button type="submit" disabled={saving || !name.trim()} aria-busy={saving}>
              {saving && <LoaderCircle className="size-3.5 animate-spin" aria-hidden />}
              {saving ? 'Saving…' : 'Save'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
