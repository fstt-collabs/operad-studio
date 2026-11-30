import { useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { ArrowDown, ArrowUp } from 'lucide-react'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { api } from '../../api/client'
import { useRun, useUploadDataFile } from '../../api/hooks'
import type {
  ArtifactInfo,
  BlockDefinition,
  DataFileInfo,
  PipelineDefinition,
  PipelineInfo,
  ProjectContext,
  RunSummary,
  ValidationIssue,
  ValidationReport,
} from '../../api/types'
import { errorMessage } from '../../lib/errors'
import { formatBytes, isTextPreview, readFileAsBase64 } from '../../lib/files'
import { parsePipelineDefinition } from '../../lib/import'
import { useContentPreview } from '../../lib/preview'
import type { CanvasNode } from '../../lib/graph'
import { ConfirmDialog } from '../ConfirmDialog'
import { IssueList } from './IssueList'
import { RunLog, RunTimeline } from './RunOutput'
import type { DialogState } from './types'

type Props = {
  dialog: DialogState
  onClose: () => void
  projectId: string
  projectName: string
  context: ProjectContext
  blocks: BlockDefinition[]
  validation: ValidationReport | null
  selectedNode: CanvasNode | null
  canUseArtifact: boolean
  onNewPipeline: (name: string) => void
  onRenamePipeline: (pipeline: PipelineInfo, name: string) => Promise<void>
  onStartRun: () => void
  onRenameProject: (name: string) => Promise<void>
  onRequestDeleteProject: () => void
  onCancelRuns: (runs: RunSummary[]) => Promise<void>
  onOpenPipeline: (id: string) => void
  onOpenFile: (file: DataFileInfo) => void
  onOpenArtifact: (artifact: ArtifactInfo) => void
  onPreviewArtifact: (artifact: ArtifactInfo) => void
  onOpenRun: (run: RunSummary) => void
  onAddBlock: (definition: BlockDefinition) => void
  onSave: () => void
  onUpload: () => void
  onNewPipelineDialog: () => void
  onUseArtifactId: (id: string) => void
  onFocusIssue: (issue: ValidationIssue) => void
  onImport: (definition: PipelineDefinition) => void
}

export function WorkspaceDialogs(props: Props) {
  const { dialog, onClose } = props
  if (dialog?.kind === 'confirm') {
    return (
      <WorkspaceConfirm
        {...dialog}
        onCancelRuns={props.onCancelRuns}
        onClose={onClose}
      />
    )
  }
  return (
    <Dialog open={dialog !== null} onOpenChange={(open) => { if (!open) onClose() }}>
      {dialog?.kind === 'pipeline' && (
        <DialogContent key="pipeline">
          <PipelineDialog
            mode={dialog.mode}
            initial={dialog.name}
            onSubmit={(value) => dialog.mode === 'create'
              ? Promise.resolve(props.onNewPipeline(value))
              : props.onRenamePipeline(dialog.pipeline, value)}
          />
        </DialogContent>
      )}
      {dialog?.kind === 'upload' && (
        <DialogContent key="upload">
          <UploadDialog projectId={props.projectId} onClose={onClose} />
        </DialogContent>
      )}
      {dialog?.kind === 'import' && (
        <DialogContent key="import" className="sm:max-w-xl">
          <ImportDialog blocks={props.blocks} onImport={props.onImport} onClose={onClose} />
        </DialogContent>
      )}
      {dialog?.kind === 'file' && (
        <DialogContent key={`file-${dialog.file.id}`}>
          <FileDialog file={dialog.file} onPreview={props.onOpenFile} />
        </DialogContent>
      )}
      {dialog?.kind === 'artifact' && (
        <DialogContent key={`artifact-${dialog.artifact.id}`}>
          <ArtifactDialog
            artifact={dialog.artifact}
            canUse={props.canUseArtifact}
            onUse={props.onUseArtifactId}
            onPreview={() => props.onPreviewArtifact(dialog.artifact)}
            onClose={onClose}
          />
        </DialogContent>
      )}
      {dialog?.kind === 'run' && (
        <DialogContent key={`run-${dialog.run.id}`} className="sm:max-w-2xl">
          <RunDialog run={dialog.run} onOpenInOutput={props.onOpenRun} />
        </DialogContent>
      )}
      {dialog?.kind === 'run-warning' && (
        <DialogContent key="run-warning">
          <WarningDialog issues={dialog.issues} onConfirm={props.onStartRun} onClose={onClose} />
        </DialogContent>
      )}
      {dialog?.kind === 'validation' && (
        <DialogContent key="validation">
          <ValidationDialog issues={dialog.issues} onFocusIssue={props.onFocusIssue} onClose={onClose} />
        </DialogContent>
      )}
      {dialog?.kind === 'settings' && (
        <DialogContent key="settings">
          <SettingsDialog name={props.projectName} onRename={props.onRenameProject} onDelete={props.onRequestDeleteProject} onClose={onClose} />
        </DialogContent>
      )}
      {dialog?.kind === 'shortcuts' && (
        <DialogContent key="shortcuts">
          <ShortcutsDialog />
        </DialogContent>
      )}
      {dialog?.kind === 'command' && (
        <DialogContent key="command" className="sm:max-w-xl">
          <CommandDialog
            context={props.context}
            blocks={props.blocks}
            onOpenPipeline={props.onOpenPipeline}
            onOpenFile={props.onOpenFile}
            onOpenArtifact={props.onOpenArtifact}
            onPreviewArtifact={props.onPreviewArtifact}
            onOpenRun={props.onOpenRun}
            onAddBlock={props.onAddBlock}
            onNewPipeline={props.onNewPipelineDialog}
            onUpload={props.onUpload}
            onSave={props.onSave}
            onClose={onClose}
          />
        </DialogContent>
      )}
    </Dialog>
  )
}

function PipelineDialog({ mode, initial, onSubmit }: {
  mode: 'create' | 'rename'
  initial: string
  onSubmit: (name: string) => Promise<void>
}) {
  const [name, setName] = useState(initial)
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    try {
      await onSubmit(name.trim())
    } catch (err) {
      toast.error(errorMessage(err), { id: 'pipeline-dialog' })
    }
  }
  return (
    <form onSubmit={submit} className="flex flex-col gap-6">
      <DialogHeader>
        <DialogTitle>{mode === 'create' ? 'New pipeline' : 'Rename pipeline'}</DialogTitle>
        <DialogDescription>
          {mode === 'create' ? 'A new empty pipeline opens on the canvas. Nothing is stored until you save it.' : 'Give this pipeline a new name.'}
        </DialogDescription>
      </DialogHeader>
      <div className="ws-field">
        <Label htmlFor="pipeline-name">Name</Label>
        <Input id="pipeline-name" value={name} maxLength={100} onChange={(event) => setName(event.target.value)} autoFocus required />
      </div>
      <DialogFooter>
        <DialogClose render={<Button variant="outline" />}>Cancel</DialogClose>
        <Button type="submit">{mode === 'create' ? 'Create' : 'Save name'}</Button>
      </DialogFooter>
    </form>
  )
}

