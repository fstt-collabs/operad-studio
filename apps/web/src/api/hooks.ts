import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { isActiveStatus } from '@/lib/run'
import { api, ApiError } from './client'
import { queryKeys } from './keys'
import type { CreateDataFileRequest, CreatePipelineRequest, PipelineDetail } from './types'

// Keep rapid Run clicks ordered across pipeline navigation. The server queues
// execution itself, but each POST should finish before the next is submitted.
let runStartQueue: Promise<void> = Promise.resolve()

const MCP_BRIDGE_PROTOCOL = 2

function enqueueRunStart(data: Parameters<typeof api.runs.start>[0]) {
  const started = runStartQueue.then(() => api.runs.start(data))
  runStartQueue = started.then(() => undefined, () => undefined)
  return started
}

export function useProjects() {
  return useQuery({
    queryKey: queryKeys.projects,
    queryFn: () => api.projects.list(),
    meta: { errorMessage: 'Could not load projects.' },
  })
}

export function useMcpStatus() {
  const status = useQuery({
    queryKey: ['mcp-status'],
    queryFn: api.mcpStatus,
    refetchInterval: 2_000,
    retry: false,
    meta: { silent: true },
  })
  const unavailable = status.isError || (status.data !== undefined && status.data.protocol !== MCP_BRIDGE_PROTOCOL)
  return { data: status.data, unavailable }
}

export function useCreateProject() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (name: string) => api.projects.create({ name }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: queryKeys.projects })
    },
  })
}

export function useProjectContext(projectId: string, agentCanWrite = false) {
  return useQuery({
    queryKey: queryKeys.projectContext(projectId),
    queryFn: () => api.projects.getContext(projectId),
    enabled: projectId.length > 0,
    refetchInterval: (query) =>
      query.state.data?.runs.some((run) => isActiveStatus(run.status)) ? 2_000 : agentCanWrite ? 4_000 : false,
    meta: { errorMessage: 'Could not open this project.' },
  })
}

export function useBlockCatalog() {
  return useQuery({
    queryKey: queryKeys.blocks,
    queryFn: () => api.blocks.list(),
    staleTime: 5 * 60_000,
    meta: { errorMessage: 'Could not load the block catalog.' },
  })
}

export function usePipeline(pipelineId: string | null) {
  return useQuery({
    queryKey: queryKeys.pipeline(pipelineId ?? ''),
    queryFn: () => api.pipelines.get(pipelineId as string),
    enabled: pipelineId !== null && pipelineId !== 'new',
    refetchInterval: ({ state }) => state.error instanceof ApiError && state.error.status === 404 ? false : 4_000,
    retry: (attempt, error) => !(error instanceof ApiError && error.status === 404) && attempt < 1,
    meta: { errorMessage: 'Could not load the pipeline.' },
  })
}

export function useSavePipeline(projectId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: async (params: { id: string; data: CreatePipelineRequest; revision: string }
      | { id: null; data: CreatePipelineRequest }): Promise<PipelineDetail> => {
      if (params.id === null) return api.pipelines.create(projectId, params.data)
      return api.pipelines.update(params.id, params.data, params.revision)
    },
    onSuccess: async (saved) => {
      const key = queryKeys.pipeline(saved.id)
      await client.cancelQueries({ queryKey: key })
      client.setQueryData<PipelineDetail>(key, saved)
      void client.invalidateQueries({ queryKey: queryKeys.projectContext(projectId) })
    },
  })
}

export function useDeletePipeline(projectId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (pipelineId: string) => api.pipelines.delete(pipelineId),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: queryKeys.projectContext(projectId) })
    },
  })
}

export function useUploadDataFile(projectId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (data: CreateDataFileRequest) => api.dataFiles.create(projectId, data),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: queryKeys.projectContext(projectId) })
    },
  })
}

export function useDeleteDataFile(projectId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (fileId: string) => api.dataFiles.delete(fileId),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: queryKeys.projectContext(projectId) })
    },
  })
}

export function useStartRun(projectId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: enqueueRunStart,
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: queryKeys.projectContext(projectId) })
    },
  })
}

export function useRunDefinition(runId: string | null) {
  return useQuery({
    queryKey: queryKeys.runDefinition(runId ?? ''),
    enabled: runId !== null,
    staleTime: Infinity,
    queryFn: async () => {
      try {
        return (await api.runs.snapshot(runId as string)).definition
      } catch (error) {
        if (error instanceof ApiError && error.status === 404) return null
        throw error
      }
    },
  })
}

export function useRerunSnapshot(projectId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: api.runs.rerun,
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: queryKeys.projectContext(projectId) })
    },
  })
}

export function useCancelRun(projectId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (runId: string) => api.runs.cancel(runId),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: queryKeys.projectContext(projectId) })
    },
  })
}

export function useRenameProject(projectId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (name: string) => api.projects.rename(projectId, { name }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: queryKeys.projectContext(projectId) })
      void client.invalidateQueries({ queryKey: queryKeys.projects })
    },
  })
}

export function useDeleteProject() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (projectId: string) => api.projects.delete(projectId),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: queryKeys.projects })
    },
  })
}
