import type { ValidationIssue } from '../api/types'

export function issueText(issue: ValidationIssue): string {
  const port = issue.port ? `${issue.side === 'output' ? 'out' : 'in'}:${issue.port}` : null
  return port ? `${issue.message} (${port})` : issue.message
}

/** Stable identity for an issue so repeated validation runs don't repeat its toast. */
export function issueSignature(issue: ValidationIssue): string {
  return [issue.code, issue.severity, issue.block ?? '', issue.port ?? '', issue.side ?? '', issue.message].join('|')
}
