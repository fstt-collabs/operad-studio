import { ChevronDown, ChevronUp, CircleX, Eye, ListOrdered, ScrollText, TriangleAlert, X, type LucideIcon } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useContentPreview } from '../../lib/preview'
import type { RunDetail, ValidationIssue } from '../../api/types'
import type { BottomTab, PreviewTarget } from './types'
import { IssueList, ValidationEmpty } from './IssueList'
import { RunLog, RunTimeline } from './RunOutput'

export function BottomPanel({ tab, onTabChange, run, running, preview, issues, validating, collapsed, onToggle, onClose, onFocusIssue }: {
  tab: BottomTab
  onTabChange: (tab: BottomTab) => void
  run: RunDetail | null
  running: boolean
  preview: PreviewTarget
  issues: ValidationIssue[]
  validating: boolean
  collapsed: boolean
  onToggle: () => void
  onClose: () => void
  onFocusIssue: (issue: ValidationIssue) => void
}) {
  const tabs: Array<{ id: BottomTab; label: string; icon: LucideIcon }> = [
    { id: 'issues', label: 'Issues', icon: TriangleAlert },
    { id: 'logs', label: 'Logs', icon: ScrollText },
    { id: 'timeline', label: 'Timeline', icon: ListOrdered },
    { id: 'preview', label: 'Preview', icon: Eye },
  ]
  const errors = issues.filter((issue) => issue.severity === 'error').length
  const warnings = issues.length - errors
  return (
    <Tabs
      value={tab}
      onValueChange={(value) => onTabChange(value as BottomTab)}
      className={collapsed ? 'ws-bottom is-collapsed gap-0' : 'ws-bottom gap-0'}
      aria-label="Issues and run output"
    >
      <div className="ws-bottom-head">
        <TabsList variant="line" className="ws-bottom-tabs">
          {tabs.map(({ id, label, icon: Icon }) => (
            <TabsTrigger key={id} value={id} className="ws-bottom-tab">
              <Icon aria-hidden className="size-3.5" />
              <span>{label}</span>
              {id === 'issues' && issues.length > 0 && (
                <span className="ws-tab-count">
                  {errors > 0 && <span className="ws-tab-count-item bg-destructive/10 text-destructive" title={`${errors} errors`}><CircleX aria-hidden className="size-3 icon-align-tight" />{errors}</span>}
                  {warnings > 0 && <span className="ws-tab-count-item bg-warning/10 text-warning" title={`${warnings} warnings`}><TriangleAlert aria-hidden className="size-3 icon-align-tight" />{warnings}</span>}
                </span>
              )}
              {id === 'preview' && preview && <span className="ws-tab-dot" aria-hidden />}
            </TabsTrigger>
          ))}
        </TabsList>
        <div className="ws-bottom-actions">
          {running && <span className="ws-live">live</span>}
          <Button size="icon-xs" variant="ghost" onClick={onToggle} aria-label={collapsed ? 'Expand output' : 'Collapse output'}>
            {collapsed ? <ChevronUp /> : <ChevronDown />}
          </Button>
          <Button size="icon-xs" variant="ghost" onClick={onClose} aria-label="Hide output">
            <X />
          </Button>
        </div>
      </div>
      {!collapsed && (
        <div className="ws-bottom-body">
          <TabsContent value="issues">
            <IssuesPanel issues={issues} validating={validating} onFocusIssue={onFocusIssue} />
          </TabsContent>
          <TabsContent value="logs"><RunLog run={run} /></TabsContent>
          <TabsContent value="timeline"><RunTimeline run={run} /></TabsContent>
          <TabsContent value="preview"><Preview target={preview} /></TabsContent>
        </div>
      )}
    </Tabs>
  )
}

function IssuesPanel({ issues, validating, onFocusIssue }: {
  issues: ValidationIssue[]
  validating: boolean
  onFocusIssue: (issue: ValidationIssue) => void
}) {
  if (validating) return <p className="ws-empty">Checking pipeline…</p>
  if (issues.length === 0) return <ValidationEmpty />
  const errors = issues.filter((issue) => issue.severity === 'error')
  const warnings = issues.filter((issue) => issue.severity === 'warning')
  return (
    <div className="ws-issues-panel">
      {errors.length > 0 && (
        <section>
          <h3 className="ws-group-title">Errors {errors.length}</h3>
          <IssueList issues={errors} onSelect={onFocusIssue} />
        </section>
      )}
      {warnings.length > 0 && (
        <section>
          <h3 className="ws-group-title">Warnings {warnings.length}</h3>
          <IssueList issues={warnings} onSelect={onFocusIssue} />
        </section>
      )}
    </div>
  )
}

function Preview({ target }: { target: PreviewTarget }) {
  const { image, text, loading, truncated, error } = useContentPreview(target)
  if (!target) return <p className="ws-empty">Select a file or artifact to preview it here.</p>
  if (loading) return <p className="ws-empty">Loading preview…</p>
  if (error) return <p className="ws-empty">Preview unavailable.</p>
  if (image) return <img className="ws-preview-image" src={image} alt={`Preview of ${target.name}`} />
  if (text !== null) {
    return (
      <div className="ws-preview-wrap">
        <pre className="ws-code ws-preview-text">{text}</pre>
        {truncated && <p className="ws-meta">Preview truncated to the first 64 KB.</p>}
      </div>
    )
  }
  return <p className="ws-empty">This item has no text preview.</p>
}
