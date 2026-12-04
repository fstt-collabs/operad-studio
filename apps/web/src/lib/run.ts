import type { RunEvent, RunStatus } from '../api/types'
import { formatName } from './format'

export function isActiveStatus(status: RunStatus): boolean {
  return status === 'pending' || status === 'running'
}

export function runStatusVariant(status: RunStatus): 'default' | 'secondary' | 'destructive' | 'outline' {
  if (status === 'succeeded') return 'default'
  if (status === 'failed' || status === 'cancelled') return 'destructive'
  if (isActiveStatus(status)) return 'secondary'
  return 'outline'
}

export function describeEvent(event: RunEvent): string {
  switch (event.kind) {
    case 'run_started': return `${formatName(event.pipeline)} ${event.blocks.length} blocks`
    case 'block_started': return event.block
    case 'block_succeeded': return `${event.block} ${Object.keys(event.outputs).join(', ') || 'no outputs'}`
    case 'block_failed': return `${event.block} ${event.error}`
    case 'block_skipped': return `${event.block} ${event.reason}`
    case 'run_finished': return event.status
    case 'log': return `${event.block ? `${event.block}: ` : ''}${event.message}`
  }
}
