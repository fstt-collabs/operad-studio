export const queryKeys = {
  projects: ['projects'] as const,
  projectContext: (projectId: string) => ['project', projectId, 'context'] as const,
  blocks: ['blocks'] as const,
  block: (blockId: string) => ['block', blockId] as const,
  pipeline: (pipelineId: string) => ['pipeline', pipelineId] as const,
  run: (runId: string) => ['run', runId] as const,
  runDefinition: (runId: string) => ['run', runId, 'definition'] as const,
}
