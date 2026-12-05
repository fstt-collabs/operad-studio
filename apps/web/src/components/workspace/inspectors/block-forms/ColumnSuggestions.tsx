import { useState } from 'react'
import { Check, ListFilter } from 'lucide-react'
import { SearchInput } from '@/components/common/SearchInput'
import { Button } from '@/components/ui/button'
import { Popover, PopoverContent, PopoverDescription, PopoverTitle, PopoverTrigger } from '@/components/ui/popover'
import { ScrollArea } from '@/components/ui/scroll-area'
import type { ColumnSchema } from '@/lib/columns'

type Props = {
  label: string
  schema: ColumnSchema
  value: unknown
  multiple: boolean
  onChange: (value: string | string[]) => void
}

export function ColumnSuggestions({ label, schema, value, multiple, onChange }: Props) {
  const [open, setOpen] = useState(false)
  const [search, setSearch] = useState('')
  const values = Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : []
  const query = search.trim().toLowerCase()
  const matches = schema.columns.filter((column) => column.toLowerCase().includes(query))

  function choose(column: string) {
    if (multiple) {
      onChange(values.includes(column) ? values.filter((value) => value !== column) : [...values, column])
    } else {
      onChange(column)
      setOpen(false)
    }
  }

  return (
    <Popover open={open} onOpenChange={(next) => { setOpen(next); if (next) setSearch('') }}>
      <PopoverTrigger render={<Button variant="outline" size="icon-sm" aria-label={`Suggest columns for ${label}`} title="Suggest columns" />}>
        <ListFilter aria-hidden />
      </PopoverTrigger>
      <PopoverContent align="end" className="gap-2 p-2.5">
        <div className="min-w-0">
          <PopoverTitle>{label}</PopoverTitle>
          <PopoverDescription className="wrap-anywhere">{schema.sources.join(', ')}</PopoverDescription>
        </div>
        <SearchInput autoFocus value={search} onChange={setSearch} ariaLabel="Filter columns" placeholder="Filter columns" />
        {matches.length > 0 ? (
          <ScrollArea className="max-h-44">
            <ul className="list-none">
              {matches.map((column) => {
                const selected = multiple ? values.includes(column) : value === column
                return (
                  <li key={column}>
                    <Button
                      className="h-auto w-full justify-between gap-2 px-2 py-1 text-left whitespace-normal wrap-anywhere"
                      variant="ghost"
                      size="sm"
                      aria-pressed={multiple ? selected : undefined}
                      onClick={() => choose(column)}
                    >
                      {column}{selected && <Check aria-hidden />}
                    </Button>
                  </li>
                )
              })}
            </ul>
          </ScrollArea>
        ) : <p className="px-2 text-xs text-muted-foreground">No matching columns.</p>}
      </PopoverContent>
    </Popover>
  )
}
