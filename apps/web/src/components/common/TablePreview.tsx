import { ScrollArea } from '@/components/ui/scroll-area'
import { TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import type { ParsedTable } from '@/lib/table'
import { cn } from '@/lib/utils'

const MAX_ROWS = 100
const MAX_COLUMNS = 30
const TITLE_LIMIT = 300

type TablePreviewProps = {
  table: ParsedTable
  sourceTruncated: boolean
  className?: string
}

/** Renders delimited (CSV/TSV) content as a grid, truncated on both axes. */
export function TablePreview({ table, sourceTruncated, className }: TablePreviewProps) {
  const columns = table.columns.slice(0, MAX_COLUMNS)
  const rows = table.rows.slice(0, MAX_ROWS)
  const hiddenRows = table.rows.length - rows.length
  const hiddenColumns = table.columns.length - columns.length

  // Keep wide tables from expanding the surrounding preview pane.
  return (
    <div className={cn('flex min-h-0 flex-col gap-1 [contain:inline-size]', className)}>
      <ScrollArea className="min-h-0 rounded-lg border border-border bg-card">
        <table className="w-full caption-bottom text-xs">
          <TableHeader className="[&_tr]:border-b-0">
            <TableRow className="hover:bg-transparent">
              <TableHead className="sticky top-0 z-10 h-7 w-10 border-b border-border bg-card px-2 py-1 text-right font-mono text-[.65rem] font-normal text-muted-foreground">
                #
              </TableHead>
              {columns.map((column, index) => (
                <TableHead
                  key={index}
                  title={column || `Column ${index + 1}`}
                  className={cn(
                    'sticky top-0 z-10 h-7 border-b border-border bg-card px-2 py-1 font-medium',
                    table.numericColumns[index] && 'text-right',
                  )}
                >
                  <span className="block max-w-[14rem] truncate">
                    {column || <span className="font-normal text-muted-foreground/60">Column {index + 1}</span>}
                  </span>
                </TableHead>
              ))}
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.length === 0 ? (
              <TableRow className="hover:bg-transparent">
                <TableCell colSpan={columns.length + 1} className="px-2 py-3 text-center text-muted-foreground">
                  No rows
                </TableCell>
              </TableRow>
            ) : (
              rows.map((row, rowIndex) => (
                <TableRow key={rowIndex} className="even:bg-muted/30">
                  <TableCell className="w-10 px-2 py-1 text-right font-mono text-[.65rem] text-muted-foreground tabular-nums">
                    {rowIndex + 1}
                  </TableCell>
                  {columns.map((_, columnIndex) => {
                    const value = row[columnIndex] ?? ''
                    return (
                      <TableCell
                        key={columnIndex}
                        title={value.length > TITLE_LIMIT ? `${value.slice(0, TITLE_LIMIT)}…` : value || undefined}
                        className={cn(
                          'px-2 py-1 font-mono',
                          table.numericColumns[columnIndex] && 'text-right tabular-nums',
                        )}
                      >
                        <span className="block max-w-[14rem] truncate">{value}</span>
                      </TableCell>
                    )
                  })}
                </TableRow>
              ))
            )}
          </TableBody>
        </table>
      </ScrollArea>
      <TableMeta
        rowCount={table.rows.length}
        columnCount={table.columns.length}
        hiddenRows={hiddenRows}
        hiddenColumns={hiddenColumns}
        sourceTruncated={sourceTruncated}
      />
    </div>
  )
}

function TableMeta({ rowCount, columnCount, hiddenRows, hiddenColumns, sourceTruncated }: {
  rowCount: number
  columnCount: number
  hiddenRows: number
  hiddenColumns: number
  sourceTruncated: boolean
}) {
  const size = `${rowCount.toLocaleString()}${sourceTruncated ? '+' : ''} rows × ${columnCount.toLocaleString()} columns`
  return (
    <div className="flex shrink-0 flex-wrap items-center gap-x-2 px-0.5 text-[.7rem] text-muted-foreground">
      <span className="tabular-nums">{size}</span>
      {hiddenRows > 0 && <span>· showing first {MAX_ROWS} rows</span>}
      {hiddenColumns > 0 && <span>· first {MAX_COLUMNS} of {columnCount.toLocaleString()} columns</span>}
      {sourceTruncated && <span>· preview limited to first 64 KB</span>}
    </div>
  )
}
