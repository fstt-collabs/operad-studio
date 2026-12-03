import { useMemo } from 'react'
import { isTextPreview } from '@/lib/files'
import { useContentPreview, type PreviewSource } from '@/lib/preview'
import { isTabularName, parseTable } from '@/lib/table'
import { cn } from '@/lib/utils'
import { ScrollArea } from '@/components/ui/scroll-area'
import { EmptyState } from './EmptyState'
import { TablePreview } from './TablePreview'

type ContentPreviewProps = {
  target: PreviewSource | null
  className?: string
}

/** Renders a file or artifact preview in the output panel. */
export function ContentPreview({ target, className }: ContentPreviewProps) {
  const { image, text, loading, truncated, error } = useContentPreview(target)
  const name = target?.name ?? ''
  const table = useMemo(() => {
    if (text === null || !isTabularName(name)) return null
    const parsed = parseTable(text, name)
    return parsed.columns.length > 0 ? parsed : null
  }, [text, name])

  if (!target) return <EmptyState variant="inline" description="Select a file or artifact to preview it here." />
  if (loading) return <EmptyState variant="inline" description="Loading preview…" />
  if (error) return <EmptyState variant="inline" description="Preview unavailable." />
  if (target.kind === 'file' && !isTextPreview(name)) {
    return <EmptyState variant="inline" description="This file type can be previewed after downloading." />
  }

  if (image) {
    return (
      <img
        className={cn('mx-auto max-h-full max-w-full rounded-lg object-contain', className)}
        src={image}
        alt={`Preview of ${target.name ?? 'item'}`}
      />
    )
  }

  if (table) {
    return <TablePreview table={table} sourceTruncated={truncated} className={className} />
  }

  if (text !== null) {
    return (
      <div className={cn('flex flex-col gap-1', className)}>
        <div className="my-1 flex min-h-0 flex-col rounded-lg border border-border bg-muted p-1.5">
          <ScrollArea className="min-h-0" viewportClassName="p-2">
            <pre className="font-mono text-xs break-words whitespace-pre-wrap">{text}</pre>
          </ScrollArea>
        </div>
        {truncated && <p className="my-1 shrink-0 text-xs text-muted-foreground">Preview truncated to the first 64 KB.</p>}
      </div>
    )
  }

  return <EmptyState variant="inline" description="This item has no text preview." />
}