function UploadDialog({ projectId, onClose }: { projectId: string; onClose: () => void }) {
  const upload = useUploadDataFile(projectId)
  const [file, setFile] = useState<File | null>(null)
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!file) return
    try {
      const content = await readFileAsBase64(file)
      await upload.mutateAsync({ name: file.name, content })
      onClose()
    } catch (err) {
      toast.error(errorMessage(err), { id: 'upload-file' })
    }
  }
  return (
    <form onSubmit={submit} className="flex flex-col gap-6">
      <DialogHeader>
        <DialogTitle>Upload data file</DialogTitle>
        <DialogDescription>The file stays on this machine under the project's data directory.</DialogDescription>
      </DialogHeader>
      <div className="ws-field">
        <Label htmlFor="upload-file">File</Label>
        <Input id="upload-file" type="file" onChange={(event) => setFile(event.target.files?.[0] ?? null)} required />
      </div>
      {file && <p className="ws-meta">{file.name} {formatBytes(file.size)}</p>}
      <DialogFooter>
        <DialogClose render={<Button variant="outline" />}>Cancel</DialogClose>
        <Button type="submit" disabled={!file || upload.isPending}>{upload.isPending ? 'Uploading…' : 'Upload'}</Button>
      </DialogFooter>
    </form>
  )
}

