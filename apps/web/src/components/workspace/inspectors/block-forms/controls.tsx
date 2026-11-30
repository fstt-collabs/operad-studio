import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Plus, RotateCcw, Trash2 } from 'lucide-react'
import { toast } from 'sonner'
import { EmptyState } from '@/components/common/EmptyState'
import { Field, FieldContent, FieldDescription, FieldLabel } from '@/components/ui/field'
import { InputGroup, InputGroupButton, InputGroupInput, InputGroupTextarea } from '@/components/ui/input-group'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import type { SchemaValue } from '@/lib/blocks'
import { NONE_VALUE, asArray, asRecord, descriptionText, displayed, parseList, parseUnion, type FieldSpec } from './schema'

export type ControlProps = {
  spec: FieldSpec
  value: unknown
  choices?: Array<{ value: string; label: string }>
  describedBy?: string
  onChange: (value: unknown) => void
}

export function FieldShell({ spec, inline = false, resettable, onReset, children }: {
  spec: FieldSpec
  inline?: boolean
  resettable: boolean
  onReset: () => void
  children: ReactNode
}) {
  const id = `field-${spec.key}`
  const descriptionId = `${id}-description`
  const label = (
    <FieldLabel htmlFor={id} className="text-xs font-medium">
      {spec.label}{spec.required && <span className="text-destructive" aria-hidden> *</span>}
    </FieldLabel>
  )
  const reset = resettable
    ? (
      <InputGroupButton type="button" size="icon-xs" variant="ghost" title="Reset to default" aria-label={`Reset ${spec.label} to default`} onClick={onReset}>
        <RotateCcw />
      </InputGroupButton>
    )
    : null
  const text = descriptionText(spec)
  const description = text
    ? <FieldDescription id={descriptionId} className="text-xs leading-snug">{text}</FieldDescription>
    : null

  if (inline) {
    return (
      <Field orientation="horizontal" className="gap-1.5 text-xs font-normal">
        {children}
        <FieldContent className="gap-px">{label}{description}</FieldContent>
        {reset}
      </Field>
    )
  }
  return (
    <Field className="gap-1 text-xs font-normal">
      <div className="flex min-h-[1.1rem] items-center justify-between gap-1">{label}{reset}</div>
      {children}
      {description}
    </Field>
  )
}

export function BooleanControl({ spec, value, onChange, describedBy }: ControlProps) {
  return (
    <Switch
      id={`field-${spec.key}`}
      size="sm"
      checked={value === true}
      onCheckedChange={(checked) => onChange(checked)}
      aria-describedby={describedBy}
    />
  )
}

export function EnumControl({ spec, value, onChange, describedBy }: ControlProps) {
  const values = spec.enumValues ?? []
  const items = values.map((option, index) => ({ value: String(index), label: String(option) }))
  if (spec.nullable) items.push({ value: NONE_VALUE, label: 'None' })
  const selected = value === null || value === undefined
    ? spec.nullable ? NONE_VALUE : null
    : (() => {
      const index = values.findIndex((option) => option === value)
      return index < 0 ? null : String(index)
    })()
  return (
    <Select
      value={selected}
      onValueChange={(next) => {
        if (next === NONE_VALUE) { onChange(null); return }
        const option = values[Number(next)]
        if (option !== undefined) onChange(option)
      }}
      items={Object.fromEntries(items.map((item) => [item.value, item.label]))}
    >
      <SelectTrigger id={`field-${spec.key}`} className="w-full" aria-describedby={describedBy}>
        <SelectValue placeholder="Choose…" />
      </SelectTrigger>
      <SelectContent>
        {items.map((item) => <SelectItem key={item.value} value={item.value}>{item.label}</SelectItem>)}
      </SelectContent>
    </Select>
  )
}

