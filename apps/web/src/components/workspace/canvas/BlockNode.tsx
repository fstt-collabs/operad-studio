import { Handle, Position, type NodeProps } from '@xyflow/react'
import { ArrowLeft, ArrowRight, CircleCheck, TriangleAlert } from 'lucide-react'
import { StatusBadge } from '@/components/common/StatusBadge'
import { BlockGlyph } from '@/components/workspace/BlockGlyph'
import { formatType } from '@/lib/blocks'
import type { CanvasNode } from '@/lib/graph'
import { cn } from '@/lib/utils'

export function BlockNode({ id, data, selected }: NodeProps<CanvasNode>) {
  const status = data.runStatus
  const running = status === 'running' || status === 'pending'
  const state = status === 'succeeded' ? 'ok' : status === 'failed' || status === 'cancelled' ? 'bad' : null
  return (
    <div
      className={cn(
        'relative min-w-56 overflow-hidden rounded-xl border border-border bg-card transition-colors duration-150 hover:border-primary/45',
        selected && 'outline outline-2 outline-offset-2 outline-ring',
        data.hasIssue && 'border-destructive',
        status === 'running' && 'border-primary',
        status === 'succeeded' && 'border-success/60',
        (status === 'failed' || status === 'cancelled') && 'border-destructive/70',
      )}
    >
      {data.definition.inputs.map((port, index) => (
        <Handle
          key={`in-${port.name}`}
          type="target"
          position={Position.Left}
          id={`in:${port.name}`}
          className={portFocusClass(data, port.name, 'input')}
          style={{ top: `${((index + 1) / (data.definition.inputs.length + 1)) * 100}%` }}
        />
      ))}
      {data.definition.outputs.map((port, index) => (
        <Handle
          key={`out-${port.name}`}
          type="source"
          position={Position.Right}
          id={`out:${port.name}`}
          className={portFocusClass(data, port.name, 'output')}
          style={{ top: `${((index + 1) / (data.definition.outputs.length + 1)) * 100}%` }}
        />
      ))}
      <div className="flex items-center gap-1.5 border-b border-border px-2 py-1.5">
        <span
          className={cn(
            'grid size-7 shrink-0 place-items-center rounded-md bg-muted text-muted-foreground',
            selected && 'bg-primary text-primary-foreground',
          )}
        >
          <BlockGlyph blockId={data.definition.id} />
        </span>
        <div className="flex min-w-0 flex-1 flex-col gap-0.5">
          <strong className="text-sm font-semibold">{data.definition.name}</strong>
          <small className="text-xs break-words text-muted-foreground">{id} {data.definition.id}</small>
        </div>
        {running ? (
          <span className="size-2 shrink-0 rounded-full bg-primary" aria-label="running" />
        ) : state ? (
          <span className={cn('grid shrink-0 place-items-center', state === 'ok' ? 'text-success' : 'text-destructive')}>
            {state === 'ok' ? <CircleCheck aria-hidden size={14} /> : <TriangleAlert aria-hidden size={14} />}
          </span>
        ) : null}
      </div>
      <div className="flex justify-between gap-2.5 px-2.5 py-1.5 text-xs text-muted-foreground">
        <div>
          {data.definition.inputs.map((port) => (
            <p key={port.name} className="flex items-center gap-1 whitespace-nowrap">
              <ArrowLeft aria-hidden size={11} />
              {port.name} <span className="opacity-75">{formatType(port.data_type)}</span>
            </p>
          ))}
        </div>
        <div>
          {data.definition.outputs.map((port) => (
            <p key={port.name} className="flex items-center gap-1 whitespace-nowrap">
              {port.name} <ArrowRight aria-hidden size={11} />
              <span className="opacity-75">{formatType(port.data_type)}</span>
            </p>
          ))}
        </div>
      </div>
      {status && status !== 'succeeded' && status !== 'running' && (
        <div className="mx-2.5 mt-1 mb-1 flex items-center gap-1.5">
          {status === 'skipped' ? (
            <span className="text-xs text-muted-foreground">skipped</span>
          ) : (
            <StatusBadge status={status} />
          )}
        </div>
      )}
      {data.runError && <p className="px-2.5 pb-2 text-xs break-words text-destructive">{data.runError}</p>}
    </div>
  )
}

function portFocusClass(data: CanvasNode['data'], port: string, side: 'input' | 'output'): string {
  return data.focusedPort?.port === port && data.focusedPort.side === side ? 'is-focused' : ''
}
