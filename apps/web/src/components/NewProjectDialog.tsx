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
import { api } from '../api/client'
import type { ProjectInfo } from '../api/types'

type NewProjectDialogProps = {
  open: boolean
  onOpenChange: (open: boolean) => void
  onCreated: (project: ProjectInfo) => void
}

export function NewProjectDialog({ open, onOpenChange, onCreated }: NewProjectDialogProps) {
  const [name, setName] = useState('')
  const [creating, setCreating] = useState(false)
  const [error, setError] = useState<string | null>(null)

  function handleOpenChange(next: boolean) {
    if (next) {
      setName('')
      setError(null)
    }
    onOpenChange(next)
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const trimmed = name.trim()
    if (!trimmed || creating) return

    setCreating(true)
    setError(null)
    try {
      const project = await api.projects.create({ name: trimmed })
      onCreated(project)
      handleOpenChange(false)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not create the project')
    } finally {
      setCreating(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogContent aria-label="New project">
        <DialogHeader>
          <DialogTitle>New project</DialogTitle>
          <DialogDescription>
            A project keeps your data files, pipelines, runs and artifacts together. Everything stays
            on this machine.
          </DialogDescription>
        </DialogHeader>

        <form className="flex flex-col gap-4" onSubmit={(event) => void submit(event)}>
          <div className="flex flex-col gap-1.5">
            <div className="flex items-baseline justify-between gap-3">
              <label htmlFor="new-project-name" className="text-sm font-medium">
                Project name
              </label>
              <span className="font-mono text-xs tabular-nums text-muted-foreground">
                {name.length}/100
              </span>
            </div>
            <input
              id="new-project-name"
              autoFocus
              autoComplete="off"
              maxLength={100}
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="e.g. Customer churn analysis"
              aria-invalid={Boolean(error)}
              aria-describedby={error ? 'new-project-error' : undefined}
              className="h-11 w-full rounded-lg border border-input bg-background px-3 text-sm shadow-inset outline-none placeholder:text-muted-foreground focus-visible:border-ring/60 focus-visible:ring-3 focus-visible:ring-ring/25"
            />
            {error && (
              <p id="new-project-error" role="alert" className="text-sm text-destructive">
                {error}
              </p>
            )}
          </div>

          <DialogFooter>
            <DialogClose render={<Button type="button" variant="outline" disabled={creating} />}>
              Cancel
            </DialogClose>
            <Button type="submit" disabled={creating || !name.trim()} aria-busy={creating}>
              {creating && <LoaderCircle className="size-3.5 animate-spin" aria-hidden />}
              {creating ? 'Creating…' : 'Create project'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
