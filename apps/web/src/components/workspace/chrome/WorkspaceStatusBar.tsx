import { useEffect, useState } from 'react'
import { CircleCheck, CircleX, Search, TriangleAlert } from 'lucide-react'
import type { RunStatus, ValidationIssue } from '@/api/types'
import { StatusText } from '@/components/common/StatusText'
import { Button } from '@/components/ui/button'
import { RunProgress } from '@/components/workspace/run-output/RunProgress'
import { cn } from '@/lib/utils'

export function WorkspaceStatusBar({ dirty, issues, run, nodeCount, edgeCount, live, onIssues, onOutput, onRun }: {
  dirty: boolean
  issues: ValidationIssue[]
  run: {
    status: RunStatus
    done: number
    total: number
    blockStatuses: RunStatus[]
    startedAt: string | null
    finishedAt: string | null
  } | null
  nodeCount: number
  edgeCount: number
  live: boolean
  onIssues: () => void
  onOutput: () => void
  onRun: () => void
}) {
  const errors = issues.filter((issue) => issue.severity === 'error').length
  const warnings = issues.length - errors
  const active = run?.status === 'pending' || run?.status === 'running'
  const runLabel = run?.status === 'pending' ? 'queued' : run?.status
  return (
    <footer className="grid grid-cols-[1fr_auto_1fr] items-center gap-2 border-t border-border bg-sidebar px-2.5 py-0.5 text-xs max-[599px]:grid-cols-[1fr_auto]">
      <div className="flex min-w-0 items-center gap-2">
        <span className="text-muted-foreground">{dirty ? 'Unsaved changes' : 'Saved'}</span>
        <Button variant="ghost" size="xs" className="whitespace-nowrap text-inherit hover:text-primary" onClick={onIssues} title="Show validation issues">
          {errors > 0
            ? <CircleX aria-hidden className="size-3.5 icon-align text-destructive" />
            : warnings > 0
              ? <TriangleAlert aria-hidden className="size-3.5 icon-align text-warning" />
              : <CircleCheck aria-hidden className="size-3.5 icon-align text-success" />}
          <span>{errors} errors</span>
          <span>{warnings} warnings</span>
        </Button>
      </div>
      <div className="flex min-w-0 items-center gap-2">
        {run ? (
          <Button variant="ghost" size="xs" className="whitespace-nowrap text-inherit hover:text-primary" onClick={onRun} title={`Open ${runLabel} run details`}>
            {run.status === 'pending' || (!active && !run.startedAt)
              ? <StatusText status={run.status}>{runLabel}</StatusText>
              : active
              ? <>
                  <StatusText status={run.status}>{runLabel}</StatusText>
                  <span>{run.done}/{run.total}</span>
                  <RunClock startedAt={run.startedAt} finishedAt={run.finishedAt} />
                </>
              : <>
                  <span className={run.status === 'failed' ? 'text-destructive' : run.status === 'succeeded' ? 'text-success' : 'text-muted-foreground'}>
                    {outcomeSummary(run.blockStatuses)}
                  </span>
                  <span className="text-muted-foreground">,</span>
                  <RunClock startedAt={run.startedAt} finishedAt={run.finishedAt} />
                </>}
            {run.status === 'running' && <LiveDot live={live} />}
          </Button>
        ) : (
          <span className="text-muted-foreground">No active run</span>
        )}
        {run?.status === 'running' && (
          <RunProgress status={run.status} done={run.done} total={run.total} className="w-24 max-[899px]:hidden" />
        )}
      </div>
      <div className="flex min-w-0 items-center justify-end gap-2 max-[599px]:hidden">
        <span className="inline-flex items-center gap-1 whitespace-nowrap">
          <span>{nodeCount} blocks</span>
          <span>{edgeCount} links</span>
        </span>
        <Button variant="ghost" size="xs" className="whitespace-nowrap text-inherit hover:text-primary" onClick={onOutput} title="Show output panel">
          <Search aria-hidden className="size-3.5 icon-align" />Output
        </Button>
      </div>
    </footer>
  )
}

function outcomeSummary(statuses: RunStatus[]): string {
  const outcomes: RunStatus[] = ['failed', 'skipped', 'cancelled', 'succeeded']
  const summary = outcomes.flatMap((status) => {
    const count = statuses.filter((item) => item === status).length
    return count > 0 ? [`${count} ${status}`] : []
  })
  return summary.join(', ') || 'no blocks'
}

function LiveDot({ live }: { live: boolean }) {
  return (
    <span
      className={cn('size-1.5 rounded-full', live ? 'bg-success' : 'bg-muted-foreground')}
      title={live ? 'Receiving live progress' : 'Connecting to the run stream'}
      aria-label={live ? 'Live' : 'Connecting'}
    />
  )
}

function RunClock({ startedAt, finishedAt }: { startedAt: string | null; finishedAt: string | null }) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (finishedAt) return
    const timer = window.setInterval(() => setNow(Date.now()), 250)
    return () => window.clearInterval(timer)
  }, [finishedAt])
  if (!startedAt) return <>—</>
  const seconds = Math.max(0, (new Date(finishedAt ?? now).getTime() - new Date(startedAt).getTime()) / 1000)
  return <>{seconds < 0.1 ? '<0.1s' : `${seconds.toFixed(1)}s`}</>
}
