import { useContentPreview, type PreviewSource } from '@/lib/preview'
import { cn } from '@/lib/utils'
import { EmptyState } from './EmptyState'

type ContentPreviewProps = {
  target: PreviewSource | null
  variant?: 'inline' | 'dialog'
  className?: string
}

/** Renders a file or artifact preview, shared by the output panel and dialogs. */
export function ContentPreview({ target, variant = 'inline', className }: ContentPreviewProps) {
  const { image, text, loading, truncated, error } = useContentPreview(target)

  if (!target) return <EmptyState variant="inline" description="Select a file or artifact to preview it here." />
  if (loading) return <EmptyState variant="inline" description="Loading preview…" />
  if (error) return <EmptyState variant="inline" description="Preview unavailable." />

  if (image) {
    return (
      <img
        className={cn('mx-auto max-h-full max-w-full rounded-lg object-contain', className)}
        src={image}
        alt={`Preview of ${target.name ?? 'item'}`}
      />
    )
  }

  if (text !== null) {
    return (
      <div className={cn('flex h-full flex-col', className)}>
        <pre
          className={cn(
            'my-1 overflow-auto rounded-lg border border-border bg-muted p-2 font-mono text-xs break-words whitespace-pre-wrap',
            variant === 'dialog' ? 'max-h-[45vh]' : 'max-h-full flex-1',
          )}
        >
          {text}
        </pre>
        {truncated && <p className="my-1 text-xs text-muted-foreground">Preview truncated to the first 64 KB.</p>}
      </div>
    )
  }

  return <EmptyState variant="inline" description="This item has no text preview." />
}