export function NumberControl({ spec, value, onChange, describedBy }: ControlProps) {
  return (
    <InputGroup>
      <InputGroupInput
        id={`field-${spec.key}`}
        type="number"
        step={spec.step}
        min={spec.min}
        max={spec.max}
        required={spec.required}
        value={displayed(value)}
        aria-describedby={describedBy}
        onChange={(event) => {
          const text = event.target.value
          if (text === '') { onChange(spec.nullable ? null : undefined); return }
          const number = Number(text)
          if (Number.isFinite(number)) onChange(number)
        }}
      />
    </InputGroup>
  )
}

export function TextControl({ spec, value, onChange, describedBy }: ControlProps) {
  return (
    <InputGroup>
      <InputGroupInput
        id={`field-${spec.key}`}
        minLength={spec.minLength}
        pattern={spec.pattern}
        required={spec.required}
        value={displayed(value)}
        aria-describedby={describedBy}
        onChange={(event) => {
          const text = event.target.value
          onChange(text === '' ? (spec.nullable ? null : undefined) : text)
        }}
      />
    </InputGroup>
  )
}

export function UnionControl({ spec, value, onChange, describedBy }: ControlProps) {
  const listId = `field-${spec.key}-options`
  return (
    <>
      <InputGroup>
        <InputGroupInput
          id={`field-${spec.key}`}
          list={spec.choices?.length ? listId : undefined}
          value={displayed(value)}
          aria-describedby={describedBy}
          onChange={(event) => onChange(parseUnion(event.target.value, spec))}
        />
      </InputGroup>
      {spec.choices?.length ? (
        <datalist id={listId}>
          {spec.choices.map((option) => <option key={String(option)} value={String(option)} />)}
        </datalist>
      ) : null}
    </>
  )
}

export function ArrayControl({ spec, value, onChange, describedBy }: ControlProps) {
  const current = asArray(value)
  if (spec.itemsEnum?.length) {
    return (
      <ToggleGroup
        multiple
        variant="outline"
        size="sm"
        className="flex-wrap gap-1"
        value={current.map((item) => String(item))}
        onValueChange={(next) => {
          const chosen = next
            .map((item) => spec.itemsEnum?.find((option) => String(option) === String(item)))
            .filter((option): option is SchemaValue => option !== undefined)
          onChange(chosen)
        }}
        aria-describedby={describedBy}
      >
        {spec.itemsEnum.map((option) => (
          <ToggleGroupItem key={String(option)} value={String(option)} className="text-xs">
            {String(option)}
          </ToggleGroupItem>
        ))}
      </ToggleGroup>
    )
  }
  return (
    <InputGroup>
      <InputGroupTextarea
        id={`field-${spec.key}`}
        rows={2}
        value={current.join(', ')}
        aria-describedby={describedBy}
        onChange={(event) => onChange(parseList(event.target.value, spec.itemsType))}
      />
    </InputGroup>
  )
}

export function ReferenceControl({ spec, value, choices, onChange, describedBy }: ControlProps) {
  const items = [...(choices ?? [])]
  if (value !== null && value !== undefined && !items.some((item) => item.value === String(value))) {
    items.unshift({ value: String(value), label: String(value) })
  }
  items.push({ value: NONE_VALUE, label: 'None' })
  const selected = value === null || value === undefined ? NONE_VALUE : String(value)
  return (
    <Select
      value={selected}
      onValueChange={(next) => onChange(next === NONE_VALUE ? undefined : next)}
      items={Object.fromEntries(items.map((item) => [item.value, item.label]))}
    >
      <SelectTrigger id={`field-${spec.key}`} className="w-full" aria-describedby={describedBy}>
        <SelectValue placeholder={spec.kind === 'file' ? 'Choose a file…' : 'Choose an artifact…'} />
      </SelectTrigger>
      <SelectContent>
        {items.map((item) => <SelectItem key={item.value} value={item.value}>{item.label}</SelectItem>)}
      </SelectContent>
    </Select>
  )
}

export function ObjectControl({ spec, value, onChange, describedBy }: ControlProps) {
  return spec.additionalProperties
    ? <MappingControl spec={spec} value={value} onChange={onChange} describedBy={describedBy} />
    : <JsonControl value={value} onChange={onChange} describedBy={describedBy} />
}

