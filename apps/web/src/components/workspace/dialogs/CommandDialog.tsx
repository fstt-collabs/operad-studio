import { useEffect, useMemo, useRef, useState } from 'react'
import type { ArtifactInfo, BlockDefinition, DataFileInfo, ProjectContext, RunSummary } from '@/api/types'
import { formatName } from '@/lib/format'
import { EmptyState } from '@/components/common/EmptyState'
import { GroupHeading } from '@/components/common/GroupHeading'
import { SearchInput } from '@/components/common/SearchInput'
import { DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { ScrollArea } from '@/components/ui/scroll-area'
import { cn } from '@/lib/utils'

type CommandEntry = {
  id: string
  group: string
  label: string
  detail?: string
  run: () => void
}

export function CommandDialog({ context, blocks, onOpenPipeline, onOpenFile, onOpenArtifact, onOpenRun, onAddBlock, onNewPipeline, onUpload, onSave, onClose }: {
  context: ProjectContext
  blocks: BlockDefinition[]
  onOpenPipeline: (id: string) => void
  onOpenFile: (file: DataFileInfo) => void
  onOpenArtifact: (artifact: ArtifactInfo) => void
  onOpenRun: (run: RunSummary) => void
  onAddBlock: (definition: BlockDefinition) => void
  onNewPipeline: () => void
  onUpload: () => void
  onSave: () => void
  onClose: () => void
}) {
  const [query, setQuery] = useState('')
  const [selection, setSelection] = useState({ query: '', index: 0 })
  const listRef = useRef<HTMLDivElement | null>(null)
  const normalized = query.trim().toLowerCase()
  const entries = useMemo<CommandEntry[]>(() => {
    const all: CommandEntry[] = [
      ...blocks.map((block) => ({
        id: `block-${block.id}`, group: 'Blocks', label: block.name, detail: block.id,
        run: () => onAddBlock(block),
      })),
      ...context.pipelines.map((pipeline) => ({
        id: `pipeline-${pipeline.id}`, group: 'Pipelines', label: formatName(pipeline.name) || 'Untitled pipeline', run: () => onOpenPipeline(pipeline.id),
      })),
      ...context.data_files.map((file) => ({
        id: `file-${file.id}`, group: 'Data files', label: file.name, run: () => onOpenFile(file),
      })),
      ...context.artifacts.filter((artifact) => !artifact.pruned_at).map((artifact) => ({
        id: `artifact-${artifact.id}`, group: 'Artifacts', label: `${artifact.kind} ${artifact.block}`, detail: artifact.id,
        run: () => onOpenArtifact(artifact),
      })),
      ...context.runs.map((run) => ({
        id: `run-${run.id}`, group: 'Runs', label: formatName(run.pipeline) || 'Untitled pipeline', detail: run.status === 'pending' ? 'queued' : run.status, run: () => onOpenRun(run),
      })),
      { id: 'cmd-new', group: 'Commands', label: 'New pipeline', run: onNewPipeline },
      { id: 'cmd-upload', group: 'Commands', label: 'Upload data file', run: onUpload },
      { id: 'cmd-save', group: 'Commands', label: 'Save pipeline', run: onSave },
    ]
    if (!normalized) {
      return [
        ...all.filter((entry) => entry.group === 'Blocks').slice(0, 6),
        ...all.filter((entry) => entry.group !== 'Blocks'),
      ].slice(0, 30)
    }
    return all.filter((entry) => `${entry.label} ${entry.detail ?? ''} ${entry.group}`.toLowerCase().includes(normalized)).slice(0, 30)
  }, [blocks, context, normalized, onAddBlock, onOpenPipeline, onOpenFile, onOpenArtifact, onOpenRun, onNewPipeline, onUpload, onSave])

  const active = selection.query === query ? selection.index : 0
  function move(delta: number) {
    setSelection({ query, index: (active + delta + entries.length) % Math.max(entries.length, 1) })
  }
  useEffect(() => {
    listRef.current?.querySelector<HTMLElement>(`[data-command-index="${active}"]`)?.scrollIntoView({ block: 'nearest' })
  }, [active])

  function choose(entry: CommandEntry | undefined) {
    if (!entry) return
    // Close first: several commands open a dialog of their own, and closing
    // afterwards would overwrite it.
    onClose()
    entry.run()
  }

  const groups = entries.reduce<Map<string, Array<{ entry: CommandEntry; index: number }>>>((map, entry, index) => {
    const list = map.get(entry.group) ?? []
    list.push({ entry, index })
    map.set(entry.group, list)
    return map
  }, new Map())

  return (
    <>
      <DialogHeader>
        <DialogTitle>Command palette</DialogTitle>
        <DialogDescription>Use the arrow keys to move and Enter to run. Add blocks, open resources or run a command.</DialogDescription>
      </DialogHeader>
      <SearchInput
        autoFocus
        value={query}
        onChange={setQuery}
        onKeyDown={(event) => {
          if (event.key === 'ArrowDown') { event.preventDefault(); move(1) }
          if (event.key === 'ArrowUp') { event.preventDefault(); move(-1) }
          if (event.key === 'Enter') { event.preventDefault(); choose(entries[active]) }
        }}
        placeholder="Search…"
        ariaLabel="Search commands"
      />
      <ScrollArea
        className="max-h-[55vh]"
        viewportClassName="min-w-0! px-1.5 py-1"
      >
        <div ref={listRef} className="flex flex-col gap-1">
          {groups.size === 0 && <EmptyState variant="inline" description={`Nothing matches “${query}”.`} />}
          {[...groups].map(([group, items]) => (
            <section key={group}>
              <GroupHeading>{group}</GroupHeading>
              <ul className="flex list-none flex-col gap-0.5">
                {items.map(({ entry, index }) => (
                  <li key={entry.id}>
                    <button
                      type="button"
                      data-command-index={index}
                      className={cn(
                        'flex w-full items-center justify-between gap-2 rounded-md px-2 py-1.5 text-left text-sm hover:bg-muted focus-visible:outline-offset-[-2px]',
                        index === active && 'bg-muted ring-1 ring-border ring-inset',
                      )}
                      onMouseEnter={() => setSelection({ query, index })}
                      onClick={() => choose(entry)}
                    >
                      <span className="min-w-0 truncate" title={entry.label}>{entry.label}</span>
                      {entry.detail && (
                        <small className="max-w-[45%] shrink-0 truncate text-muted-foreground" title={entry.detail}>
                          {entry.detail}
                        </small>
                      )}
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </div>
      </ScrollArea>
    </>
  )
}
