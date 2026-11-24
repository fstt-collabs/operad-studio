import { useEffect, useState } from 'react'
import { ApiError, api } from '../api/client'
import type { ArtifactInfo, DataFileInfo, PipelineInfo, ProjectContext, RunStatus, RunSummary } from '../api/types'
import {
  ArrowUpRightIcon,
  FileTextIcon,
  GraphIcon,
  PackageIcon,
  PlayIcon,
  RefreshIcon,
} from '../components/icons'

type ProjectDetailViewProps = {
  projectId: string
}

function formatBytes(bytes: number): string {
  if (bytes <= 0) return '0 B'
  const k = 1024
  const sizes = ['B', 'KB', 'MB', 'GB', 'TB']
  const i = Math.floor(Math.log(bytes) / Math.log(k))
  const value = bytes / Math.pow(k, i)
  return `${value.toFixed(value >= 10 || i === 0 ? 0 : 1)} ${sizes[i]}`
}

function formatDate(iso: string | null): string {
  if (!iso) return '—'
  try {
    return new Date(iso).toLocaleDateString(undefined, {
      year: 'numeric',
      month: 'short',
      day: 'numeric',
    })
  } catch {
    return iso
  }
}

function formatDateTime(iso: string | null): string {
  if (!iso) return '—'
  try {
    return new Date(iso).toLocaleString(undefined, {
      year: 'numeric',
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    })
  } catch {
    return iso
  }
}

function formatDuration(startedAt: string | null, finishedAt: string | null): string {
  if (!startedAt) return '—'
  try {
    const start = new Date(startedAt).getTime()
    const end = finishedAt ? new Date(finishedAt).getTime() : Date.now()
    const diffSec = Math.max(0, Math.floor((end - start) / 1000))
    if (diffSec < 60) return `${diffSec}s`
    const minutes = Math.floor(diffSec / 60)
    const seconds = diffSec % 60
    return `${minutes}m ${seconds}s`
  } catch {
    return '—'
  }
}

function RunStatusBadge({ status }: { status: RunStatus }) {
  return <span className={`run-status-badge status-${status}`}>{status}</span>
}