function ImportDialog({ blocks, onImport, onClose }: {
  blocks: BlockDefinition[]
  onImport: (definition: PipelineDefinition) => void
  onClose: () => void
}) {
  const [text, setText] = useState('')
  const [error, setError] = useState<string | null>(null)

  async function readFile(file: File | undefined) {
    if (!file) return
    setText(await file.text())
    setError(null)
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    try {
      const definition = parsePipelineDefinition(text, blocks)
      onImport(definition)
      onClose()
    } catch (err) {
      setError(errorMessage(err, 'Could not import this definition.'))
    }
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-6">
      <DialogHeader>
        <DialogTitle>Import pipeline definition</DialogTitle>
        <DialogDescription>Choose a JSON file exported from Operad Studio, or paste its contents below. Blocks and ports must match this project's block catalog.</DialogDescription>
      </DialogHeader>
      <div className="ws-field">
        <Label htmlFor="import-file">JSON file</Label>
        <Input id="import-file" type="file" accept="application/json,.json" onChange={(event) => void readFile(event.target.files?.[0])} />
      </div>
      <div className="ws-field">
        <Label htmlFor="import-text">Definition</Label>
        <Textarea
          id="import-text"
          className="ws-code ws-dialog-code"
          rows={10}
          value={text}
          placeholder={'{\n  "name": "Pipeline",\n  "blocks": [],\n  "links": []\n}'}
          onChange={(event) => { setText(event.target.value); setError(null) }}
        />
      </div>
      {error && <p className="ws-error" role="alert">{error}</p>}
      <DialogFooter>
        <DialogClose render={<Button variant="outline" />}>Cancel</DialogClose>
        <Button type="submit" disabled={text.trim().length === 0}>Import</Button>
      </DialogFooter>
    </form>
  )
}

function FileDialog({ file, onPreview }: { file: DataFileInfo; onPreview: (file: DataFileInfo) => void }) {
  const { text, loading, truncated, error } = useContentPreview({ kind: 'file', id: file.id, name: file.name })
  return (
    <>
      <DialogHeader>
        <DialogTitle>{file.name}</DialogTitle>
        <DialogDescription>Added {new Date(file.created_at).toLocaleString()} {formatBytes(file.size)}</DialogDescription>
      </DialogHeader>
      <dl className="ws-meta-grid">
        <dt>Checksum</dt><dd className="ws-mono">{file.checksum}</dd>
      </dl>
      {!isTextPreview(file.name) ? (
        <p className="ws-empty">This file type is best viewed by downloading it.</p>
      ) : loading ? (
        <p className="ws-empty">Loading preview…</p>
      ) : error ? (
        <p className="ws-empty">Preview unavailable.</p>
      ) : (
        <div>
          <pre className="ws-code ws-dialog-code">{text ?? ''}</pre>
          {truncated && <p className="ws-meta">Preview truncated to the first 64 KB.</p>}
        </div>
      )}
      <DialogFooter>
        <DialogClose render={<Button variant="outline" />}>Close</DialogClose>
        <Button variant="outline" onClick={() => onPreview(file)}>Show in output</Button>
        <Button render={<a href={api.dataFiles.getContentUrl(file.id)} download={file.name} />}>Download</Button>
      </DialogFooter>
    </>
  )
}

