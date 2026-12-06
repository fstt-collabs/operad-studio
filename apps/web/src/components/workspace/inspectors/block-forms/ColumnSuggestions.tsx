import { Combobox } from '@base-ui/react/combobox'
import { Check, ChevronsUpDown, X } from 'lucide-react'
import { useRef } from 'react'
import { Button } from '@/components/ui/button'
import { InputGroup, InputGroupAddon, InputGroupButton, InputGroupInput } from '@/components/ui/input-group'
import type { ColumnSchema } from '@/lib/columns'

type Props = {
  id: string
  label: string
  required: boolean
  describedBy?: string
  schema: ColumnSchema
  value: unknown
  multiple: boolean
  onClear?: () => void
  onChange: (value: string | string[]) => void
}

export function ColumnSuggestions({ id, label, required, describedBy, schema, value, multiple, onClear, onChange }: Props) {
  const anchor = useRef<HTMLDivElement>(null)
  const values = Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : []
  const selected = multiple ? values : typeof value === 'string' && value !== '' ? value : null
  const unavailable = typeof selected === 'string' && !schema.columns.includes(selected)

  return (
    <Combobox.Root<string, boolean>
      multiple={multiple}
      items={schema.columns}
      value={selected}
      onValueChange={(next) => {
        if (next !== null) onChange(next)
        else onClear?.()
      }}
    >
      <InputGroup ref={anchor}>
        <Combobox.Input
          id={id}
          aria-label={label}
          aria-required={required}
          aria-describedby={unavailable ? [describedBy, `${id}-unavailable`].filter(Boolean).join(' ') : describedBy}
          placeholder={multiple ? 'Search columns…' : 'Search for a column…'}
          render={<InputGroupInput />}
        />
        <InputGroupAddon align="inline-end">
          {!multiple && onClear && (
            <Combobox.Clear aria-label={`Clear ${label}`} render={<InputGroupButton variant="ghost" size="icon-xs" />}>
              <X aria-hidden />
            </Combobox.Clear>
          )}
          <Combobox.Trigger aria-label={`Browse columns for ${label}`} render={<InputGroupButton variant="ghost" size="icon-xs" />}>
            <ChevronsUpDown aria-hidden />
          </Combobox.Trigger>
        </InputGroupAddon>
      </InputGroup>
      {unavailable && <p id={`${id}-unavailable`} className="mt-1 text-xs text-muted-foreground">Column unavailable</p>}
      {multiple && values.length > 0 && (
        <ul aria-label={`Selected columns for ${label}`} className="mt-1 flex flex-wrap gap-1">
          {values.map((column, index) => (
            <li key={`${index}:${column}`} className="min-w-0 max-w-full">
              <Button
                variant="secondary"
                size="xs"
                className="h-auto max-w-full whitespace-normal"
                aria-label={`Remove ${column}`}
                onClick={() => onChange(values.filter((_, itemIndex) => itemIndex !== index))}
              >
                <span className="min-w-0 wrap-anywhere">
                  {column}{!schema.columns.includes(column) && ' (unavailable)'}
                </span>
                <X aria-hidden className="shrink-0" />
              </Button>
            </li>
          ))}
        </ul>
      )}
      <Combobox.Portal>
        <Combobox.Positioner anchor={anchor} align="start" sideOffset={6} className="isolate z-50">
          <Combobox.Popup data-slot="combobox-content" className="flex max-h-(--available-height) w-(--anchor-width) flex-col overflow-hidden rounded-md bg-popover text-sm text-popover-foreground shadow-md ring-1 ring-foreground/10">
            <div className="border-b px-2.5 py-1.5 text-xs text-muted-foreground wrap-anywhere">
              From {schema.sources.join(', ')}
            </div>
            <Combobox.Empty className="px-2 py-3 text-center text-xs text-muted-foreground empty:hidden">
              {schema.columns.length ? 'No matching columns.' : 'No columns available.'}
            </Combobox.Empty>
            <Combobox.List className="max-h-48 overflow-y-auto overscroll-contain p-1 empty:hidden">
              {(column: string) => (
                <Combobox.Item
                  key={column}
                  value={column}
                  className="flex min-h-7 items-center justify-between gap-2 rounded-sm px-2 py-1 outline-none select-none data-highlighted:bg-accent data-highlighted:text-accent-foreground data-selected:font-medium"
                >
                  <span className="min-w-0 wrap-anywhere">{column}</span>
                  <Combobox.ItemIndicator className="shrink-0">
                    <Check className="size-4" aria-hidden />
                  </Combobox.ItemIndicator>
                </Combobox.Item>
              )}
            </Combobox.List>
          </Combobox.Popup>
        </Combobox.Positioner>
      </Combobox.Portal>
    </Combobox.Root>
  )
}
