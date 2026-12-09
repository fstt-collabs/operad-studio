import { useRef, useState, type MouseEvent, type PointerEvent } from 'react'
import { Maximize } from 'lucide-react'
import { isTextPreview } from '@/lib/files'
import { useContentPreview, type PreviewSource } from '@/lib/preview'
import { cn } from '@/lib/utils'
import { ScrollArea } from '@/components/ui/scroll-area'
import { Dialog, DialogContent, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { EmptyState } from './EmptyState'
import { TablePreview } from './TablePreview'

type ContentPreviewProps = {
  target: PreviewSource | null
  className?: string
}

/** Renders a file or artifact preview in the output panel. */
export function ContentPreview({ target, className }: ContentPreviewProps) {
  const { image, text, table, loading, truncated, error } = useContentPreview(target?.pruned ? null : target)
  const name = target?.name ?? ''

  if (!target) return <EmptyState variant="inline" description="Select a file or artifact to preview it here." />
  if (target.pruned) return <EmptyState variant="inline" description="This artifact was pruned." />
  if (loading) return <EmptyState variant="inline" description="Loading preview…" />
  if (error) return <EmptyState variant="inline" description={error} />
  if (image) {
    return <ImagePreview key={`${target.kind}:${target.id}`} src={image} name={name} className={className} />
  }
  if ((target.kind === 'file' || target.artifactKind === 'dataset.export') && !isTextPreview(name)) {
    return <EmptyState variant="inline" description="This file type can be previewed after downloading." />
  }

  if (table) return <TablePreview table={table} className={className} />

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

function ImagePreview({ src, name, className }: { src: string; name: string; className?: string }) {
  const [failed, setFailed] = useState(false)
  if (failed) return <EmptyState variant="inline" description="Could not display this image." />

  return (
    <Dialog>
      <DialogTrigger
        aria-label={`Open ${name || 'image'} fullscreen`}
        className={cn('group relative grid h-full w-full cursor-zoom-in place-items-center rounded-lg [container-type:size]', className)}
      >
        <img
          className="max-h-[100cqh] max-w-full rounded-lg object-contain"
          src={src}
          alt={name || 'Image preview'}
          onError={() => setFailed(true)}
        />
        <span className="absolute right-2 bottom-2 flex items-center gap-1 rounded-md border bg-background px-2 py-1 text-xs shadow-sm">
          <Maximize className="size-3" aria-hidden /> Fullscreen
        </span>
      </DialogTrigger>
      <DialogContent className="h-dvh max-w-none rounded-none bg-neutral-950 p-0 text-white sm:max-w-none [&>[data-slot=dialog-close]]:bg-neutral-800 [&>[data-slot=dialog-close]]:text-white">
        <DialogTitle className="sr-only">{name || 'Image preview'}</DialogTitle>
        <ImageViewer src={src} name={name} />
      </DialogContent>
    </Dialog>
  )
}

const CENTER = { x: 0, y: 0 }

function constrain(value: number, limit: number, elastic = false) {
  const edge = Math.max(-limit, Math.min(limit, value))
  const excess = value - edge
  return elastic ? edge + excess * 0.3 / (1 + Math.abs(excess) / 240) : edge
}

function ImageViewer({ src, name }: { src: string; name: string }) {
  const image = useRef<HTMLImageElement>(null)
  const viewport = useRef<HTMLDivElement>(null)
  const drag = useRef<{ id: number; x: number; y: number; origin: typeof CENTER } | null>(null)
  const didDrag = useRef(false)
  const [zoomWidth, setZoomWidth] = useState(0)
  const [offset, setOffset] = useState(CENTER)
  const [dragging, setDragging] = useState(false)
  const zoomed = zoomWidth > 0

  function constrainOffset(x: number, y: number, width: number, height: number, elastic = false) {
    const pane = viewport.current
    if (!pane) return CENTER
    return {
      x: constrain(x, Math.max(0, (width - pane.clientWidth) / 2), elastic),
      y: constrain(y, Math.max(0, (height - pane.clientHeight) / 2), elastic),
    }
  }

  function toggleZoom(event: MouseEvent<HTMLButtonElement>) {
    if (didDrag.current && event.detail > 0) return
    if (zoomed) {
      setZoomWidth(0)
      setOffset(CENTER)
      return
    }
    const bounds = image.current?.getBoundingClientRect()
    if (!bounds?.width || !bounds.height) return
    const x = event.detail ? bounds.left + bounds.width / 2 - event.clientX : 0
    const y = event.detail ? bounds.top + bounds.height / 2 - event.clientY : 0
    setOffset(constrainOffset(x, y, bounds.width * 2, bounds.height * 2))
    setZoomWidth(bounds.width * 2)
  }

  function startDrag(event: PointerEvent<HTMLButtonElement>) {
    if (!event.isPrimary || event.button !== 0) return
    didDrag.current = false
    event.currentTarget.setPointerCapture(event.pointerId)
    drag.current = { id: event.pointerId, x: event.clientX, y: event.clientY, origin: offset }
  }

  function moveDrag(event: PointerEvent<HTMLButtonElement>) {
    const start = drag.current
    const picture = image.current
    if (!start || start.id !== event.pointerId || !picture) return
    const dx = event.clientX - start.x
    const dy = event.clientY - start.y
    if (!didDrag.current && Math.hypot(dx, dy) < 5) return
    didDrag.current = true
    setDragging(true)
    setOffset(constrainOffset(start.origin.x + dx, start.origin.y + dy, picture.clientWidth, picture.clientHeight, true))
  }

  function endDrag(event: PointerEvent<HTMLButtonElement>) {
    if (drag.current?.id !== event.pointerId) return
    drag.current = null
    setDragging(false)
    const picture = image.current
    if (picture && didDrag.current) {
      setOffset((current) => constrainOffset(current.x, current.y, picture.clientWidth, picture.clientHeight))
    }
  }

  return (
    <div className="relative min-h-0 min-w-0">
      <div ref={viewport} className="absolute inset-0 overflow-clip [container-type:size]">
        <div className="flex h-full w-full items-center justify-center">
          <button
            type="button"
            aria-label={zoomed ? 'Zoom out' : 'Zoom in'}
            className={cn(
              'block shrink-0 touch-none select-none',
              dragging && 'cursor-grabbing',
              !dragging && (zoomed ? 'cursor-grab' : 'cursor-zoom-in'),
              !dragging && 'motion-safe:transition-transform motion-safe:duration-300 motion-safe:ease-out',
            )}
            style={{ transform: `translate3d(${offset.x}px, ${offset.y}px, 0)` }}
            onClick={toggleZoom}
            onPointerDown={startDrag}
            onPointerMove={moveDrag}
            onPointerUp={endDrag}
            onPointerCancel={endDrag}
            onLostPointerCapture={endDrag}
          >
            <img
              ref={image}
              className={cn('block', zoomed ? 'max-w-none' : 'max-h-[100cqh] max-w-[100cqw]')}
              style={zoomed ? { width: zoomWidth } : undefined}
              src={src}
              alt={name || 'Image preview'}
              draggable={false}
            />
          </button>
        </div>
      </div>
      <p className="pointer-events-none absolute bottom-4 left-1/2 -translate-x-1/2 rounded-md bg-black/70 px-3 py-1 text-center text-xs text-white">
        {zoomed ? 'Drag to pan. Click to zoom out.' : 'Click to zoom in'}
      </p>
    </div>
  )
}
