import { ChevronDown, ChevronUp, CircleX, Download, Eye, History, ListOrdered, RotateCcw, ScrollText, Square, TriangleAlert, X, type LucideIcon } from 'lucide-react'
import { ContentPreview } from '@/components/common/ContentPreview'
import { CountPill } from '@/components/common/CountPill'
import { EmptyState } from '@/components/common/EmptyState'
import { GroupHeading } from '@/components/common/GroupHeading'
import { StatusText } from '@/components/common/StatusText'
import { Button, buttonVariants } from '@/components/ui/button'
import { ScrollArea } from '@/components/ui/scroll-area'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import type { RunDetail, ValidationIssue } from '@/api/types'
import { api } from '@/api/client'
import { cn } from '@/lib/utils'
import type { BottomTab, PreviewTarget } from '@/components/workspace/types'
import { IssueList, ValidationEmpty } from '@/components/workspace/IssueList'
import { RunLog } from '@/components/workspace/run-output/RunLog'
import { RunProgress } from '@/components/workspace/run-output/RunProgress'
import { RunTimeline } from '@/components/workspace/run-output/RunTimeline'

export const BottomPanel = memo(function BottomPanel({ tab, onTabChange, run, running, cancelling, onCancelRun, live, preview, issues, validating, validationError, collapsed, onToggle, onClose, onFocusIssue, canFocusRunBlock, snapshotReady, snapshotLoadError, rerunning, onOpenSnapshot, onRerunSnapshot }: {
  tab: BottomTab
  onTabChange: (tab: BottomTab) => void
  run: RunDetail | null
  running: boolean
  cancelling: boolean
  onCancelRun: () => void
  live: boolean
  preview: PreviewTarget
  issues: ValidationIssue[]
  validating: boolean
  validationError: string | null
  collapsed: boolean
  onToggle: () => void
  onClose: () => void
  onFocusIssue: (issue: ValidationIssue) => void
  canFocusRunBlock: (block: string) => boolean
  snapshotReady: boolean
  snapshotLoadError: boolean
  rerunning: boolean
  onOpenSnapshot: () => void
  onRerunSnapshot: () => void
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
      className={cn(
        'flex-none flex-col gap-0 rounded-none border-t border-border bg-card',
        collapsed ? 'h-auto' : 'h-(--ws-bottom)',
      )}
      aria-label="Issues and run output"
    >
      <div className="flex min-h-9 flex-wrap items-center justify-between gap-x-2 gap-y-1 border-b border-border px-2 py-1">
        <TabsList variant="line" className="h-auto gap-0.5 p-0">
          {tabs.map(({ id, label, icon: Icon }) => (
            <TabsTrigger
              key={id}
              value={id}
              className="h-auto gap-1.5 rounded-t-md px-2.5 py-1.5 text-xs leading-tight font-medium [&>svg]:opacity-70 data-[active]:[&>svg]:text-primary data-[active]:[&>svg]:opacity-100"
            >
              <Icon aria-hidden className="size-3.5" />
              <span>{label}</span>
              {id === 'issues' && issues.length > 0 && (
                <span className="ml-0.5 inline-flex items-center gap-0.5">
                  {errors > 0 && (
                    <CountPill tone="error" title={`${errors} errors`}>
                      <CircleX aria-hidden className="size-3 shrink-0" />
                      <span>{errors}</span>
                    </CountPill>
                  )}
                  {warnings > 0 && (
                    <CountPill tone="warning" title={`${warnings} warnings`}>
                      <TriangleAlert aria-hidden className="size-3 shrink-0" />
                      <span>{warnings}</span>
                    </CountPill>
                  )}
                </span>
              )}
              {id === 'preview' && preview && <span className="size-1.5 rounded-full bg-primary" aria-hidden />}
            </TabsTrigger>
          ))}
        </TabsList>
        <div className="ml-auto flex flex-wrap items-center gap-1">
          {tab === 'logs' && run && (snapshotReady || snapshotLoadError) && (
            <>
              {snapshotLoadError && <span className="mr-1 text-xs text-destructive">Snapshot unavailable</span>}
              <Button
                size="xs"
                variant="ghost"
                aria-label="Reopen snapshot"
                title="Reopen snapshot"
                disabled={!snapshotReady}
                onClick={onOpenSnapshot}
              >
                <History aria-hidden />
                <span className="max-[599px]:sr-only">Reopen</span>
              </Button>
              <Button
                size="xs"
                variant="ghost"
                aria-label="Rerun snapshot"
                title="Rerun snapshot"
                disabled={!snapshotReady || running || rerunning}
                onClick={onRerunSnapshot}
              >
                <RotateCcw aria-hidden />
                <span className="max-[599px]:sr-only">{rerunning ? 'Starting…' : 'Rerun'}</span>
              </Button>
              <span aria-hidden className="mx-1 h-4 border-l border-border" />
            </>
          )}
          {run && (running || run.status === 'succeeded' || run.status === 'failed' || run.status === 'cancelled') && (
            <RunIndicator run={run} running={running} />
          )}
          {run && running && (
            <Button key={run.id} size="xs" variant="outline" onClick={onCancelRun} disabled={cancelling} aria-busy={cancelling}>
              <Square aria-hidden />
              {cancelling ? 'Cancelling…' : 'Cancel run'}
            </Button>
          )}
          <Button size="icon-xs" variant="ghost" onClick={onToggle} aria-label={collapsed ? 'Expand output' : 'Collapse output'}>
            {collapsed ? <ChevronUp /> : <ChevronDown />}
          </Button>
          <Button size="icon-xs" variant="ghost" onClick={onClose} aria-label="Hide output">
            <X />
          </Button>
        </div>
      </div>
      {!collapsed && (
        <div className="flex min-h-0 flex-1 flex-col px-2.5 py-1.5">
          <TabsContent value="issues" className="min-h-0">
            <ScrollArea className="h-full">
              <IssuesPanel issues={issues} validating={validating} validationError={validationError} onFocusIssue={onFocusIssue} />
            </ScrollArea>
          </TabsContent>
          <TabsContent value="logs" className="min-h-0 overflow-hidden">
            <RunLog key={run?.id ?? 'none'} run={run} running={running} live={live} />
          </TabsContent>
          <TabsContent value="timeline" className="min-h-0">
            <ScrollArea className="h-full">
              <RunTimeline run={run} canFocusRunBlock={canFocusRunBlock} onFocusIssue={onFocusIssue} />
            </ScrollArea>
          </TabsContent>
          <TabsContent value="preview" className="flex min-h-0 flex-col overflow-clip">
            {preview?.kind === 'artifact' && !preview.pruned && preview.artifactKind === 'dataset.export' && (
              <div className="flex shrink-0 items-center justify-between gap-2 pb-1">
                <span className="truncate text-xs text-muted-foreground">{preview.name}</span>
                <a
                  className={buttonVariants({ variant: 'ghost', size: 'xs' })}
                  href={api.artifacts.getContentUrl(preview.id)}
                  download={preview.name}
                >
                  <Download aria-hidden /> Download
                </a>
              </div>
            )}
            <div className="min-h-0 flex-1">
              <ContentPreview target={preview} className="max-h-full" />
            </div>
          </TabsContent>
        </div>
      )}
    </Tabs>
  )
})

