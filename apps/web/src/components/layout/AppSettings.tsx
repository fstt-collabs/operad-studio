import { useState, type FormEvent } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Settings2 } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/api/client'
import type { RuntimeSettings } from '@/api/types'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { errorMessage } from '@/lib/errors'
import { settingsQueryKey, useAppSettings } from '@/lib/preferences'

export function AppSettings() {
  const [open, setOpen] = useState(false)
  const settings = useAppSettings()
  const queryClient = useQueryClient()
  const save = useMutation({
    mutationFn: api.settings.update,
    onSuccess: (updated, submitted) => {
      const needsRestart = settings.data?.max_run_workers !== submitted.max_run_workers ||
        settings.data?.max_block_workers !== submitted.max_block_workers
      queryClient.setQueryData(settingsQueryKey, updated)
      setOpen(false)
      toast.success(needsRestart ? 'Settings saved. Restart to apply execution limits.' : 'Settings saved.')
    },
  })

  return (
    <Dialog open={open} onOpenChange={(next) => {
      if (save.isPending) return
      save.reset()
      setOpen(next)
    }}>
      <DialogTrigger
        render={<Button variant="ghost" size="icon" />}
        aria-label="Application settings"
        title="Application settings"
      >
        <Settings2 aria-hidden />
      </DialogTrigger>
      <DialogContent className="flex max-h-[85dvh] flex-col gap-4 sm:max-w-lg" showCloseButton={!save.isPending}>
        <DialogHeader className="shrink-0 pr-7">
          <DialogTitle>Settings</DialogTitle>
          <DialogDescription>Appearance, canvas behavior, and execution limits.</DialogDescription>
        </DialogHeader>
        {open && (settings.data ? (
          <SettingsForm
            settings={settings.data}
            saving={save.isPending}
            error={save.isError ? errorMessage(save.error, 'Could not save settings.') : null}
            onSave={save.mutate}
          />
        ) : settings.isFetching ? (
          <p role="status" className="text-muted-foreground">Loading settings…</p>
        ) : (
          <>
            <p role="alert" className="text-destructive">{errorMessage(settings.error, 'Could not load settings.')}</p>
            <DialogFooter>
              <Button variant="outline" onClick={() => void settings.refetch()}>Retry</Button>
            </DialogFooter>
          </>
        ))}
      </DialogContent>
    </Dialog>
  )
}

type SettingsFormProps = {
  settings: RuntimeSettings
  saving: boolean
  error: string | null
  onSave: (settings: RuntimeSettings) => void
}

function SettingsForm({ settings, saving, error, onSave }: SettingsFormProps) {
  const [draft, setDraft] = useState(settings)
  const [runWorkers, setRunWorkers] = useState(String(settings.max_run_workers))
  const [blockWorkers, setBlockWorkers] = useState(String(settings.max_block_workers))
  const changed = Number(runWorkers) !== settings.max_run_workers ||
    Number(blockWorkers) !== settings.max_block_workers ||
    draft.theme !== settings.theme ||
    draft.edge_style !== settings.edge_style ||
    draft.pipeline_switch_view !== settings.pipeline_switch_view

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!changed || saving) return
    onSave({ ...draft, max_run_workers: Number(runWorkers), max_block_workers: Number(blockWorkers) })
  }

  return (
    <form onSubmit={submit} className="flex min-h-0 flex-col gap-4">
      <div className="min-h-0 overflow-y-auto p-1">
        <fieldset disabled={saving} className="space-y-3">
          <legend className="mb-3 text-xs font-semibold text-muted-foreground">Appearance</legend>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <label htmlFor="settings-theme" className="font-medium">Theme</label>
            <Select
              value={draft.theme}
              disabled={saving}
              onValueChange={(theme) => { if (theme) setDraft({ ...draft, theme }) }}
              items={{ system: 'Follow system', light: 'Light', dark: 'Dark' }}
            >
              <SelectTrigger id="settings-theme" className="w-44"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="system">Follow system</SelectItem>
                <SelectItem value="light">Light</SelectItem>
                <SelectItem value="dark">Dark</SelectItem>
              </SelectContent>
            </Select>
          </div>
        </fieldset>
        <fieldset disabled={saving} className="mt-5 space-y-3">
          <legend className="mb-3 text-xs font-semibold text-muted-foreground">Canvas</legend>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <label htmlFor="settings-edges" className="font-medium">Connection style</label>
            <Select
              value={draft.edge_style}
              disabled={saving}
              onValueChange={(edge_style) => { if (edge_style) setDraft({ ...draft, edge_style }) }}
              items={{ orthogonal: 'Right angles', bezier: 'Curved' }}
            >
              <SelectTrigger id="settings-edges" className="w-44"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="orthogonal">Right angles</SelectItem>
                <SelectItem value="bezier">Curved</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <label htmlFor="settings-viewport" className="font-medium">When switching pipelines</label>
            <Select
              value={draft.pipeline_switch_view}
              disabled={saving}
              onValueChange={(pipeline_switch_view) => {
                if (pipeline_switch_view) setDraft({ ...draft, pipeline_switch_view })
              }}
              items={{ fit: 'Fit pipeline to view', keep: 'Keep pan and zoom' }}
            >
              <SelectTrigger id="settings-viewport" className="w-44"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="fit">Fit pipeline to view</SelectItem>
                <SelectItem value="keep">Keep pan and zoom</SelectItem>
              </SelectContent>
            </Select>
          </div>
        </fieldset>
        <fieldset disabled={saving} className="mt-5 space-y-3" aria-describedby="settings-execution-help">
          <legend className="mb-2 text-xs font-semibold text-muted-foreground">Execution</legend>
          <p id="settings-execution-help" className="text-xs text-muted-foreground">
            Changes take effect after restart. Higher limits can use more CPU and memory.
          </p>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <label htmlFor="settings-run-workers" className="font-medium">Concurrent pipeline runs</label>
            <Input
              id="settings-run-workers"
              type="number"
              required
              min={1}
              max={Number.MAX_SAFE_INTEGER}
              value={runWorkers}
              className="w-24"
              onChange={(event) => setRunWorkers(event.target.value)}
            />
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <label htmlFor="settings-block-workers" className="font-medium">Concurrent blocks per run</label>
            <Input
              id="settings-block-workers"
              type="number"
              required
              min={1}
              max={32}
              value={blockWorkers}
              className="w-24"
              onChange={(event) => setBlockWorkers(event.target.value)}
            />
          </div>
        </fieldset>
      </div>
      <div className="shrink-0 space-y-3 border-t border-border pt-4">
        {error && <p role="alert" className="text-xs text-destructive">{error}</p>}
        <DialogFooter className="flex-row justify-end">
          <DialogClose render={<Button variant="outline" />} disabled={saving}>Cancel</DialogClose>
          <Button type="submit" disabled={saving || !changed}>{saving ? 'Saving…' : 'Save changes'}</Button>
        </DialogFooter>
      </div>
    </form>
  )
}
