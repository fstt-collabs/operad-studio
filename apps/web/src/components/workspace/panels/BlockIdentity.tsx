import type { BlockDefinition } from '@/api/types'
import { BlockGlyph } from '@/components/workspace/BlockGlyph'

export function BlockIdentity({ definition, nodeId }: {
  definition: BlockDefinition
  nodeId?: string
}) {
  const Root = nodeId === undefined ? 'span' : 'div'
  const Name = nodeId === undefined ? 'span' : 'h2'

  return (
    <Root className="flex min-w-0 flex-1 items-center gap-2.5">
      <span className="grid size-8 shrink-0 place-items-center rounded-md bg-muted text-foreground">
        <BlockGlyph blockId={definition.id} size={16} />
      </span>
      <Root className="min-w-0 flex-1">
        <Name className="block text-sm leading-5 font-semibold tracking-tight wrap-anywhere">{definition.name}</Name>
        <span className="mt-1 flex min-w-0 flex-wrap items-center gap-x-1.5 gap-y-1 text-[11px] leading-4 text-muted-foreground">
          {nodeId !== undefined && (
            <>
              <span className="max-w-full rounded bg-muted px-1.5 py-0.5 font-mono leading-none text-foreground/80 wrap-anywhere">{nodeId}</span>
              <span aria-hidden className="text-border">·</span>
            </>
          )}
          <span className="font-mono wrap-anywhere">{definition.id}</span>
          {nodeId !== undefined && <span className="text-muted-foreground/75">v{definition.version}</span>}
        </span>
      </Root>
    </Root>
  )
}
