import { Handle, Position, type NodeProps } from '@xyflow/react'
import { ArrowDown, ArrowUp, ChevronDown, CircleCheck, GitMerge, TriangleAlert, X } from 'lucide-react'
import { useRef } from 'react'
import type { PortDefinition } from '@/api/types'
import { StatusBadge } from '@/components/common/StatusBadge'
import { Button } from '@/components/ui/button'
import { Item, ItemActions } from '@/components/ui/item'
import { Popover, PopoverContent, PopoverDescription, PopoverHeader, PopoverTitle, PopoverTrigger } from '@/components/ui/popover'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { BlockGlyph } from '@/components/workspace/BlockGlyph'
import { formatType } from '@/lib/blocks'
import type { CanvasNode } from '@/lib/graph'
import { cn } from '@/lib/utils'

export function BlockNode({ id, data, selected }: NodeProps<CanvasNode>) {
  const { definition, runStatus, hasIssue, focusedPort } = data
  const hasPorts = definition.inputs.length > 0 || definition.outputs.length > 0

  return (
    <div
      className={cn(
        'w-56 rounded-xl border border-border bg-card shadow-sm transition-colors duration-150 hover:border-foreground/30',
        selected && 'border-primary ring-1 ring-primary/40 hover:border-primary',
      )}
    >
      <div className="flex h-13 items-center gap-2.5 px-3">
        <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-muted text-foreground">
          <BlockGlyph blockId={definition.id} />
        </span>
        <div className="min-w-0 flex-1">
          <strong className="block truncate text-sm leading-5 font-semibold" title={definition.name}>{definition.name}</strong>
          <small className="block truncate text-xs leading-4 text-muted-foreground" title={definition.id}>{definition.id}</small>
        </div>
      </div>
      {hasPorts && (
        <div className="grid grid-cols-2 gap-1 border-t border-border py-1">
          <PortColumn ports={definition.inputs} side="input" focusedPort={focusedPort} inputGroups={data.inputGroups} />
          <PortColumn ports={definition.outputs} side="output" focusedPort={focusedPort} />
        </div>
      )}
      <div className="flex h-7 items-center gap-2 rounded-b-[inherit] border-t border-border bg-muted/40 px-3">
        <span className="min-w-0 flex-1 truncate text-xs text-muted-foreground" title={id}>{id}</span>
        {hasIssue && (
          <span className="shrink-0 text-destructive" title="Validation issue">
            <TriangleAlert aria-hidden size={14} />
            <span className="sr-only">Validation issue</span>
          </span>
        )}
        {runStatus === 'succeeded' ? (
          <span className="shrink-0 text-success" title="Run succeeded">
            <CircleCheck aria-hidden size={15} />
            <span className="sr-only">Run succeeded</span>
          </span>
        ) : runStatus && <StatusBadge status={runStatus} className="shrink-0" />}
      </div>
    </div>
  )
}

function PortColumn({ ports, side, focusedPort, inputGroups }: {
  ports: CanvasNode['data']['definition']['inputs'] | CanvasNode['data']['definition']['outputs']
  side: 'input' | 'output'
  focusedPort: CanvasNode['data']['focusedPort']
  inputGroups?: CanvasNode['data']['inputGroups']
}) {
  const input = side === 'input'
  return (
    <div className="min-w-0">
      {ports.map((port) => {
        const focused = focusedPort?.side === side && focusedPort.port === port.name
        const type = [port.data_type, ...(port.alternative_types ?? [])].map(formatType).join(' or ')
        return (
          <div
            key={port.name}
            className={cn('relative flex h-7 flex-col justify-center px-3', !input && 'text-right')}
            title={port.repeatable ? undefined : `${port.name} (${type})${input && !port.required ? ' · Optional' : ''}`}
          >
            <Handle
              type={input ? 'target' : 'source'}
              position={input ? Position.Left : Position.Right}
              id={`${input ? 'in' : 'out'}:${port.name}`}
              className={cn(port.repeatable && 'is-repeatable', focused && 'is-focused')}
            />
            {port.repeatable && inputGroups ? (
              <InputGroup port={port} type={type} inputGroups={inputGroups} focused={focused} />
            ) : (
              <div className={cn('flex items-baseline gap-1', !input && 'justify-end')}>
                <span className={cn('truncate text-xs leading-4 font-medium', focused && 'text-destructive')}>
                  {port.name}
                </span>
                {input && !port.required && <span className="shrink-0 text-[10px] text-muted-foreground">optional</span>}
              </div>
            )}
            <span className="truncate text-[11px] leading-3 text-muted-foreground">{type}</span>
          </div>
        )
      })}
    </div>
  )
}

