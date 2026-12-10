import type {
  IssueSide,
  PipelineInfo,
  RunSummary,
  ValidationIssue,
} from '../../api/types'

export type ResourceSection = 'pipelines' | 'files' | 'runs' | 'artifacts'

export type CanvasElement = { kind: 'node' | 'edge'; id: string }

export type PortFocus = { block: string; port: string; side: IssueSide } | null

export type BottomTab = 'logs' | 'timeline' | 'preview' | 'issues'

export type PreviewTarget =
  | { kind: 'file'; id: string; name: string }
  | { kind: 'artifact'; id: string; name: string; artifactKind: string; pruned?: boolean }
  | null

export type DialogState =
  | { kind: 'pipeline'; mode: 'create'; name: string }
  | { kind: 'pipeline'; mode: 'rename'; pipeline: PipelineInfo; name: string }
  | { kind: 'upload' }
  | { kind: 'import'; file?: File }
  | { kind: 'run-warning'; issues: ValidationIssue[]; draft: boolean; onConfirm: () => void }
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
