import { useRun } from '@/api/hooks'
import type { RunSummary } from '@/api/types'
import { EmptyState } from '@/components/common/EmptyState'
import { GroupHeading } from '@/components/common/GroupHeading'
import { StatusBadge } from '@/components/common/StatusBadge'
import { Button } from '@/components/ui/button'
import { DialogClose, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { formatDateTime, formatDuration } from '@/lib/format'
import { RunLog } from '@/components/workspace/run-output/RunLog'
import { RunTimeline } from '@/components/workspace/run-output/RunTimeline'

export function RunDialog({ run, onOpenInOutput }: { run: RunSummary; onOpenInOutput: (run: RunSummary) => void }) {
  const { data, isLoading } = useRun(run.id)
  const startedAt = data?.started_at ?? run.started_at
  const duration = data?.started_at ? formatDuration(data.started_at, data.finished_at) : '—'
  return (
    <>
      <DialogHeader>
        <DialogTitle>{run.pipeline}</DialogTitle>
        <DialogDescription className="flex flex-wrap items-center gap-2">
          <StatusBadge status={run.status} />
          <span>{startedAt ? formatDateTime(startedAt) : 'not started'}</span>
          <span>{duration}</span>
        </DialogDescription>
      </DialogHeader>
      {isLoading && <EmptyState variant="inline" description="Loading run…" />}
      {data && (
        <div className="flex max-h-[55vh] flex-col gap-1 overflow-y-auto">
          <GroupHeading>Block results</GroupHeading>
          <RunTimeline run={data} />
          <GroupHeading>Events</GroupHeading>
          <RunLog run={data} />
        </div>
      )}
      <DialogFooter>
        <DialogClose render={<Button variant="outline" />}>Close</DialogClose>
        <Button variant="outline" onClick={() => onOpenInOutput(run)}>Show in output</Button>
      </DialogFooter>
    </>
  )
}