function InputGroup({ port, type, inputGroups, focused }: {
  port: PortDefinition
  type: string
  inputGroups: NonNullable<CanvasNode['data']['inputGroups']>
  focused: boolean
}) {
  const { name, required } = port
  const slots = inputGroups.edges.filter((edge) => edge.targetHandle === `in:${name}`)
  const count = `${slots.length} ${slots.length === 1 ? 'connection' : 'connections'}`
  const trigger = useRef<HTMLButtonElement>(null)
  const removeButtons = useRef(new Map<string, HTMLButtonElement>())
  return (
    <Popover onOpenChange={(open) => { if (!open) inputGroups.highlightSlot(null) }}>
      <PopoverTrigger
        ref={trigger}
        className={cn(
          'nodrag nopan -mx-1 grid h-4 min-w-0 grid-cols-[minmax(0,1fr)_auto_auto] items-center gap-1 rounded-[3px] px-1 text-left text-xs leading-none font-medium hover:bg-primary/15 focus-visible:outline-1 focus-visible:outline-ring data-popup-open:bg-primary/15',
          focused && 'text-destructive',
        )}
        aria-label={`${name}: ${count}`}
        onClick={(event) => event.stopPropagation()}
      >
        <span className="truncate">{name}</span>
        <span className="grid h-3 min-w-3 place-items-center rounded-[2px] bg-primary/10 px-0.5 text-[10px] leading-none font-semibold tabular-nums text-primary">{slots.length}</span>
        <ChevronDown aria-hidden className="size-3 text-muted-foreground" />
      </PopoverTrigger>
      <PopoverContent
        align="start"
        side="right"
        sideOffset={12}
        initialFocus={(interaction) => interaction === 'keyboard'}
        className="nodrag nopan nowheel w-76 max-w-[calc(100vw-1rem)] gap-0 p-0"
        onClick={(event) => event.stopPropagation()}
      >
        <PopoverHeader className="min-w-0 flex-row items-center gap-2 px-3 py-2.5">
          <span className="grid size-8 shrink-0 place-items-center rounded-md bg-primary/10 text-primary">
            <GitMerge aria-hidden size={15} />
          </span>
          <div className="min-w-0 flex-1">
            <PopoverTitle className="truncate text-sm" title={name}>{name}</PopoverTitle>
            <PopoverDescription className="truncate text-xs" title={type}>
              {type} · {required ? 'At least one' : 'Optional'}
            </PopoverDescription>
          </div>
          <span className="shrink-0 rounded-full bg-muted px-2 py-0.5 text-xs tabular-nums text-muted-foreground">{count}</span>
        </PopoverHeader>
        {slots.length === 0 ? (
          <div className="mx-3 mb-3 rounded-md border border-dashed border-border bg-muted/30 px-2.5 py-2 text-xs text-muted-foreground">
            Drag an output to the group handle on the left edge of the block.
          </div>
        ) : (
          <ol aria-label="Connection order" className="flex max-h-[min(14rem,45vh)] flex-col gap-0.5 overflow-y-auto overscroll-contain border-y border-border p-1.5">
            {slots.map((edge, index) => {
              const source = `${edge.source}.${edge.sourceHandle?.replace(/^out:/, '') ?? ''}`
              const previous = slots[index - 1]
              const next = slots[index + 1]
              return (
                <Item
                  key={edge.id}
                  render={<li />}
                  size="xs"
                  className="shrink-0 flex-nowrap gap-2 px-1.5 py-0.5 hover:bg-muted/70 focus-within:bg-muted/70"
                  onPointerEnter={() => inputGroups.highlightSlot(edge.id)}
                  onPointerLeave={() => inputGroups.highlightSlot(null)}
                  onFocus={() => inputGroups.highlightSlot(edge.id)}
                  onBlur={(event) => {
                    if (!event.currentTarget.contains(event.relatedTarget)) inputGroups.highlightSlot(null)
                  }}
                >
                  <span className="min-w-5 shrink-0 rounded-sm bg-muted px-0.5 text-center text-[11px] leading-5 tabular-nums text-muted-foreground">{index + 1}</span>
                  <span className="min-w-0 flex-1 truncate font-mono text-xs" title={source}>{source}</span>
                  <ItemActions className="gap-0.5">
                    <SlotAction label="Move up" aria-label={`Move slot ${index + 1} up`} disabled={!previous} onClick={() => previous && inputGroups.moveSlot(edge.id, previous.id)}>
                      <ArrowUp />
                    </SlotAction>
                    <SlotAction label="Move down" aria-label={`Move slot ${index + 1} down`} disabled={!next} onClick={() => next && inputGroups.moveSlot(edge.id, next.id)}>
                      <ArrowDown />
                    </SlotAction>
                    <SlotAction
                      ref={(button) => {
                        if (button) removeButtons.current.set(edge.id, button)
                        else removeButtons.current.delete(edge.id)
                      }}
                      className="hover:bg-destructive/10 hover:text-destructive dark:hover:bg-destructive/20"
                      label="Remove connection"
                      aria-label={`Remove slot ${index + 1}`}
                      onClick={(event) => {
                        inputGroups.highlightSlot(null)
                        if (event.detail === 0) {
                          const neighbor = next ?? previous
                          const button = neighbor ? removeButtons.current.get(neighbor.id) : trigger.current
                          button?.focus({ preventScroll: true })
                        }
                        inputGroups.removeSlot(edge.id)
                      }}
                    >
                      <X />
                    </SlotAction>
                  </ItemActions>
                </Item>
              )
            })}
          </ol>
        )}
        {slots.length > 0 && (
          <p className="px-3 py-2 text-xs text-muted-foreground">
            {slots.length > 1 ? 'Values are passed in the order shown.' : 'Drag another output to the handle to add a connection.'}
          </p>
        )}
      </PopoverContent>
    </Popover>
  )
}

function SlotAction({ label, children, className, ...props }: React.ComponentProps<typeof Button> & { label: string }) {
  const button = (
    <Button variant="ghost" size="icon-xs" className={cn('hover:bg-background hover:shadow-xs dark:hover:bg-background', className)} {...props}>
      {children}
    </Button>
  )
  return (
    <Tooltip>
      <TooltipTrigger render={button} />
      <TooltipContent>{label}</TooltipContent>
    </Tooltip>
  )
}
