import { useQueries } from '@tanstack/react-query'
import { useMemo } from 'react'
import { api } from '@/api/client'
import type { DataFileInfo, PipelineDefinition } from '@/api/types'
import { planInputSchemas, readColumnSchemas, type ColumnSource } from '@/lib/columns'

export function useUpstreamColumns(definition: PipelineDefinition, blockId: string | undefined, files: DataFileInfo[]) {
  const plans = useMemo(() => blockId ? planInputSchemas(definition, blockId, files) : new Map(), [definition, blockId, files])
  const uniqueSources = new Map<string, ColumnSource>()
  for (const plan of plans.values()) {
    for (const source of plan.sources) uniqueSources.set(source.key, source)
  }
  const sources = [...uniqueSources.values()]
  const queries = useQueries({
    queries: sources.map((source) => ({
      queryKey: ['data-file-columns', source.key] as const,
      queryFn: ({ signal }: { signal: AbortSignal }) => api.dataFiles.columns(source.file.id, source.loader, signal),
      staleTime: 5 * 60_000,
      retry: false,
    })),
  })
  const byKey = new Map(sources.map((source, index) => [source.key, queries[index]?.data]))
  return readColumnSchemas(plans, (source) => byKey.get(source.key))
}
