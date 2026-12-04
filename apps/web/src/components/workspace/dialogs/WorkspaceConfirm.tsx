import { useState } from 'react'
import { toast } from 'sonner'
import type { RunSummary } from '@/api/types'
import { ConfirmDialog } from '@/components/common/ConfirmDialog'
import { Button } from '@/components/ui/button'
import { errorMessage } from '@/lib/errors'
import { formatName } from '@/lib/format'

export function WorkspaceConfirm({ title, message, confirmLabel, activeRuns, onCancelRuns, onConfirm, onCancel, onClose }: {
  title: string
  message: string
  confirmLabel: string
  activeRuns?: RunSummary[]
  onCancelRuns: (runs: RunSummary[]) => Promise<void>
  onConfirm: () => void | Promise<void>
  onCancel?: () => void
  onClose: () => void
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const running = activeRuns ?? []
  const blocked = running.length > 0
  async function confirm() {
    setBusy(true)
    setError(null)
    try {
      await onConfirm()
      onClose()
    } catch (err) {
      setError(errorMessage(err, 'Could not complete this action.'))
    } finally {
      setBusy(false)
    }
  }
  return (
    <ConfirmDialog
      open
      onOpenChange={(open) => { if (!open) onClose() }}
      title={title}
      description={message}
      confirmLabel={confirmLabel}
      busy={busy}
      disabled={blocked}
      error={error}
      onCancel={onCancel}
      onConfirm={() => void confirm()}
    >
      {blocked && (
        <div className="rounded-xl border border-border p-2.5 text-xs">
          <p>Active runs are blocking this action. Cancel them first, then try again.</p>
          <ul className="my-1.5 list-disc pl-4">
            {running.map((item) => <li key={item.id}>{formatName(item.pipeline)} {item.status}</li>)}
          </ul>
          <Button
            size="sm"
            variant="outline"
            disabled={busy}
            onClick={() => { void onCancelRuns(running).catch((err: unknown) => toast.error(errorMessage(err), { id: 'cancel-runs' })) }}
          >
            Cancel active runs
          </Button>
        </div>
      )}
    </ConfirmDialog>
  )
}
