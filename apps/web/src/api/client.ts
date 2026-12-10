import type {
  ArtifactCleanupPreview,
  BlockDefinition,
  CatalogBlock,
  CreateDataFileRequest,
  CreatePipelineRequest,
  CreateProjectRequest,
  DataFileInfo,
  DatasetLoader,
  Health,
  McpStatus,
  PipelineDetail,
  PipelineInfo,
  ProjectContext,
  ProjectInfo,
  ProjectSummary,
  RunDetail,
  RunSnapshot,
  RunSummary,
  RuntimeSettings,
  StartedRun,
  StartRunRequest,
  UpdateStatus,
  ValidatePipelineRequest,
  ValidationIssue,
  ValidationReport,
} from './types'

export class ApiError extends Error {
  readonly status: number
  readonly detail?: string
  readonly issues: ValidationIssue[]

  constructor(status: number, message: string, detail?: string, issues: ValidationIssue[] = []) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
    this.issues = issues
  }
}

function parseIssue(value: unknown): ValidationIssue[] {
  if (!value || typeof value !== 'object') return []
  const { code, message, severity, block, port, side, field_path } = value as Record<string, unknown>
  if (
    typeof code !== 'string' || !code || typeof message !== 'string' || !message ||
    (severity !== 'error' && severity !== 'warning')
  ) return []
  const fieldPath = Array.isArray(field_path) && field_path.every(
    (segment: unknown): segment is string | number =>
      typeof segment === 'string' || (typeof segment === 'number' && Number.isInteger(segment)),
  ) ? field_path : null
  return [{
    code,
    message,
    severity,
    block: typeof block === 'string' ? block : null,
    port: typeof port === 'string' ? port : null,
    side: side === 'input' || side === 'output' ? side : null,
    field_path: fieldPath,
  }]
}

