import { useEffect, useRef } from 'react'
import type { RunDetail, RunEvent } from '@/api/types'
import { EmptyState } from '@/components/common/EmptyState'
import { Spinner } from '@/components/common/Spinner'
import { ScrollArea } from '@/components/ui/scroll-area'
import { describeEvent } from '@/lib/run'
import { cn } from '@/lib/utils'

const kindTone: Partial<Record<RunEvent['kind'], string>> = {
  block_failed: 'text-destructive',
  block_succeeded: 'text-success',
  run_finished: 'font-medium text-foreground',
}

const kindLabel: Record<RunEvent['kind'], string> = {
  run_started: 'started',
  block_started: 'running',
  log: 'log',
  block_succeeded: 'done',
  block_failed: 'failed',
  block_skipped: 'skipped',
  run_finished: 'finished',
}

export function RunLog({ run, running, live }: { run: RunDetail | null; running: boolean; live: boolean }) {
  const endRef = useRef<HTMLDivElement | null>(null)
  const pinned = useRef(true)

  useEffect(() => {
    if (!pinned.current) return
    endRef.current?.scrollIntoView({ block: 'end' })
  }, [run?.events.length])

  if (!run) return <EmptyState variant="inline" description="No run selected. Start a run to see its events here." />
  if (run.status === 'pending') return <EmptyState variant="inline" description="Queued. Waiting for a run slot." />
  if (run.events.length === 0) {
    return (
      <EmptyState
        variant="inline"
        icon={running ? <Spinner /> : undefined}
        description={running ? 'Starting the run…' : 'Waiting for events…'}
      />
    )
  }

  return (
    <ScrollArea
      className="h-full"
      onScroll={(event) => {
        const el = event.currentTarget
        pinned.current = el.scrollHeight - el.scrollTop - el.clientHeight < 24
      }}
    >
      <ol className="flex list-none flex-col gap-0.5 text-xs">
        {run.events.map((event, index) => (
          <li
            key={`${event.at}-${index}`}
            className="grid grid-cols-[5.5rem_5.5rem_minmax(0,1fr)] gap-2 py-0.5 max-[599px]:grid-cols-[4.5rem_minmax(0,1fr)]"
          >
            <time className="text-muted-foreground tabular-nums">{formatClock(event.at)}</time>
            <span className={cn('truncate text-muted-foreground uppercase max-[599px]:hidden', kindTone[event.kind])}>
              {kindLabel[event.kind]}
            </span>
            <span className={cn('whitespace-pre-wrap [overflow-wrap:anywhere]', kindTone[event.kind])}>
              {describeEvent(event)}
            </span>
          </li>
        ))}
        {running && (
          <li className="flex items-center gap-1.5 py-0.5 text-muted-foreground">
            <Spinner />
            <span>{live ? 'Following live…' : 'Waiting for the worker…'}</span>
          </li>
        )}
      </ol>
      <div ref={endRef} />
    </ScrollArea>
  )
}

/** Local wall-clock time with milliseconds, so bursts read in order. */
function formatClock(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? value
    : date.toLocaleTimeString(undefined, { hour12: false })
}
