import type { ReactNode } from 'react'
import { Button } from '@/components/ui/button'
import { DialogClose, DialogFooter } from '@/components/ui/dialog'
import { Spinner } from './Spinner'

type DialogButtonsProps = {
  submitLabel: string
  busy?: boolean
  busyLabel?: string
  submitDisabled?: boolean
  cancelLabel?: string
  cancelDisabled?: boolean
  /** Rendered at the far left of the footer, e.g. a destructive action. */
  extra?: ReactNode
}

export function DialogButtons({
  submitLabel,
  busy = false,
  busyLabel,
  submitDisabled = false,
  cancelLabel = 'Cancel',
  cancelDisabled = false,
  extra,
}: DialogButtonsProps) {
  return (
    <DialogFooter>
      {extra && <div className="mr-auto">{extra}</div>}
      <DialogClose render={<Button type="button" variant="outline" disabled={cancelDisabled} />}>
        {cancelLabel}
      </DialogClose>
      <Button type="submit" disabled={submitDisabled || busy} aria-busy={busy}>
        {busy && <Spinner />}
        {busy ? (busyLabel ?? submitLabel) : submitLabel}
      </Button>
    </DialogFooter>
  )
}
