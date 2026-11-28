import { useEffect, useState } from 'react'

export type Route =
  | { name: 'projects' }
  | { name: 'project-detail'; projectId: string; section: string }
  | { name: 'pipeline-editor'; projectId: string; pipelineId: string; runId?: string }
  | { name: 'runs'; projectId: string }
  | { name: 'run-detail'; projectId: string; runId: string }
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
    // A malformed percent-escape is not a valid route.
    return { name: 'not-found' }
  }

  // #/projects/:id
  if (parts.length === 2 && parts[0] === 'projects' && parts[1]) {
    const section = params.get('section') ?? 'pipelines'
    return { name: 'project-detail', projectId: parts[1], section: ['files', 'runs', 'artifacts'].includes(section) ? section : 'pipelines' }
  }

  // #/projects/:id/pipelines/:pipelineId
  if (
    parts.length === 4 &&
    parts[0] === 'projects' &&
    parts[1] &&
    parts[2] === 'pipelines' &&
    parts[3]
  ) {
    return {
      name: 'pipeline-editor',
      projectId: parts[1],
      pipelineId: parts[3],
      runId: params.get('run') ?? undefined,
    }
  }

  // #/projects/:id/runs
  if (parts.length === 3 && parts[0] === 'projects' && parts[1] && parts[2] === 'runs') {
    return { name: 'runs', projectId: parts[1] }
  }

  // #/projects/:id/runs/:runId
  if (
    parts.length === 4 &&
    parts[0] === 'projects' &&
    parts[1] &&
    parts[2] === 'runs' &&
    parts[3]
  ) {
    return { name: 'run-detail', projectId: parts[1], runId: parts[3] }
  }

  return { name: 'not-found' }
}

export function navigate(to: string): void {
  window.location.hash = to.startsWith('#') ? to : `#${to}`
}

export function useRoute(): Route {
  const [route, setRoute] = useState<Route>(() => parseHash(window.location.hash))

  useEffect(() => {
    const handleHashChange = () => {
      setRoute(parseHash(window.location.hash))
    }
    window.addEventListener('hashchange', handleHashChange)
    return () => window.removeEventListener('hashchange', handleHashChange)
  }, [])

  return route
}