function ArtifactDialog({ artifact, canUse, onUse, onPreview, onClose }: {
  artifact: ArtifactInfo
  canUse: boolean
  onUse: (id: string) => void
  onPreview?: () => void
  onClose: () => void
}) {
  const { image, text, loading, truncated, error } = useContentPreview({
    kind: 'artifact', id: artifact.id, name: artifact.kind, artifactKind: artifact.kind,
  })
  return (
    <>
      <DialogHeader>
        <DialogTitle>{artifact.kind} artifact</DialogTitle>
        <DialogDescription>Produced by {artifact.block} {formatBytes(artifact.size)}</DialogDescription>
      </DialogHeader>
      <dl className="ws-meta-grid">
        <dt>Artifact id</dt><dd className="ws-mono">{artifact.id}</dd>
        <dt>Run</dt><dd className="ws-mono">{artifact.run_id ?? '—'}</dd>
        <dt>Checksum</dt><dd className="ws-mono">{artifact.checksum}</dd>
      </dl>
      {loading ? (
        <p className="ws-empty">Loading preview…</p>
      ) : error ? (
        <p className="ws-empty">Preview unavailable.</p>
      ) : image ? (
        <img className="ws-preview-image" src={image} alt={`${artifact.kind} artifact`} />
      ) : (
        <div>
          <pre className="ws-code ws-dialog-code">{text ?? ''}</pre>
          {truncated && <p className="ws-meta">Preview truncated to the first 64 KB.</p>}
        </div>
      )}
      <DialogFooter>
        <DialogClose render={<Button variant="outline" />}>Close</DialogClose>
        {onPreview && <Button variant="outline" onClick={onPreview}>Show in output</Button>}
        {canUse && <Button variant="outline" onClick={() => { onUse(artifact.id); onClose() }}>Use id in block</Button>}
        <Button render={<a href={api.artifacts.getContentUrl(artifact.id)} download={`artifact-${artifact.id}`} />}>Download</Button>
      </DialogFooter>
    </>
  )
}

function RunDialog({ run, onOpenInOutput }: { run: RunSummary; onOpenInOutput: (run: RunSummary) => void }) {
  const { data, isLoading } = useRun(run.id)
  const duration = data?.started_at && data.finished_at
    ? `${Math.max(0, Math.round((new Date(data.finished_at).getTime() - new Date(data.started_at).getTime()) / 1000))}s`
    : '—'
  return (
    <>
      <DialogHeader>
        <DialogTitle>{run.pipeline}</DialogTitle>
        <DialogDescription>{run.status} {data?.started_at ? new Date(data.started_at).toLocaleString() : run.started_at ? new Date(run.started_at).toLocaleString() : 'not started'} {duration}</DialogDescription>
      </DialogHeader>
      {isLoading && <p className="ws-empty">Loading run…</p>}
      {data && (
        <div className="ws-dialog-scroll">
          <h3 className="ws-group-title">Block results</h3>
          <RunTimeline run={data} />
          <h3 className="ws-group-title">Events</h3>
          <RunLog run={data} />
        </div>
      )}
      <DialogFooter>
        <DialogClose render={<Button variant="outline" />}>Close</DialogClose>
        <Button variant="outline" onClick={() => onOpenInOutput(run)}>Show in output</Button>
      </DialogFooter>
    </>
  )
}

function WarningDialog({ issues, onConfirm, onClose }: { issues: ValidationIssue[]; onConfirm: () => void; onClose: () => void }) {
  return (
    <>
      <DialogHeader>
        <DialogTitle>Run with warnings?</DialogTitle>
        <DialogDescription>The pipeline will be saved before it runs. These inputs are not connected yet.</DialogDescription>
      </DialogHeader>
      <IssueList issues={issues} />
      <DialogFooter>
        <DialogClose render={<Button variant="outline" />}>Go back</DialogClose>
        <Button onClick={() => { onConfirm(); onClose() }}>Run anyway</Button>
      </DialogFooter>
    </>
  )
}

