import type {
  BlockDefinition,
  CreateDataFileRequest,
  CreatePipelineRequest,
  CreateProjectRequest,
  DataFileInfo,
  Health,
  PipelineDetail,
  PipelineInfo,
  ProjectContext,
  ProjectInfo,
  ProjectSummary,
  RunDetail,
  RunSnapshot,
  RunSummary,
  StartedRun,
  StartRunRequest,
  ValidatePipelineRequest,
  ValidationReport,
} from './types'

export class ApiError extends Error {
  readonly status: number
  readonly detail?: string

  constructor(status: number, message: string, detail?: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  if (init.body !== undefined && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  const response = await fetch(`/api${path}`, { ...init, headers })
  if (!response.ok) {
    let message = `${response.status} ${response.statusText}`
    let detail: string | undefined
    try {
      const body: unknown = await response.json()
      if (body && typeof body === 'object' && 'detail' in body) {
        const rawDetail = (body as { detail: unknown }).detail
        if (typeof rawDetail === 'string') {
          message = rawDetail
          detail = rawDetail
        } else if (Array.isArray(rawDetail)) {
          message = rawDetail.map((d: { msg?: string }) => d.msg ?? JSON.stringify(d)).join(', ')
          detail = message
        }
      }
    } catch {
      // Keep response.statusText when body is not JSON
    }
    throw new ApiError(response.status, message, detail)
  }

  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

export const api = {
  health: () => request<Health>('/health'),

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
  },

  pipelines: {
    validate: (data: ValidatePipelineRequest) =>
      request<ValidationReport>('/pipelines/validate', {
        method: 'POST',
        body: JSON.stringify(data),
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
    update: (pipelineId: string, data: CreatePipelineRequest) =>
      request<PipelineDetail>(`/pipelines/${encodeURIComponent(pipelineId)}`, {
        method: 'PUT',
        body: JSON.stringify(data),
      }),
    delete: (pipelineId: string) =>
      request<void>(`/pipelines/${encodeURIComponent(pipelineId)}`, { method: 'DELETE' }),
  },

  blocks: {
    list: () => request<BlockDefinition[]>('/blocks'),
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
    snapshot: (runId: string) => request<RunSnapshot>(`/runs/${encodeURIComponent(runId)}/snapshot`),
    rerun: (runId: string) => request<StartedRun>(`/runs/${encodeURIComponent(runId)}/rerun`, { method: 'POST' }),
    /** Live event stream for one run; resumes from `after` (an event id). */
    streamUrl: (runId: string, after = 0) =>
      `/api/runs/${encodeURIComponent(runId)}/stream${after > 0 ? `?after=${after}` : ''}`,
    cancel: (runId: string) =>
      request<RunSummary>(`/runs/${encodeURIComponent(runId)}/cancel`, {
        method: 'POST',
      }),
  },
}