export function ProjectDetailView({ projectId }: ProjectDetailViewProps) {
  const [context, setContext] = useState<ProjectContext | null>(null)
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [isNotFound, setIsNotFound] = useState(false)
  const [reloadToken, setReloadToken] = useState(0)

  useEffect(() => {
    let cancelled = false

    async function load() {
      try {
        const ctx = await api.projects.getContext(projectId)
        if (!cancelled) {
          setContext(ctx)
          setError(null)
          setIsNotFound(false)
        }
      } catch (err) {
        if (!cancelled) {
          if (err instanceof ApiError && err.status === 404) {
            setIsNotFound(true)
            setError(`Project "${projectId}" was not found.`)
          } else {
            setError(err instanceof Error ? err.message : 'Failed to load project workspace')
          }
        }
      } finally {
        if (!cancelled) {
          setLoading(false)
          setRefreshing(false)
        }
      }
    }

    void load()
    return () => {
      cancelled = true
    }
  }, [projectId, reloadToken])

  function handleRefresh() {
    setRefreshing(true)
    setReloadToken((prev) => prev + 1)
  }

  function handleRetry() {
    setLoading(true)
    setError(null)
    setIsNotFound(false)
    setReloadToken((prev) => prev + 1)
  }

  // 404 Not Found State
  if (isNotFound) {
    return (
      <div className="view-container">
        <header className="page-header">
          <span className="eyebrow">
            <a href="#/projects">Projects</a> / Not Found
          </span>
          <h1>Project Not Found</h1>
        </header>
        <div className="panel not-found-panel" role="alert">
          <div className="not-found-code">404</div>
          <h2>We couldn&apos;t find this project</h2>
          <p className="muted">
            The project with ID <code>{projectId}</code> does not exist or may have been deleted.
          </p>
          <div className="panel-actions">
            <a href="#/projects" className="btn btn-primary">
              &larr; Back to Projects
            </a>
          </div>
        </div>
      </div>
    )
  }

  // Initial Loading State
  if (loading && !context) {
    return (
      <div className="view-container">
        <header className="page-header">
          <span className="eyebrow">
            <a href="#/projects">Projects</a>
          </span>
          <h1>Loading workspace...</h1>
        </header>
        <div className="panel loading-panel" role="status" aria-live="polite">
          <RefreshIcon size={24} spinning />
          <p className="muted">Loading project context...</p>
        </div>
      </div>
    )
  }

  // Error State (Server / Network error)
  if (error && !context) {
    return (
      <div className="view-container">
        <header className="page-header">
          <span className="eyebrow">
            <a href="#/projects">Projects</a>
          </span>
          <h1>Failed to load project</h1>
        </header>
        <div className="panel panel-error" role="alert">
          <h2>Could not load project workspace</h2>
          <p>{error}</p>
          <div className="panel-actions">
            <button
              type="button"
              className="btn btn-primary"
              onClick={handleRetry}
            >
              Try Again
            </button>
            <a href="#/projects" className="btn btn-secondary">
              &larr; Back to projects
            </a>
          </div>
        </div>
      </div>
    )
  }

  if (!context) {
    return null
  }

  return (
    <div className="view-container">
      {/* Workspace Header */}
      <header className="page-header project-header">
        <div className="project-header-main">
          <span className="eyebrow">
            <a href="#/projects">Projects</a> / {context.project.name}
          </span>
          <div className="project-title-row">
            <h1>{context.project.name}</h1>
          </div>
          <p className="lede">
            Created on {formatDate(context.project.created_at)} &bull; ID: <code>{context.project.id}</code>
          </p>
        </div>
        <div className="project-header-actions">
          <button
            type="button"
            className="btn btn-secondary refresh-btn"
            onClick={handleRefresh}
            disabled={refreshing}
            title="Refresh workspace context"
            aria-label="Refresh workspace context"
          >
            <RefreshIcon size={16} spinning={refreshing} />
            <span>{refreshing ? 'Refreshing...' : 'Refresh'}</span>
          </button>
        </div>
      </header>

      {/* Summary Cards */}
      <div className="status-grid workspace-stats">
        <div className="status-card">
          <div className="status-card-head">
            <div className="status-icon">
              <GraphIcon size={18} />
            </div>
            <span className="count-badge">{context.pipelines.length}</span>
          </div>
          <h2>Pipelines</h2>
          <p>{context.pipelines.length} configured</p>
        </div>
        <div className="status-card">
          <div className="status-card-head">
            <div className="status-icon">
              <FileTextIcon size={18} />
            </div>
            <span className="count-badge">{context.data_files.length}</span>
          </div>
          <h2>Data Files</h2>
          <p>{context.data_files.length} uploaded</p>
        </div>
        <div className="status-card">
          <div className="status-card-head">
            <div className="status-icon">
              <PlayIcon size={18} />
            </div>
            <span className="count-badge">{context.runs.length}</span>
          </div>
          <h2>Runs</h2>
          <p>{context.runs.length} recorded</p>
        </div>
        <div className="status-card">
          <div className="status-card-head">
            <div className="status-icon">
              <PackageIcon size={18} />
            </div>
            <span className="count-badge">{context.artifacts.length}</span>
          </div>
          <h2>Artifacts</h2>
          <p>{context.artifacts.length} saved</p>
        </div>
      </div>

      {/* Workspace Sections Grid */}
      <div className="workspace-sections">
        {/* Section 1: Pipelines */}
        <section className="panel workspace-section" aria-labelledby="section-pipelines">
          <div className="workspace-section-header">
            <div className="workspace-section-title">
              <GraphIcon size={18} />
              <h2 id="section-pipelines">Pipelines</h2>
              <span className="count-badge">{context.pipelines.length}</span>
            </div>
          </div>

          {context.pipelines.length === 0 ? (
            <div className="workspace-empty-state">
              <p className="empty-title">No pipelines configured</p>
              <p className="empty-desc">
                Pipelines define DAG workflows connecting data loaders, transformers, and model blocks.
              </p>
            </div>
          ) : (
            <div className="table-wrapper">
              <table className="workspace-table">
                <thead>
                  <tr>
                    <th scope="col">Name</th>
                    <th scope="col">Last Updated</th>
                    <th scope="col" className="table-col-action">Action</th>
                  </tr>
                </thead>
                <tbody>
                  {context.pipelines.map((pipeline: PipelineInfo) => (
                    <tr key={pipeline.id}>
                      <td className="table-cell-primary">
                        <a
                          href={`#/projects/${context.project.id}/pipelines/${pipeline.id}`}
                          className="table-link"
                        >
                          {pipeline.name}
                        </a>
                      </td>
                      <td className="muted">{formatDateTime(pipeline.updated_at)}</td>
                      <td className="table-col-action">
                        <a
                          href={`#/projects/${context.project.id}/pipelines/${pipeline.id}`}
                          className="btn btn-secondary btn-sm"
                        >
                          <span>Canvas</span>
                          <ArrowUpRightIcon size={14} />
                        </a>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {/* Section 2: Data Files */}
        <section className="panel workspace-section" aria-labelledby="section-data-files">
          <div className="workspace-section-header">
            <div className="workspace-section-title">
              <FileTextIcon size={18} />
              <h2 id="section-data-files">Data Files</h2>
              <span className="count-badge">{context.data_files.length}</span>
            </div>
          </div>

          {context.data_files.length === 0 ? (
            <div className="workspace-empty-state">
              <p className="empty-title">No data files uploaded</p>
              <p className="empty-desc">
                Upload CSV, JSON, or Parquet datasets to supply tabular and structured data to pipelines.
              </p>
            </div>
          ) : (
            <div className="table-wrapper">
              <table className="workspace-table">
                <thead>
                  <tr>
                    <th scope="col">File Name</th>
                    <th scope="col">Size</th>
                    <th scope="col">Checksum</th>
                    <th scope="col">Uploaded</th>
                  </tr>
                </thead>
                <tbody>
                  {context.data_files.map((file: DataFileInfo) => (
                    <tr key={file.id}>
                      <td className="table-cell-primary font-medium">{file.name}</td>
                      <td>{formatBytes(file.size)}</td>
                      <td>
                        <code title={file.checksum}>
                          {file.checksum.length > 12 ? `${file.checksum.slice(0, 12)}…` : file.checksum}
                        </code>
                      </td>
                      <td className="muted">{formatDateTime(file.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {/* Section 3: Runs */}
        <section className="panel workspace-section" aria-labelledby="section-runs">
          <div className="workspace-section-header">
            <div className="workspace-section-title">
              <PlayIcon size={18} />
              <h2 id="section-runs">Runs</h2>
              <span className="count-badge">{context.runs.length}</span>
            </div>
          </div>

          {context.runs.length === 0 ? (
            <div className="workspace-empty-state">
              <p className="empty-title">No runs recorded</p>
              <p className="empty-desc">
                Execute a pipeline to inspect execution progress, per-block metrics, outputs, and logs.
              </p>
            </div>
          ) : (
            <div className="table-wrapper">
              <table className="workspace-table">
                <thead>
                  <tr>
                    <th scope="col">Status</th>
                    <th scope="col">Pipeline</th>
                    <th scope="col">Started</th>
                    <th scope="col">Duration</th>
                    <th scope="col" className="table-col-action">Action</th>
                  </tr>
                </thead>
                <tbody>
                  {context.runs.map((run: RunSummary) => (
                    <tr key={run.id}>
                      <td>
                        <RunStatusBadge status={run.status} />
                      </td>
                      <td className="table-cell-primary font-medium">{run.pipeline}</td>
                      <td className="muted">{formatDateTime(run.started_at)}</td>
                      <td className="muted">{formatDuration(run.started_at, run.finished_at)}</td>
                      <td className="table-col-action">
                        <a
                          href={`#/projects/${context.project.id}/runs/${run.id}`}
                          className="btn btn-secondary btn-sm"
                        >
                          <span>Details</span>
                          <ArrowUpRightIcon size={14} />
                        </a>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {/* Section 4: Artifacts */}
        <section className="panel workspace-section" aria-labelledby="section-artifacts">
          <div className="workspace-section-header">
            <div className="workspace-section-title">
              <PackageIcon size={18} />
              <h2 id="section-artifacts">Artifacts</h2>
              <span className="count-badge">{context.artifacts.length}</span>
            </div>
          </div>

          {context.artifacts.length === 0 ? (
            <div className="workspace-empty-state">
              <p className="empty-title">No artifacts saved</p>
              <p className="empty-desc">
                Trained models, evaluation plots, and serialized metrics produced by blocks will appear here.
              </p>
            </div>
          ) : (
            <div className="table-wrapper">
              <table className="workspace-table">
                <thead>
                  <tr>
                    <th scope="col">Kind</th>
                    <th scope="col">Block</th>
                    <th scope="col">Size</th>
                    <th scope="col">Checksum</th>
                    <th scope="col">Run</th>
                  </tr>
                </thead>
                <tbody>
                  {context.artifacts.map((artifact: ArtifactInfo) => (
                    <tr key={artifact.id}>
                      <td>
                        <span className={`artifact-kind-badge kind-${artifact.kind}`}>
                          {artifact.kind}
                        </span>
                      </td>
                      <td className="font-medium">
                        <code>{artifact.block}</code>
                      </td>
                      <td>{formatBytes(artifact.size)}</td>
                      <td>
                        <code title={artifact.checksum}>
                          {artifact.checksum.length > 10 ? `${artifact.checksum.slice(0, 10)}…` : artifact.checksum}
                        </code>
                      </td>
                      <td className="muted">
                        {artifact.run_id ? (
                          <a
                            href={`#/projects/${context.project.id}/runs/${artifact.run_id}`}
                            className="table-link"
                          >
                            {artifact.run_id.length > 8 ? `${artifact.run_id.slice(0, 8)}…` : artifact.run_id}
                          </a>
                        ) : (
                          '—'
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </div>
  )
}
