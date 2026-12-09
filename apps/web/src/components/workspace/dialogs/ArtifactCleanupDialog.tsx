import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { api } from '@/api/client'
import { queryKeys } from '@/api/keys'
import {
  AlertDialog, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter,
  AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger,
} from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import { Field, FieldLabel } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { errorMessage } from '@/lib/errors'
import { formatBytes } from '@/lib/files'
import { plural } from '@/lib/format'

export function ArtifactCleanupDialog({ projectId }: { projectId: string }) {
  const client = useQueryClient()
  const [open, setOpen] = useState(false)
  const [keepInput, setKeepInput] = useState('5')
  const keep = Number(keepInput)
  const validKeep = Number.isInteger(keep) && keep >= 1 && keep <= 1000
  const preview = useQuery({
    queryKey: ['artifact-cleanup', projectId, keep],
    queryFn: ({ signal }) => api.projects.previewArtifactCleanup(projectId, keep, signal),
    enabled: open && validKeep,
    retry: false,
  })
  const cleanup = useMutation({
    mutationFn: ({ keep, token }: { keep: number; token: string }) =>
      api.projects.cleanArtifacts(projectId, keep, token),
    onSuccess: (result) => {
      void client.invalidateQueries({ queryKey: queryKeys.projectContext(projectId) })
      void client.invalidateQueries({ queryKey: ['artifact-cleanup', projectId] })
      toast.success(`Pruned ${result.count} ${plural(result.count, 'artifact')}.`)
      setOpen(false)
    },
    onError: () => { void preview.refetch() },
  })

  const data = validKeep ? preview.data : undefined
  const error = cleanup.error ?? preview.error
  return (
    <AlertDialog open={open} onOpenChange={(next) => {
      if (cleanup.isPending) return
      if (next) cleanup.reset()
      setOpen(next)
    }}>
      <AlertDialogTrigger render={<Button size="xs" variant="ghost" />}>
        Clean up
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Clean up old project artifacts</AlertDialogTitle>
          <AlertDialogDescription>
            Run history and project files stay available. Pinned artifacts and outputs used by a pipeline or run stay on disk.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <div className="space-y-3">
          <Field>
            <FieldLabel htmlFor="artifact-cleanup-keep">Successful runs to keep per pipeline</FieldLabel>
            <Input
              id="artifact-cleanup-keep"
              type="number"
              min={1}
              max={1000}
              value={keepInput}
              disabled={cleanup.isPending}
              onChange={(event) => { cleanup.reset(); setKeepInput(event.target.value) }}
            />
          </Field>
          <p role="status" className="text-sm">
            {!validKeep ? 'Enter a whole number from 1 to 1,000.'
              : preview.isFetching ? 'Checking artifacts…'
              : data?.count ? `${data.count} ${plural(data.count, 'artifact')} can be removed (${formatBytes(data.bytes)}).`
              : data ? 'No artifacts to remove.' : ''}
          </p>
          {error && <p role="alert" className="text-sm text-destructive">{errorMessage(error)}</p>}
        </div>
        <AlertDialogFooter>
          <AlertDialogCancel disabled={cleanup.isPending}>Cancel</AlertDialogCancel>
          <Button
            variant="destructive"
            disabled={!data?.count || preview.isFetching || preview.isError || cleanup.isPending}
            onClick={() => { if (data) cleanup.mutate({ keep, token: data.token }) }}
          >
            {cleanup.isPending ? 'Pruning…' : 'Prune artifacts'}
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}
