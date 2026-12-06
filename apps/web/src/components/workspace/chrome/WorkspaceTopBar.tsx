import { useEffect, useRef, useState } from 'react'
import { ChevronRight, Copy, FileInput, FileOutput, Play, Save, Settings2, Square, Trash2 } from 'lucide-react'
import { Spinner } from '@/components/common/Spinner'
import { RowActions } from '@/components/common/RowActions'
import { Button } from '@/components/ui/button'
import { DropdownMenuItem, DropdownMenuSeparator } from '@/components/ui/dropdown-menu'
import { Input } from '@/components/ui/input'
import { formatName, formatProjectName } from '@/lib/format'
import { cn } from '@/lib/utils'

export type OverflowAction = 'import' | 'duplicate' | 'export' | 'delete' | 'settings'

export function WorkspaceTopBar({ projectName, pipelineName, hasPipeline, saving, starting, startingAction, dirty, running, cancelling, onNameChange, onSave, onRun, onRunDraft, onCancel, onOverflow }: {
  projectName: string
  pipelineName: string
  hasPipeline: boolean
  saving: boolean
  starting: boolean
  startingAction: 'saved' | 'draft' | null
  dirty: boolean
  running: boolean
  cancelling: boolean
  onNameChange: (value: string) => void
  onSave: () => void
  onRun: () => void
  onRunDraft: () => void
  onCancel: () => void
  onOverflow: (action: OverflowAction) => void
}) {
  const [draft, setDraft] = useState(pipelineName)
  const [original, setOriginal] = useState(pipelineName)
  const [editing, setEditing] = useState(false)
  const previousName = useRef(pipelineName)

  useEffect(() => {
    // The pipeline detail can arrive after this bar mounts with a placeholder name.
    if (draft === previousName.current) {
      setDraft(pipelineName)
      setOriginal(pipelineName)
    }
    previousName.current = pipelineName
  }, [pipelineName, draft])

  function cancel() {
    onNameChange(original)
    setDraft(original)
  }
  return (
    <header className="flex items-center justify-between gap-3 border-b border-border bg-card px-3 py-2 max-[599px]:flex-wrap max-[599px]:gap-2">
      <div className="flex min-w-0 flex-1 items-center gap-0.5 max-[599px]:basis-full">
        <span className="max-w-48 truncate rounded-md px-1.5 py-1 text-sm font-semibold text-muted-foreground" title={`Project: ${formatProjectName(projectName)}`}>
          {formatProjectName(projectName)}
        </span>
        <ChevronRight className="shrink-0 text-muted-foreground/60" aria-hidden size={13} />
        <label className="sr-only" htmlFor="ws-pipeline-name">Pipeline name</label>
        <Input
          id="ws-pipeline-name"
          className="h-auto w-[clamp(8rem,22vw,20rem)] min-w-0 border-transparent bg-transparent px-1.5 py-1 text-sm font-semibold shadow-none hover:bg-muted focus-visible:border-border focus-visible:ring-0 dark:bg-transparent"
          value={editing ? draft : formatName(draft)}
          maxLength={100}
          onChange={(event) => { setDraft(event.target.value); onNameChange(event.target.value) }}
          onFocus={() => {
            setOriginal(pipelineName)
            setEditing(true)
          }}
          onBlur={() => setEditing(false)}
          onKeyDown={(event) => {
            if (event.key === 'Enter') event.currentTarget.blur()
            if (event.key === 'Escape') { cancel(); event.currentTarget.blur() }
          }}
          title="Pipeline name — Enter to apply, Escape to revert"
        />
      </div>
      <div className="flex items-center gap-2">
        <RowActions label="More pipeline actions" contentClassName="w-56">
          <DropdownMenuItem onClick={() => onOverflow('import')}><FileInput className="icon-align" />Import definition</DropdownMenuItem>
          <DropdownMenuItem onClick={() => onOverflow('export')}><FileOutput className="icon-align" />Export definition</DropdownMenuItem>
          <DropdownMenuItem onClick={() => onOverflow('duplicate')}><Copy className="icon-align" />Duplicate pipeline</DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem onClick={() => onOverflow('settings')}><Settings2 className="icon-align" />Project settings</DropdownMenuItem>
          {hasPipeline && <DropdownMenuItem variant="destructive" onClick={() => onOverflow('delete')}><Trash2 className="icon-align" />Delete pipeline</DropdownMenuItem>}
        </RowActions>
        <span className="mx-0.5 h-5 w-px bg-border" aria-hidden />
        <Button size="sm" variant="outline" className="w-[5.25rem] max-[419px]:w-auto" onClick={onSave} disabled={saving || starting} aria-busy={saving}>
          <span className="inline-flex size-4 shrink-0 items-center justify-center">
            {saving ? <Spinner /> : <Save className="icon-align" aria-hidden />}
          </span>
          Save
        </Button>
        <div className="flex items-center gap-1.5">
          {running ? (
            <Button size="sm" variant="outline" className="w-[6.5rem] max-[419px]:w-auto" onClick={onCancel} disabled={cancelling} aria-busy={cancelling} title="Cancel the running pipeline">
              <span className="inline-flex size-4 shrink-0 items-center justify-center">
                {cancelling ? <Spinner /> : <Square className="icon-align" aria-hidden />}
              </span>
              {cancelling ? 'Cancelling' : 'Cancel'}
            </Button>
          ) : (
            <Button
              size="sm"
              variant="outline"
              onClick={onRunDraft}
              disabled={saving || starting}
              aria-busy={startingAction === 'draft'}
              className="w-[6.5rem] max-[419px]:w-auto"
              title={dirty ? 'Run the current canvas without saving it (Ctrl+Enter)' : 'Run the pipeline without saving (Ctrl+Enter)'}
            >
              <span className="inline-flex size-4 shrink-0 items-center justify-center">
                {startingAction === 'draft' ? <Spinner /> : <Play className="icon-align" aria-hidden />}
              </span>
              {dirty || !hasPipeline ? 'Run draft' : 'Run'}
            </Button>
          )}
          <Button
            size="sm"
            onClick={onRun}
            disabled={saving || starting || running}
            aria-busy={startingAction === 'saved'}
            className={cn('w-[8rem] max-[419px]:w-auto', running && 'opacity-60')}
            title="Save the pipeline, then run it"
          >
            <span className="inline-flex size-4 shrink-0 items-center justify-center">
              {startingAction === 'saved' ? <Spinner /> : <Play className="icon-align" aria-hidden />}
            </span>
            Save &amp; run
          </Button>
        </div>
      </div>
    </header>
  )
}
