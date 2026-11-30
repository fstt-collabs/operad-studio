import type { RunDetail } from '@/api/types'
import { EmptyState } from '@/components/common/EmptyState'
import { StatusText } from '@/components/common/StatusText'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { formatDuration } from '@/lib/format'

export function RunTimeline({ run }: { run: RunDetail | null }) {
  if (!run) return <EmptyState variant="inline" description="No run selected." />
  if (run.blocks.length === 0) return <EmptyState variant="inline" description="No block results yet." />
  return (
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
        {run.blocks.map((block) => (
          <TableRow key={block.block}>
            <TableCell>{block.block}</TableCell>
            <TableCell><StatusText status={block.status} /></TableCell>
            <TableCell>{block.started_at ? formatDuration(block.started_at, block.finished_at) : '—'}</TableCell>
            <TableCell className="max-w-[22rem] whitespace-normal break-words text-muted-foreground">
              {(block.error ?? Object.keys(block.outputs).join(', ')) || '—'}
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}
