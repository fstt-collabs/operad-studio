import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from './client'
import { queryKeys } from './keys'
import type {
  CreateDataFileRequest,
  CreatePipelineRequest,
  PipelineDetail,
  RunDetail,
} from './types'

export function useProjects() {
  return useQuery({
    queryKey: queryKeys.projects,
    queryFn: () => api.projects.list(),
    meta: { errorMessage: 'Could not load projects.' },
  })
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

export function useProjectContext(projectId: string) {
  return useQuery({
    queryKey: queryKeys.projectContext(projectId),
    queryFn: () => api.projects.getContext(projectId),
    enabled: projectId.length > 0,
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
    meta: { errorMessage: 'Could not load the pipeline.' },
  })
}

export function useRun(runId: string | null) {
  return useQuery({
    queryKey: queryKeys.run(runId ?? ''),
    queryFn: () => api.runs.get(runId as string),
    enabled: runId !== null,
    meta: { errorMessage: 'Could not load the run.' },
    refetchInterval: (query) => {
      const status = (query.state.data as RunDetail | undefined)?.status
      return status === 'pending' || status === 'running' ? 1000 : false
    },
  })
}

export function useSavePipeline(projectId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: async ({ id, data }: { id: string | null; data: CreatePipelineRequest }): Promise<PipelineDetail> => {
      if (id) return api.pipelines.update(id, data)
      const created = await api.pipelines.create(projectId, data)
      client.setQueryData(queryKeys.pipeline(created.id), created)
      return created
    },
    onSuccess: (saved) => {
      void client.invalidateQueries({ queryKey: queryKeys.projectContext(projectId) })
      void client.invalidateQueries({ queryKey: queryKeys.pipeline(saved.id) })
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
    mutationFn: api.runs.start,
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: queryKeys.projectContext(projectId) })
    },
  })
}

export function useCancelRun(projectId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (runId: string) => api.runs.cancel(runId),
    onSuccess: (summary) => {
      void client.invalidateQueries({ queryKey: queryKeys.projectContext(projectId) })
      void client.invalidateQueries({ queryKey: queryKeys.run(summary.id) })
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
