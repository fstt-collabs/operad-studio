import type {
  ArtifactInfo,
  DataFileInfo,
  IssueSide,
  PipelineInfo,
  RunSummary,
  ValidationIssue,
} from '../../api/types'

export type ResourceSection = 'pipelines' | 'files' | 'runs' | 'artifacts'

export type CanvasSelection = { kind: 'node' | 'edge'; id: string } | null

export type PortFocus = { block: string; port: string; side: IssueSide } | null

export type BottomTab = 'logs' | 'timeline' | 'preview' | 'issues'

export type PreviewTarget =
  | { kind: 'file'; id: string; name: string }
  | { kind: 'artifact'; id: string; name: string; artifactKind: string }
  | null

export type DialogState =
  | { kind: 'pipeline'; mode: 'create'; name: string }
  | { kind: 'pipeline'; mode: 'rename'; pipeline: PipelineInfo; name: string }
  | { kind: 'upload' }
  | { kind: 'import' }
  | { kind: 'file'; file: DataFileInfo }
  | { kind: 'artifact'; artifact: ArtifactInfo }
  | { kind: 'run'; run: RunSummary }
  | { kind: 'run-warning'; issues: ValidationIssue[] }
  | { kind: 'validation'; issues: ValidationIssue[] }
  | { kind: 'settings' }
  | {
      kind: 'confirm'
      title: string
      message: string
      confirmLabel: string
      onConfirm: () => void | Promise<void>
      onCancel?: () => void
      activeRuns?: RunSummary[]
    }
  | { kind: 'shortcuts' }
  | { kind: 'command' }
  | null
