import { useQuery } from '@tanstack/react-query'
import { api } from '@/api/client'

export const settingsQueryKey = ['app-settings'] as const

export function useAppSettings() {
  return useQuery({
    queryKey: settingsQueryKey,
    queryFn: api.settings.get,
    staleTime: Infinity,
    meta: { silent: true },
  })
}
