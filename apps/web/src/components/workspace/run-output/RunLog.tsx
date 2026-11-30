import type { RunDetail } from '@/api/types'
import { EmptyState } from '@/components/common/EmptyState'
import { describeEvent } from '@/lib/run'
import { cn } from '@/lib/utils'

const kindTone: Partial<Record<RunDetail['events'][number]['kind'], string>> = {
  block_failed: 'text-destructive',
}

export function RunLog({ run }: { run: RunDetail | null }) {
  if (!run) return <EmptyState variant="inline" description="No run selected. Start a run to see its events here." />
  if (run.events.length === 0) return <EmptyState variant="inline" description="Waiting for events…" />
  return (
    <ol className="flex list-none flex-col gap-0.5 text-xs">
      {run.events.map((event, index) => (
        <li
          key={index}
          className="grid grid-cols-[5.5rem_8.5rem_minmax(0,1fr)] gap-2 py-0.5 max-[599px]:grid-cols-[4.5rem_minmax(0,1fr)]"
        >
          <time className="text-muted-foreground tabular-nums">{new Date(event.at).toLocaleTimeString()}</time>
          <span className={cn('text-muted-foreground max-[599px]:hidden', kindTone[event.kind])}>
            {event.kind.replace('_', ' ')}
          </span>
          <span className="break-words">{describeEvent(event)}</span>
        </li>
      ))}
    </ol>
  )
}
