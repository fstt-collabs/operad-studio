import { File as FileIcon, FileUp } from 'lucide-react'
import { useFileDrop } from '@/hooks/useFileDrop'
import { formatBytes } from '@/lib/files'
import { cn } from '@/lib/utils'

type FileDropFieldProps = {
  id: string
  label: string
  hint: string
  file?: File | null
  accept?: string
  disabled?: boolean
  onFile: (file: File) => void
  onError: (message: string) => void
}

export function FileDropField({ id, label, hint, file, accept, disabled, onFile, onError }: FileDropFieldProps) {
  const { dragging, dropProps } = useFileDrop({ onFile, onError, disabled })
  const Icon = file && !dragging ? FileIcon : FileUp

  return (
    <label
      htmlFor={id}
      {...dropProps}
      className={cn(
        'flex min-h-28 min-w-0 flex-col items-center justify-center gap-2 rounded-lg border border-dashed border-muted-foreground/45 bg-muted/30 px-4 py-4 text-center transition-colors',
        'has-focus-visible:border-ring has-focus-visible:ring-2 has-focus-visible:ring-ring/50',
        disabled ? 'cursor-not-allowed opacity-60' : 'cursor-pointer hover:border-ring hover:bg-muted/60',
        dragging && 'border-primary bg-primary/5',
      )}
    >
      <input
        id={id}
        type="file"
        className="sr-only"
        accept={accept}
        disabled={disabled}
        aria-label={label}
        aria-describedby={`${id}-hint`}
        onChange={(event) => {
          const input = event.currentTarget
          const selected = input.files?.[0]
          input.value = ''
          if (selected) onFile(selected)
        }}
      />
      <Icon aria-hidden className="size-5 text-muted-foreground" />
      <span className="max-w-full truncate font-medium" role="status" title={file?.name}>
        {dragging ? 'Release to select file' : file?.name ?? label}
      </span>
      <span id={`${id}-hint`} className="flex flex-wrap justify-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
        {file ? (
          <>
            <span className="whitespace-nowrap">{formatBytes(file.size)}</span>
            <span className="underline underline-offset-2">Choose a different file</span>
          </>
        ) : (
          <>
            <span><span className="underline underline-offset-2">Browse files</span> or drag and drop</span>
            <span className="whitespace-nowrap">{hint}</span>
          </>
        )}
      </span>
    </label>
  )
}