function RunIndicator({ run, running }: { run: RunDetail; running: boolean }) {
  const done = run.blocks.filter((block) =>
    ['succeeded', 'failed', 'skipped', 'cancelled'].includes(block.status),
  ).length
  const total = run.blocks.length
  return (
    <span className="flex items-center gap-1.5 rounded-full bg-muted px-2 py-0.5 text-[.65rem] leading-none tracking-wide uppercase">
      <StatusText status={run.status} className="text-[.65rem] uppercase">
        {run.status === 'pending' ? 'queued' : run.status}
      </StatusText>
      {run.status !== 'pending' && <span className="tabular-nums text-muted-foreground">{done}/{total}</span>}
      {running && run.status === 'running' && <RunProgress status={run.status} done={done} total={total} className="ml-0.5 w-12" />}
    </span>
  )
}

function IssuesPanel({ issues, validating, validationError, onFocusIssue }: {
  issues: ValidationIssue[]
  validating: boolean
  validationError: string | null
  onFocusIssue: (issue: ValidationIssue) => void
}) {
  if (validating) return <EmptyState variant="inline" description="Checking pipeline…" />
  if (validationError) return <EmptyState variant="inline" description={`Could not check pipeline: ${validationError}`} />
  if (issues.length === 0) return <ValidationEmpty />
  const errors = issues.filter((issue) => issue.severity === 'error')
  const warnings = issues.filter((issue) => issue.severity === 'warning')
  return (
    <div className="flex flex-col gap-2">
      {errors.length > 0 && (
        <section>
          <GroupHeading count={errors.length}>Errors</GroupHeading>
          <IssueList issues={errors} onSelect={onFocusIssue} />
        </section>
      )}
      {warnings.length > 0 && (
        <section>
          <GroupHeading count={warnings.length}>Warnings</GroupHeading>
          <IssueList issues={warnings} onSelect={onFocusIssue} />
        </section>
      )}
    </div>
  )
}
import { memo } from 'react'
