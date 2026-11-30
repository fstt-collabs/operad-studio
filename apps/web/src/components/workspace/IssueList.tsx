import { CircleCheck, TriangleAlert } from 'lucide-react'
import type { ValidationIssue } from '../../api/types'
import { issueText } from '../../lib/validation'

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
    <ul className="ws-issue-list">
      {issues.map((issue, index) => (
        <li key={`${issue.code}-${issue.block ?? 'pipeline'}-${issue.port ?? ''}-${index}`}>
          {onSelect ? (
            <button type="button" onClick={() => onSelect(issue)} disabled={!issue.block} title={issue.block ? `Go to ${issue.block}` : undefined}>
              <IssueIcon severity={issue.severity} />
              <span>{issueText(issue)}</span>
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
    <p className="ws-validation-ok">
      <CircleCheck aria-hidden size={15} className="icon-align" /> Pipeline is ready to save.
    </p>
  )
}
