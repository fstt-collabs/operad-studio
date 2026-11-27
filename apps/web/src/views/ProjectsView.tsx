import { useEffect, useState } from 'react'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { api } from '../api/client'
import type { ProjectInfo } from '../api/types'
import { LayersIcon } from '../components/icons'

export function ProjectsView() {
  const [projects, setProjects] = useState<ProjectInfo[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    async function load() {
      try {
        setLoading(true)
        const list = await api.projects.list()
        if (!cancelled) {
          setProjects(list)
          setError(null)
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : 'Failed to load projects')
        }
      } finally {
        if (!cancelled) setLoading(false)
      }
    }
    void load()
    return () => {
      cancelled = true
    }
  }, [])

  return (
    <div className="view-container">
      <header className="page-header">
        <h1>Projects</h1>
        <p className="lede">
          Create and open local projects. Each project holds data files, pipelines, runs, and fitted
          model artifacts.
        </p>
      </header>

      {loading && (
        <Card role="status">
          <CardContent className="text-sm text-muted-foreground">Loading projects...</CardContent>
        </Card>
      )}

      {error && (
        <Alert variant="destructive">
          <AlertTitle><h2>Could not load projects</h2></AlertTitle>
          <AlertDescription className="wrap-anywhere">{error}</AlertDescription>
        </Alert>
      )}

      {!loading && !error && projects.length === 0 && (
        <Card className="py-12 text-center">
          <CardHeader className="justify-items-center gap-3">
            <span className="grid size-12 place-items-center rounded-lg bg-accent text-accent-foreground">
              <LayersIcon />
            </span>
            <CardTitle><h2>No projects yet</h2></CardTitle>
            <CardDescription>Project creation will be available in an upcoming update.</CardDescription>
          </CardHeader>
        </Card>
      )}

      {!loading && !error && projects.length > 0 && (
        <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,17rem),1fr))] gap-4">
          {projects.map((p) => (
            <a key={p.id} href={`#/projects/${p.id}`} className="group rounded-xl">
              <Card className="h-full transition-colors group-hover:border-ring">
                <CardHeader className="wrap-anywhere">
                  <CardTitle><h2>{p.name}</h2></CardTitle>
                  <CardDescription>Created {new Date(p.created_at).toLocaleDateString()}</CardDescription>
                </CardHeader>
              </Card>
            </a>
          ))}
        </div>
      )}
    </div>
  )
}
