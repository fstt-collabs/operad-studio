import { Fragment } from 'react'
import { ScrollArea } from '@/components/ui/scroll-area'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import type { TableSample } from '@/lib/preview'
import { cn } from '@/lib/utils'

export function TablePreview({ table, className }: { table: TableSample; className?: string }) {
  const { columns, rows, columnCount, rowCount } = table
  const hiddenColumns = columnCount - columns.length
  const hiddenRows = rowCount - rows.length
  const columnGap = columns.findIndex((column, index) => index > 0 && column.index > columns[index - 1].index + 1)
  const span = columns.length + (hiddenColumns > 0 ? 2 : 1)

  return (
    <div className={cn('flex min-h-0 min-w-0 flex-col gap-1.5 [contain:inline-size]', className)}>
      <ScrollArea className="min-h-0 rounded-lg border border-border bg-card [&_[data-slot=table-container]]:overflow-visible">
        <Table className="text-xs">
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead scope="col" className="sticky top-0 z-10 h-8 bg-muted px-3 text-right text-muted-foreground">#</TableHead>
              {columns.map(({ index, name }, position) => (
                <Fragment key={index}>
                  {position === columnGap && (
                    <TableHead scope="col" className="sticky top-0 z-10 h-8 bg-muted px-3 text-center text-muted-foreground">
                      {hiddenColumns.toLocaleString()} hidden
                    </TableHead>
                  )}
                  <TableHead scope="col" title={name} className="sticky top-0 z-10 h-8 bg-muted px-3 font-medium">
                    <span className="block max-w-48 truncate">{name || `Column ${index + 1}`}</span>
                  </TableHead>
                </Fragment>
              ))}
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.length === 0 && (
              <TableRow><TableCell colSpan={span} className="py-3 text-center text-muted-foreground">No rows</TableCell></TableRow>
            )}
            {rows.map(({ number, values }, index) => (
              <Fragment key={number}>
                {index > 0 && number > rows[index - 1].number + 1 && (
                  <TableRow className="bg-muted/60 hover:bg-muted/60">
                    <TableCell colSpan={span} className="px-3 py-1.5 text-muted-foreground">
                      ⋯ {hiddenRows.toLocaleString()} rows hidden
                    </TableCell>
                  </TableRow>
                )}
                <TableRow className={cn(number % 2 === 0 && 'bg-muted/30')}>
                  <th scope="row" className="px-3 py-1.5 text-right font-mono font-normal text-muted-foreground tabular-nums">
                    {number.toLocaleString()}
                  </th>
                  {columns.map(({ index }, position) => (
                    <Fragment key={index}>
                      {position === columnGap && <TableCell className="bg-muted/60 text-center text-muted-foreground" aria-hidden>⋯</TableCell>}
                      <TableCell title={values[position] || undefined} className="px-3 py-1.5 font-mono">
                        <span className="block max-w-48 truncate">{values[position]}</span>
                      </TableCell>
                    </Fragment>
                  ))}
                </TableRow>
              </Fragment>
            ))}
          </TableBody>
        </Table>
      </ScrollArea>
      <p className="shrink-0 px-0.5 text-xs text-muted-foreground tabular-nums">
        {rowCount.toLocaleString()} rows × {columnCount.toLocaleString()} columns
      </p>
    </div>
  )
}
