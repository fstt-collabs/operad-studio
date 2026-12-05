import type { RunDetail, RunStatus, ValidationIssue } from '@/api/types'
import { EmptyState } from '@/components/common/EmptyState'
import { StatusText } from '@/components/common/StatusText'
import { Button } from '@/components/ui/button'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { formatDuration } from '@/lib/format'
import { cn } from '@/lib/utils'
import { issueText } from '@/lib/validation'

export function RunTimeline({ run, canFocusRunBlock, onFocusIssue }: {
  run: RunDetail | null
  canFocusRunBlock: (block: string) => boolean
  onFocusIssue: (issue: ValidationIssue) => void
}) {
  if (!run) return <EmptyState variant="inline" description="No run selected." />
  if (run.blocks.length === 0) {
    return <EmptyState variant="inline" description={run.issue?.message ?? 'No block results yet.'} />
  }
  const active = run.status === 'pending' || run.status === 'running'
  return (
    <div className="flex flex-col gap-2">
      {run.issue && <p className="text-xs text-destructive">{run.issue.message}</p>}
      <Table className="text-xs">
        <TableHeader>
          <TableRow>
            <TableHead>Block</TableHead>
            <TableHead>Status</TableHead>
            <TableHead>Duration</TableHead>
            <TableHead>Result</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {run.blocks.map((block) => {
            const issue = block.issue
            const focusable = issue?.block === block.block && canFocusRunBlock(block.block)
            const result = issue ? issueText(issue) : block.error ?? Object.keys(block.outputs).join(', ')
            return (
              <TableRow key={block.block} className={cn(block.status === 'running' && 'bg-primary/5')}>
                <TableCell className="font-medium">{block.block}</TableCell>
                <TableCell><StatusText status={block.status} /></TableCell>
                <TableCell className="tabular-nums">{duration(block, active)}</TableCell>
                <TableCell className="max-w-[22rem] whitespace-normal break-words text-muted-foreground">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span>{result || '—'}</span>
                    {focusable && (
                      <Button type="button" variant="outline" size="xs" onClick={() => onFocusIssue(issue)}>
                        Go to block
                      </Button>
                    )}
                  </div>
                </TableCell>
              </TableRow>
            )
          })}
        </TableBody>
      </Table>
    </div>
  )
}

/** Finished blocks show their exact duration; a running one counts up. */
function duration(block: RunDetail['blocks'][number], active: boolean): string {
  if (!block.started_at) return '—'
  if (block.finished_at) return formatDuration(block.started_at, block.finished_at)
  if (block.status === ('running' as RunStatus) && active) {
    const seconds = Math.max(0, (Date.now() - new Date(block.started_at).getTime()) / 1000)
    return `${seconds.toFixed(1)}s…`
  }
  return '—'
}