function ValidationDialog({ issues, onFocusIssue, onClose }: { issues: ValidationIssue[]; onFocusIssue: (issue: ValidationIssue) => void; onClose: () => void }) {
  return (
    <>
      <DialogHeader>
        <DialogTitle>Fix validation errors</DialogTitle>
        <DialogDescription>Pick an issue to select the block and port it concerns. Saving is blocked until these are resolved.</DialogDescription>
      </DialogHeader>
      <div className="ws-dialog-scroll">
        <IssueList issues={issues} onSelect={(issue) => { onFocusIssue(issue); onClose() }} />
      </div>
      <DialogFooter>
        <DialogClose render={<Button variant="outline" />}>Close</DialogClose>
      </DialogFooter>
    </>
  )
}

function SettingsDialog({ name, onRename, onDelete, onClose }: {
  name: string
  onRename: (name: string) => Promise<void>
  onDelete: () => void
  onClose: () => void
}) {
  const [nextName, setNextName] = useState(name)
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    try {
      await onRename(nextName.trim())
      onClose()
    } catch (err) {
      toast.error(errorMessage(err), { id: 'project-rename' })
    }
  }
  return (
    <form onSubmit={submit} className="flex flex-col gap-6">
      <DialogHeader>
        <DialogTitle>Project settings</DialogTitle>
        <DialogDescription>Rename this project or remove it and everything it contains.</DialogDescription>
      </DialogHeader>
      <div className="ws-field">
        <Label htmlFor="project-name">Project name</Label>
        <Input id="project-name" value={nextName} maxLength={100} onChange={(event) => setNextName(event.target.value)} required />
      </div>
      <DialogFooter>
        <Button type="button" variant="destructive" className="ws-danger" onClick={onDelete}>Delete project</Button>
        <Button type="submit">Save name</Button>
      </DialogFooter>
    </form>
  )
}