async function requestResponse(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers)
  if (init.body !== undefined && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  const response = await fetch(`/api${path}`, { ...init, headers })
  if (!response.ok) {
    let message = `${response.status} ${response.statusText}`
    let detail: string | undefined
    let issues: ValidationIssue[] = []
    try {
      const body: unknown = await response.json()
      if (body && typeof body === 'object' && 'detail' in body) {
        const rawDetail = (body as { detail: unknown }).detail
        if (typeof rawDetail === 'string') {
          message = rawDetail
          detail = rawDetail
        } else if (
          rawDetail && typeof rawDetail === 'object' &&
          'message' in rawDetail && typeof rawDetail.message === 'string'
        ) {
          message = rawDetail.message
          detail = message
          if ('issues' in rawDetail && Array.isArray(rawDetail.issues)) {
            issues = rawDetail.issues.flatMap(parseIssue)
          }
        } else if (Array.isArray(rawDetail)) {
          message = rawDetail.map((d: { msg?: string }) => d.msg ?? JSON.stringify(d)).join(', ')
          detail = message
        }
      }
    } catch {
      // Keep response.statusText when body is not JSON
    }
    throw new ApiError(response.status, message, detail, issues)
  }

  return response
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await requestResponse(path, init)
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

export const api = {
  health: () => request<Health>('/health'),
  updates: () => request<UpdateStatus>('/updates'),
  mcpStatus: () => request<McpStatus>('/mcp/status'),
  settings: {
    get: () => request<RuntimeSettings>('/settings'),
    update: (data: RuntimeSettings) =>
      request<RuntimeSettings>('/settings', {
        method: 'PUT',
        body: JSON.stringify(data),
      }),
  },

  projects: {
    list: () => request<ProjectSummary[]>('/projects'),
    create: (data: CreateProjectRequest) =>
      request<ProjectInfo>('/projects', {
        method: 'POST',
        body: JSON.stringify(data),
      }),
    rename: (projectId: string, data: CreateProjectRequest) =>
      request<ProjectInfo>(`/projects/${encodeURIComponent(projectId)}`, {
        method: 'PATCH',
        body: JSON.stringify(data),
      }),
    delete: (projectId: string) =>
      request<void>(`/projects/${encodeURIComponent(projectId)}`, { method: 'DELETE' }),
    getContext: (projectId: string) =>
      request<ProjectContext>(`/projects/${encodeURIComponent(projectId)}/context`),
    previewArtifactCleanup: (projectId: string, keep: number, signal?: AbortSignal) =>
      request<ArtifactCleanupPreview>(`/projects/${encodeURIComponent(projectId)}/artifacts/cleanup?keep=${keep}`, { signal }),
    cleanArtifacts: (projectId: string, keep: number, token: string) =>
      request<ArtifactCleanupPreview>(`/projects/${encodeURIComponent(projectId)}/artifacts/cleanup`, {
        method: 'POST',
        body: JSON.stringify({ keep, token }),
      }),
    pinArtifact: (projectId: string, artifactId: string, pinned: boolean) =>
      request<void>(`/projects/${encodeURIComponent(projectId)}/artifacts/${encodeURIComponent(artifactId)}/pin`, {
        method: 'PATCH',
        body: JSON.stringify({ pinned }),
      }),
    pinRunArtifacts: (projectId: string, runId: string, pinned: boolean) =>
      request<void>(`/projects/${encodeURIComponent(projectId)}/runs/${encodeURIComponent(runId)}/artifact-pin`, {
        method: 'PATCH',
        body: JSON.stringify({ pinned }),
      }),
    export: async (projectId: string) =>
      (await requestResponse(`/projects/${encodeURIComponent(projectId)}/export`)).blob(),
    import: (file: File, name: string) =>
      request<{ project: ProjectInfo; warnings: string[] }>(
        `/projects/import${name ? `?${new URLSearchParams({ name })}` : ''}`,
        { method: 'POST', body: file, headers: { 'Content-Type': 'application/zip' } },
      ),
  },

  pipelines: {
    validate: (data: ValidatePipelineRequest, signal?: AbortSignal) =>
      request<ValidationReport>('/pipelines/validate', {
        method: 'POST',
        body: JSON.stringify(data),
        signal,
      }),
    create: (projectId: string, data: CreatePipelineRequest) =>
      request<PipelineDetail>(`/projects/${encodeURIComponent(projectId)}/pipelines`, {
        method: 'POST',
        body: JSON.stringify(data),
      }),
    list: (projectId: string) =>
      request<PipelineInfo[]>(`/projects/${encodeURIComponent(projectId)}/pipelines`),
    get: (pipelineId: string) =>
      request<PipelineDetail>(`/pipelines/${encodeURIComponent(pipelineId)}`),
    update: (pipelineId: string, data: CreatePipelineRequest, revision: string) =>
      request<PipelineDetail>(`/pipelines/${encodeURIComponent(pipelineId)}?${new URLSearchParams({ expected_updated_at: revision })}`, {
        method: 'PUT',
        body: JSON.stringify(data),
      }),
    delete: (pipelineId: string) =>
      request<void>(`/pipelines/${encodeURIComponent(pipelineId)}`, { method: 'DELETE' }),
  },

  blocks: {
    list: () => request<CatalogBlock[]>('/blocks?include_hidden=true'),
    get: (blockId: string) => request<BlockDefinition>(`/blocks/${encodeURIComponent(blockId)}`),
  },

  dataFiles: {
    create: (projectId: string, data: CreateDataFileRequest) =>
      request<DataFileInfo>(`/projects/${encodeURIComponent(projectId)}/data-files`, {
        method: 'POST',
        body: JSON.stringify(data),
      }),
    delete: (fileId: string) =>
      request<void>(`/data-files/${encodeURIComponent(fileId)}`, { method: 'DELETE' }),
    list: (projectId: string) =>
      request<DataFileInfo[]>(`/projects/${encodeURIComponent(projectId)}/data-files`),
    get: (fileId: string) => request<DataFileInfo>(`/data-files/${encodeURIComponent(fileId)}`),
    columns: (fileId: string, loader: DatasetLoader, signal?: AbortSignal) => {
      const query = new URLSearchParams({ loader: loader.loader })
      if (loader.loader === 'json') query.set('lines', String(loader.lines))
      if (loader.loader === 'excel') {
        query.set(typeof loader.sheet === 'number' ? 'sheet_index' : 'sheet_name', String(loader.sheet))
      }
      return request<string[]>(`/data-files/${encodeURIComponent(fileId)}/columns?${query}`, { signal })
    },
    getContentUrl: (fileId: string) => `/api/data-files/${encodeURIComponent(fileId)}/content`,
  },

  artifacts: {
    getContentUrl: (artifactId: string) => `/api/artifacts/${encodeURIComponent(artifactId)}/content`,
  },

  runs: {
    start: (data: StartRunRequest) =>
      request<StartedRun>('/runs', {
        method: 'POST',
        body: JSON.stringify(data),
      }),
    list: (params?: { limit?: number }) => {
      const query =
        typeof params?.limit === 'number'
          ? `?limit=${encodeURIComponent(params.limit)}`
          : ''
      return request<RunSummary[]>(`/runs${query}`)
    },
    get: (runId: string) => request<RunDetail>(`/runs/${encodeURIComponent(runId)}`),
    snapshot: async (runId: string) => {
      const snapshot = await request<RunSnapshot>(`/runs/${encodeURIComponent(runId)}/snapshot`)
      const definition = {
        ...snapshot.definition,
        blocks: snapshot.definition.blocks.map((block) => ({
          ...block,
          block_version: snapshot.block_versions[block.id] ?? block.block_version,
        })),
      }
      return { ...snapshot, definition }
    },
    rerun: (runId: string) =>
      request<StartedRun>(`/runs/${encodeURIComponent(runId)}/rerun`, { method: 'POST' }),
    /** Live event stream for one run; resumes from `after` (an event id). */
    streamUrl: (runId: string, after = 0) =>
      `/api/runs/${encodeURIComponent(runId)}/stream${after > 0 ? `?after=${after}` : ''}`,
    cancel: (runId: string) =>
      request<RunSummary>(`/runs/${encodeURIComponent(runId)}/cancel`, {
        method: 'POST',
      }),
  },
}
