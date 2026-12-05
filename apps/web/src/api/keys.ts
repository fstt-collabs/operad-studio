export const queryKeys = {
  projects: ['projects'] as const,
  projectContext: (projectId: string) => ['project', projectId, 'context'] as const,
  blocks: ['blocks'] as const,
  block: (blockId: string) => ['block', blockId] as const,
  pipeline: (pipelineId: string) => ['pipeline', pipelineId] as const,
  run: (runId: string) => ['run', runId] as const,
  runSnapshot: (runId: string) => ['run', runId, 'snapshot'] as const,
}
