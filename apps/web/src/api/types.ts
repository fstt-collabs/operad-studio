// API Types mapped from backend schemas and domain models

export type Health = {
  status: string
  env: string
  version: string
  database: string
}

export type UpdateStatus = {
  status: 'disabled' | 'current' | 'available' | 'unavailable'
  version: string | null
  notes: string | null
  url: string | null
  message: string | null
}

export type RuntimeSettings = {
  max_run_workers: number
  max_block_workers: number
  theme: 'system' | 'light' | 'dark'
  edge_style: 'orthogonal' | 'bezier'
  pipeline_switch_view: 'fit' | 'keep'
}

export type ProjectInfo = {
  id: string
  name: string
  created_at: string
}

export type ProjectSummary = ProjectInfo & {
  pipeline_count: number
  data_file_count: number
  run_count: number
  modified_at: string
  last_activity_at: string
}

export type CreateProjectRequest = {
  name: string
}

export type PortRef = {
  block: string
  port: string
  slot?: string | null
}

export type Link = {
  source: PortRef
  target: PortRef
}

export type CanvasPosition = {
  x: number
  y: number
}

export type CanvasViewport = {
  x: number
  y: number
  zoom: number
}

export type BlockInstance = {
  id: string
  block: string
  config: Record<string, unknown>
  position?: CanvasPosition | null
  block_version?: string | null
}

export type PipelineDefinition = {
  name: string
  blocks: BlockInstance[]
  links: Link[]
  viewport?: CanvasViewport | null
}

export type PipelineInfo = {
  id: string
  project_id: string
  name: string
  created_at: string
  updated_at: string
}

export type PipelineDetail = PipelineInfo & {
  definition: PipelineDefinition
}

export type CreatePipelineRequest = {
  name: string
  definition: PipelineDefinition
}

export type ValidatePipelineRequest = {
  name?: string
  blocks?: BlockInstance[]
  links?: Link[]
}

export type IssueSeverity = 'error' | 'warning'
export type IssueSide = 'input' | 'output'

export type ValidationIssue = {
  code: string
  message: string
  severity: IssueSeverity
  block: string | null
  port: string | null
  side: IssueSide | null
  field_path?: Array<string | number> | null
}

export type ValidationReport = {
  valid: boolean
  issues: ValidationIssue[]
}

export type DataTypeKind =
  | 'any'
  | 'string'
  | 'number'
  | 'boolean'
  | 'list'
  | 'map'
  | 'dataset'
  | 'tensor_dataset'
  | 'model'
  | 'artifact'
  | 'metrics'

export type DataType = {
  kind: DataTypeKind
  parameters?: DataType[]
}

export type PortDefinition = {
  name: string
  data_type: DataType
  required: boolean
  alternative_types?: DataType[]
  repeatable?: boolean
}

export type CatalogBlock = BlockDefinition & {
  hidden_from_library: boolean
}

export type BlockDefinition = {
  id: string
  name: string
  version: string
  description: string
  category?: string | null
  inputs: PortDefinition[]
  outputs: PortDefinition[]
  config_schema: Record<string, unknown>
}

export type DataFileInfo = {
  id: string
  project_id: string
  name: string
  size: number
  checksum: string
  created_at: string
}

export type CreateDataFileRequest = {
  name: string
  content: string // Base64 encoded bytes
}

export type RunStatus =
  | 'pending'
  | 'running'
  | 'succeeded'
  | 'failed'
  | 'cancelled'
  | 'skipped'

export type StartRunRequest = {
  /** Run a stored pipeline. Mutually exclusive with `definition`. */
  pipeline_id?: string
  /** Run an unsaved draft in place without storing it. */
  definition?: PipelineDefinition
  draft_pipeline_id?: string
  /** Project whose files and artifacts a draft run may use. */
  project_id?: string
}

export type StartedRun = {
  run_id: string
  status: RunStatus
}

export type RunSummary = {
  id: string
  pipeline: string
  pipeline_id: string | null
  status: RunStatus
  created_at: string | null
  started_at: string | null
  finished_at: string | null
  artifacts_pinned?: boolean
}

export type LogEntry = {
  at: string
  message: string
  block: string | null
}

export type BlockRunRecord = {
  block: string
  status: RunStatus
  started_at: string | null
  finished_at: string | null
  outputs: Record<string, unknown>
  error: string | null
  issue: ValidationIssue | null
  logs: LogEntry[]
}

export type RunEvent =
  | {
      kind: 'run_started'
      run_id: string
      at: string
      pipeline: string
      blocks: string[]
    }
  | {
      kind: 'block_started'
      run_id: string
      at: string
      block: string
    }
  | {
      kind: 'log'
      run_id: string
      at: string
      message: string
      block: string | null
    }
  | {
      kind: 'block_succeeded'
      run_id: string
      at: string
      block: string
      outputs: Record<string, unknown>
    }
  | {
      kind: 'block_failed'
      run_id: string
      at: string
      block: string
      error: string
      issue: ValidationIssue | null
    }
  | {
      kind: 'block_skipped'
      run_id: string
      at: string
      block: string
      reason: string
    }
  | {
      kind: 'run_finished'
      run_id: string
      at: string
      status: RunStatus
      issue: ValidationIssue | null
    }

export type DatasetLoader =
  | { loader: 'csv' }
  | { loader: 'json'; lines: boolean }
  | { loader: 'excel'; sheet: number | string }

export type RunSnapshot = {
  definition: PipelineDefinition
  block_versions: Record<string, string>
  inputs: Array<{ kind: 'data_file' | 'artifact'; id: string; checksum: string | null }>
}

export type RunDetail = RunSummary & {
  issue: ValidationIssue | null
  blocks: BlockRunRecord[]
  logs: LogEntry[]
  events: RunEvent[]
}

/** A run event as delivered by the stream, carrying its append cursor. */
export type StreamedRunEvent = RunEvent & { seq: number }

/** One message of `GET /api/runs/{id}/stream` (`text/event-stream`). */
export type RunStreamMessage =
  | { type: 'run'; run_id: string; resumed_after: number }
  | { type: 'event'; event: StreamedRunEvent }
  | { type: 'snapshot'; run: RunDetail }

export type ArtifactInfo = {
  id: string
  kind: string
  size: number
  checksum: string
  block: string
  run_id: string | null
  filename: string | null
  pinned: boolean
  pruned_at: string | null
}

export type ArtifactCleanupPreview = {
  count: number
  bytes: number
  token: string
}

export type ProjectContext = {
  project: ProjectInfo
  pipelines: PipelineInfo[]
  data_files: DataFileInfo[]
  runs: RunSummary[]
  artifacts: ArtifactInfo[]
}

export type McpStatus = {
  protocol: number
  read_only: number
  write: number
  destructive: number
  active?: number
  recent?: number
}
