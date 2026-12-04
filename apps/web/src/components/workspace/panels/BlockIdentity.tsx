import type { BlockDefinition } from '@/api/types'
import { BlockGlyph } from '@/components/workspace/BlockGlyph'

export function BlockIdentity({ definition, nodeId }: {
  definition: BlockDefinition
  nodeId?: string
}) {
  const Root = nodeId === undefined ? 'span' : 'div'
  const Name = nodeId === undefined ? 'span' : 'h2'

  return (
    <Root className="flex min-w-0 flex-1 items-start gap-2.5">
      <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-muted text-foreground">
        <BlockGlyph blockId={definition.id} size={16} />
      </span>
      <Root className="min-w-0 flex-1">
        <Name className="block text-sm leading-tight font-medium wrap-anywhere">{definition.name}</Name>
        <span className="mt-0.5 flex flex-wrap gap-x-2 text-xs leading-tight wrap-anywhere text-muted-foreground">
          {nodeId !== undefined && <span className="font-mono">{nodeId}</span>}
          <span>{definition.id}{nodeId !== undefined && ` (v${definition.version})`}</span>
        </span>
      </Root>
    </Root>
  )
}
