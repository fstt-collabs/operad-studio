import { Handle, Position, type NodeProps } from '@xyflow/react'
import { CircleCheck, TriangleAlert } from 'lucide-react'
import { StatusBadge } from '@/components/common/StatusBadge'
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
        selected && 'border-primary/60 hover:border-primary/60',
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
          <PortColumn ports={definition.inputs} side="input" focusedPort={focusedPort} />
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

function PortColumn({ ports, side, focusedPort }: {
  ports: CanvasNode['data']['definition']['inputs'] | CanvasNode['data']['definition']['outputs']
  side: 'input' | 'output'
  focusedPort: CanvasNode['data']['focusedPort']
}) {
  const input = side === 'input'
  return (
    <div className="min-w-0">
      {ports.map((port) => {
        const focused = focusedPort?.side === side && focusedPort.port === port.name
        const type = formatType(port.data_type)
        return (
          <div
            key={port.name}
            className={cn('relative flex h-7 flex-col justify-center px-3', !input && 'text-right')}
            title={`${port.name} (${type})`}
          >
            <Handle
              type={input ? 'target' : 'source'}
              position={input ? Position.Left : Position.Right}
              id={`${input ? 'in' : 'out'}:${port.name}`}
              className={focused ? 'is-focused' : undefined}
            />
            <span className={cn('truncate text-xs leading-4 font-medium', focused && 'text-destructive')}>
              {port.name}
            </span>
            <span className="truncate text-[11px] leading-3 text-muted-foreground">{type}</span>
          </div>
        )
      })}
    </div>
  )
}