function WorkspaceConfirm({ title, message, confirmLabel, activeRuns, onCancelRuns, onConfirm, onCancel, onClose }: {
  title: string
  message: string
  confirmLabel: string
  activeRuns?: RunSummary[]
  onCancelRuns: (runs: RunSummary[]) => Promise<void>
  onConfirm: () => void | Promise<void>
  onCancel?: () => void
  onClose: () => void
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const running = activeRuns ?? []
  const blocked = running.length > 0
  async function confirm() {
    setBusy(true)
    setError(null)
    try {
      await onConfirm()
      onClose()
    } catch (err) {
      setError(errorMessage(err, 'Could not complete this action.'))
    } finally {
      setBusy(false)
    }
  }
  return (
    <ConfirmDialog
      open
      onOpenChange={(open) => { if (!open) onClose() }}
      title={title}
      description={message}
      confirmLabel={confirmLabel}
      busy={busy}
      disabled={blocked}
      error={error}
      onCancel={onCancel}
      onConfirm={() => void confirm()}
    >
      {blocked && (
        <div className="ws-warning-box">
          <p>Active runs are blocking this action. Cancel them first, then try again.</p>
          <ul>
            {running.map((item) => <li key={item.id}>{item.pipeline} {item.status}</li>)}
          </ul>
          <Button
            size="sm"
            variant="outline"
            disabled={busy}
            onClick={() => { void onCancelRuns(running).catch((err: unknown) => toast.error(errorMessage(err), { id: 'cancel-runs' })) }}
          >
            Cancel active runs
          </Button>
        </div>
      )}
    </ConfirmDialog>
  )
}

function ShortcutsDialog() {
  const shortcuts: Array<{ keys: ReactNode; label: string }> = [
    { keys: 'Ctrl/Cmd + K', label: 'Command palette' },
    { keys: 'Ctrl/Cmd + S', label: 'Save pipeline' },
    { keys: 'Ctrl/Cmd + Enter', label: 'Save and run' },
    { keys: 'Ctrl/Cmd + B', label: 'Toggle resources' },
    { keys: 'Ctrl/Cmd + I', label: 'Toggle pipeline builder' },
    { keys: 'Ctrl/Cmd + J', label: 'Toggle output' },
    { keys: 'Ctrl/Cmd + Shift + M', label: 'Show issues' },
    { keys: <><ArrowUp aria-hidden size={11} className="icon-align" /><ArrowDown aria-hidden size={11} className="icon-align" /> / Enter</>, label: 'Navigate the command palette' },
    { keys: 'Delete', label: 'Remove selection' },
    { keys: 'Escape', label: 'Clear selection or close dialog' },
    { keys: '?', label: 'This reference' },
  ]
  return (
    <>
      <DialogHeader>
        <DialogTitle>Keyboard shortcuts</DialogTitle>
        <DialogDescription>Shortcuts are ignored while typing in a field.</DialogDescription>
      </DialogHeader>
      <ul className="ws-shortcuts">
        {shortcuts.map(({ keys, label }) => (
          <li key={label}><kbd>{keys}</kbd><span>{label}</span></li>
        ))}
      </ul>
      <DialogFooter>
        <DialogClose render={<Button variant="outline" />}>Close</DialogClose>
      </DialogFooter>
    </>
  )
}

type CommandEntry = {
  id: string
  group: string
  label: string
  detail?: string
  run: () => void
}

function CommandDialog({ context, blocks, onOpenPipeline, onOpenFile, onOpenArtifact, onOpenRun, onAddBlock, onNewPipeline, onUpload, onSave, onClose }: {
  context: ProjectContext
  blocks: BlockDefinition[]
  onOpenPipeline: (id: string) => void
  onOpenFile: (file: DataFileInfo) => void
  onOpenArtifact: (artifact: ArtifactInfo) => void
  onPreviewArtifact: (artifact: ArtifactInfo) => void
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
        id: `pipeline-${pipeline.id}`, group: 'Pipelines', label: pipeline.name, run: () => onOpenPipeline(pipeline.id),
      })),
      ...context.data_files.map((file) => ({
        id: `file-${file.id}`, group: 'Data files', label: file.name, run: () => onOpenFile(file),
      })),
      ...context.artifacts.map((artifact) => ({
        id: `artifact-${artifact.id}`, group: 'Artifacts', label: `${artifact.kind} ${artifact.block}`, detail: artifact.id,
        run: () => onOpenArtifact(artifact),
      })),
      ...context.runs.map((run) => ({
        id: `run-${run.id}`, group: 'Runs', label: run.pipeline, detail: run.status, run: () => onOpenRun(run),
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
    entry.run()
    onClose()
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
      <Input
        autoFocus
        type="search"
        value={query}
        onChange={(event) => setQuery(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'ArrowDown') { event.preventDefault(); move(1) }
          if (event.key === 'ArrowUp') { event.preventDefault(); move(-1) }
          if (event.key === 'Enter') { event.preventDefault(); choose(entries[active]) }
        }}
        placeholder="Search…"
        aria-label="Search commands"
      />
      <div ref={listRef} className="ws-dialog-scroll">
        {groups.size === 0 && <p className="ws-empty">Nothing matches “{query}”.</p>}
        {[...groups].map(([group, items]) => (
          <section key={group}>
            <h3 className="ws-group-title">{group}</h3>
            <ul className="ws-command-list">
              {items.map(({ entry, index }) => (
                <li key={entry.id}>
                  <button
                    type="button"
                    data-command-index={index}
                    className={index === active ? 'is-active' : undefined}
                    onMouseEnter={() => setSelection({ query, index })}
                    onClick={() => choose(entry)}
                  >
                    <span>{entry.label}</span>
                    {entry.detail && <small>{entry.detail}</small>}
                  </button>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </>
  )
}
