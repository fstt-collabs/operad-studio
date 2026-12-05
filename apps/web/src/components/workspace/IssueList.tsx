import { CircleCheck, TriangleAlert } from 'lucide-react'
import type { ValidationIssue } from '@/api/types'
import { EmptyState } from '@/components/common/EmptyState'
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
      {issues.map((issue, index) => (
        <li key={`${issue.code}-${issue.block ?? 'pipeline'}-${issue.port ?? ''}-${index}`} className="flex items-start gap-1.5 break-words hover:text-foreground">
          {onSelect ? (
            <button
              type="button"
              className="flex items-start gap-1.5 text-left disabled:cursor-default"
              onClick={() => onSelect(issue)}
              disabled={!issue.block}
              title={issue.block ? `Go to ${issue.block}` : undefined}
            >
              <IssueIcon severity={issue.severity} />
              <span>
                {issue.code === INVALID_BLOCK_CONFIG && issue.block && <strong>{issue.block}: </strong>}
                {issueText(issue)}
              </span>
            </button>
          ) : (
            <>
              <IssueIcon severity={issue.severity} />
              <span>{issueText(issue)}</span>
            </>
          )}
        </li>
      ))}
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
