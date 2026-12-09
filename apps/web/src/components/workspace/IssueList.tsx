import { CircleCheck, Copy, TriangleAlert } from 'lucide-react'
import { toast } from 'sonner'
import type { ValidationIssue } from '@/api/types'
import { EmptyState } from '@/components/common/EmptyState'
import { Button } from '@/components/ui/button'
import { INVALID_BLOCK_CONFIG, issueText } from '@/lib/validation'

export function IssueIcon({ severity }: { severity: ValidationIssue['severity'] }) {
  return (
    <TriangleAlert
      aria-hidden
      size={14}
      className={`icon-align-first-line ${severity === 'error' ? 'text-destructive' : 'text-warning'}`}
    />
  )
}

export function IssueList({ issues, onSelect }: {
  issues: ValidationIssue[]
  onSelect?: (issue: ValidationIssue) => void
}) {
  return (
    <ul className="flex list-none flex-col gap-1.5 text-xs">
      {issues.map((issue, index) => {
        const message = issueText(issue)
        const block = issue.code === INVALID_BLOCK_CONFIG ? issue.block : undefined
        const content = (
          <>
            <IssueIcon severity={issue.severity} />
            <span className="min-w-0 break-words select-text">
              {block && <strong>{block}: </strong>}
              {message}
            </span>
          </>
        )
        return (
          <li key={`${issue.code}-${issue.block ?? 'pipeline'}-${issue.port ?? ''}-${index}`} className="flex items-start justify-between gap-1.5 hover:text-foreground">
            {onSelect && issue.block ? (
              <button
                type="button"
                className="flex min-w-0 items-start gap-1.5 text-left"
                onClick={() => onSelect(issue)}
                title={`Go to ${issue.block}`}
              >
                {content}
              </button>
            ) : (
              <div className="flex min-w-0 items-start gap-1.5">{content}</div>
            )}
            <Button
              type="button"
              variant="ghost"
              size="icon-xs"
              aria-label={`Copy ${issue.severity}: ${message}`}
              title="Copy issue"
              onClick={async () => {
                try {
                  await navigator.clipboard.writeText(block ? `${block}: ${message}` : message)
                  toast.success('Issue copied.')
                } catch {
                  toast.error('Could not copy the issue. Select the text to copy it.')
                }
              }}
            >
              <Copy aria-hidden />
            </Button>
          </li>
        )
      })}
    </ul>
  )
}

export function ValidationEmpty() {
  return (
    <EmptyState
      variant="inline"
      align="start"
      tone="success"
      icon={<CircleCheck aria-hidden size={15} className="icon-align" />}
      description="Pipeline is ready to save."
      className="gap-1.5 py-0 text-xs"
    />
  )
}
