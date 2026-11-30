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
} from '@/api/types'
import { DangerButton } from '@/components/common/DangerButton'
import { NameDialog } from '@/components/common/NameDialog'
import { Dialog, DialogContent } from '@/components/ui/dialog'
import type { CanvasNode } from '@/lib/graph'
import type { DialogState } from '@/components/workspace/types'
import { ArtifactDialog } from './ArtifactDialog'
import { CommandDialog } from './CommandDialog'
import { FileDialog } from './FileDialog'
import { ImportDialog } from './ImportDialog'
import { RunDialog } from './RunDialog'
import { ShortcutsDialog } from './ShortcutsDialog'
import { UploadDialog } from './UploadDialog'
import { ValidationDialog } from './ValidationDialog'
import { WarningDialog } from './WarningDialog'
import { WorkspaceConfirm } from './WorkspaceConfirm'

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

export function DialogHost(props: Props) {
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

  if (dialog?.kind === 'pipeline') {
    const creating = dialog.mode === 'create'
    return (
      <NameDialog
        open
        onOpenChange={(open) => { if (!open) onClose() }}
        title={creating ? 'New pipeline' : 'Rename pipeline'}
        description={creating
          ? 'A new empty pipeline opens on the canvas. Nothing is stored until you save it.'
          : 'Give this pipeline a new name.'}
        label="Name"
        initialValue={dialog.name}
        submitLabel={creating ? 'Create' : 'Save name'}
        idPrefix="pipeline"
        closeOnSubmit={!creating}
        onSubmit={async (value) => {
          if (creating) props.onNewPipeline(value)
          else await props.onRenamePipeline(dialog.pipeline, value)
        }}
      />
    )
  }

  if (dialog?.kind === 'settings') {
    return (
      <NameDialog
        open
        onOpenChange={(open) => { if (!open) onClose() }}
        title="Project settings"
        description="Rename this project or remove it and everything it contains."
        label="Project name"
        initialValue={props.projectName}
        submitLabel="Save name"
        idPrefix="project-settings"
        extraFooter={
          <DangerButton type="button" onClick={props.onRequestDeleteProject}>Delete project</DangerButton>
        }
        onSubmit={async (value) => { await props.onRenameProject(value) }}
      />
    )
  }

  return (
    <Dialog open={dialog !== null} onOpenChange={(open) => { if (!open) onClose() }}>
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