function MappingControl({ spec, value, onChange }: ControlProps) {
  const entries = Object.entries(asRecord(value))
  const types = spec.additionalProperties?.enum ?? []
  const firstType = types[0]
  function commit(next: Array<[string, unknown]>) {
    onChange(Object.fromEntries(next))
  }
  return (
    <div className="flex flex-col gap-1.5">
      {entries.map(([key, entry], index) => (
        <div key={index} className="grid grid-cols-[minmax(0,1fr)_auto_auto] items-center gap-1">
          <InputGroup>
            <InputGroupInput
              aria-label={`${spec.label} name ${index + 1}`}
              value={key}
              onChange={(event) => {
                const next = entries.map((item) => [...item] as [string, unknown])
                if (next[index]) next[index][0] = event.target.value
                commit(next)
              }}
            />
          </InputGroup>
          {types.length > 0 && firstType !== undefined ? (
            <Select
              value={(() => {
                const selected = types.findIndex((type) => type === entry)
                return selected < 0 ? null : String(selected)
              })()}
              onValueChange={(next) => {
                const chosen = types[Number(next)]
                const updated = entries.map((item) => [...item] as [string, unknown])
                if (updated[index] && chosen !== undefined) updated[index][1] = chosen
                commit(updated)
              }}
              items={Object.fromEntries(types.map((type, typeIndex) => [String(typeIndex), String(type)]))}
            >
              <SelectTrigger size="sm" aria-label={`${spec.label} type ${index + 1}`} className="w-28">
                <SelectValue placeholder="Type" />
              </SelectTrigger>
              <SelectContent>
                {types.map((type, typeIndex) => (
                  <SelectItem key={String(type)} value={String(typeIndex)}>{String(type)}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          ) : (
            <InputGroup>
              <InputGroupInput
                aria-label={`${spec.label} value ${index + 1}`}
                value={displayed(entry)}
                onChange={(event) => {
                  const updated = entries.map((item) => [...item] as [string, unknown])
                  if (updated[index]) updated[index][1] = event.target.value
                  commit(updated)
                }}
              />
            </InputGroup>
          )}
          <InputGroupButton
            type="button"
            size="icon-xs"
            variant="ghost"
            aria-label={`Remove ${key || `entry ${index + 1}`}`}
            onClick={() => commit(entries.filter((_, position) => position !== index))}
          >
            <Trash2 />
          </InputGroupButton>
        </div>
      ))}
      <InputGroupButton type="button" size="xs" variant="outline" className="w-fit" onClick={() => commit([...entries, ['', firstType ?? '']])}>
        <Plus aria-hidden className="icon-align" />Add
      </InputGroupButton>
    </div>
  )
}

function JsonControl({ value, onChange, describedBy }: { value: unknown; onChange: (value: unknown) => void; describedBy?: string }) {
  const [text, setText] = useState(() => JSON.stringify(value ?? {}, null, 2))
  const [invalid, setInvalid] = useState(false)
  const committed = useRef<unknown>(value)
  useEffect(() => {
    if (value === committed.current) return
    committed.current = value
    setText(JSON.stringify(value ?? {}, null, 2))
    setInvalid(false)
  }, [value])

  function commit(next: string) {
    setText(next)
    try {
      const parsed: unknown = JSON.parse(next)
      if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
        committed.current = parsed
        setInvalid(false)
        onChange(parsed)
      } else {
        setInvalid(true)
        toast.error('Enter a valid JSON object.', { id: 'config-json' })
      }
    } catch {
      setInvalid(true)
      toast.error('Enter a valid JSON object.', { id: 'config-json' })
    }
  }

  return (
    <InputGroup>
      <InputGroupTextarea className="font-mono text-xs" rows={3} value={text} aria-invalid={invalid} aria-describedby={describedBy} onChange={(event) => commit(event.target.value)} />
    </InputGroup>
  )
}

export function NoValueControl({ children }: { children: ReactNode }) {
  return <EmptyState variant="inline" align="start" className="py-0" description={children} />
}
