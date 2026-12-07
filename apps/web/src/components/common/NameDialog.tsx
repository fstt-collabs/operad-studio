import { useState, type FormEvent, type ReactNode } from 'react'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { errorMessage } from '@/lib/errors'
import { DialogButtons } from './DialogButtons'
import { fieldAria } from './fieldAria'
import { FormField } from './FormField'

type NameDialogProps = {
  open: boolean
  onOpenChange: (open: boolean) => void
  title: string
  description: ReactNode
  label: string
  initialValue?: string
  placeholder?: string
  submitLabel: string
  busyLabel?: string
  maxLength?: number
  showCounter?: boolean
  idPrefix?: string
  extraFooter?: ReactNode
  /** Close after a successful submit. Disable when the parent decides what opens next. */
  closeOnSubmit?: boolean
  onSubmit: (value: string) => Promise<void>
}

/** Single-name dialog shared by create/rename flows for projects and pipelines. */
export function NameDialog(props: NameDialogProps) {
  const [busy, setBusy] = useState(false)
  return (
    <Dialog
      open={props.open}
      onOpenChange={(open) => {
        // A submit in flight must not be orphaned by an apparent cancel.
        if (!open && busy) return
        props.onOpenChange(open)
      }}
    >
      <DialogContent showCloseButton={!busy}>
        {props.open && <NameDialogForm {...props} busy={busy} setBusy={setBusy} />}
      </DialogContent>
    </Dialog>
  )
}

function NameDialogForm({
  onOpenChange,
  title,
  description,
  label,
  initialValue = '',
  placeholder,
  submitLabel,
  busyLabel,
  maxLength = 100,
  showCounter = false,
  idPrefix = 'name',
  extraFooter,
  closeOnSubmit = true,
  onSubmit,
  busy,
  setBusy,
}: NameDialogProps & { busy: boolean; setBusy: (busy: boolean) => void }) {
  const id = `${idPrefix}-name`
  const [value, setValue] = useState(initialValue)
  const [error, setError] = useState<string | null>(null)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const trimmed = value.trim()
    if (!trimmed || busy) return
    setBusy(true)
    setError(null)
    try {
      await onSubmit(trimmed)
      if (closeOnSubmit) onOpenChange(false)
    } catch (err) {
      setError(errorMessage(err, 'Could not save.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <DialogHeader>
        <DialogTitle>{title}</DialogTitle>
        <DialogDescription>{description}</DialogDescription>
      </DialogHeader>
      <form onSubmit={(event) => void submit(event)} className="flex flex-col gap-6">
        <FormField
          id={id}
          label={label}
          error={error}
          required
          counter={showCounter && maxLength ? { value: value.length, max: maxLength } : undefined}
        >
          <Input
            id={id}
            autoFocus
            autoComplete="off"
            maxLength={maxLength}
            value={value}
            placeholder={placeholder}
            onChange={(event) => setValue(event.target.value)}
            {...fieldAria(id, { error })}
          />
        </FormField>
        <DialogButtons
          submitLabel={submitLabel}
          busyLabel={busyLabel}
          busy={busy}
          submitDisabled={!value.trim()}
          extra={extraFooter}
        />
      </form>
    </>
  )
}
