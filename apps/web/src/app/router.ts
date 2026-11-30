import { useEffect, useState } from 'react'
import type { BottomTab } from '../components/workspace/types'

export type Route =
  | { name: 'projects' }
  | {
      name: 'workspace'
      projectId: string
      pipelineId?: string
      runId?: string
      bottomTab?: BottomTab
    }
  | { name: 'not-found' }

export function parseHash(hash: string): Route {
  const [path = '', query = ''] = hash.replace(/^#\/?/, '').split('?')
  const clean = path.replace(/\/+$/, '').trim()
  const params = new URLSearchParams(query)
  if (!clean || clean === 'projects') {
    return { name: 'projects' }
  }

  let parts: string[]
  try {
    parts = clean.split('/').map((part) => decodeURIComponent(part))
  } catch {
    return { name: 'not-found' }
  }

  if (parts[0] === 'projects' && parts.length >= 2 && parts[1]) {
    const bottom = params.get('bottom')
    return {
      name: 'workspace',
      projectId: parts[1],
      pipelineId: params.get('pipeline') ?? undefined,
      runId: params.get('run') ?? undefined,
      bottomTab: bottom === 'timeline' || bottom === 'preview' || bottom === 'issues' ? bottom : undefined,
    }
  }

  return { name: 'not-found' }
}

export function navigate(to: string): void {
  window.location.hash = to.startsWith('#') ? to : `#${to}`
}

export function useRoute(): Route {
  const [route, setRoute] = useState<Route>(() => parseHash(window.location.hash))

  useEffect(() => {
    const handleHashChange = () => setRoute(parseHash(window.location.hash))
    window.addEventListener('hashchange', handleHashChange)
    return () => window.removeEventListener('hashchange', handleHashChange)
  }, [])

  return route
}
