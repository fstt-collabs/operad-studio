import type { ValidationIssue } from '../api/types'

export const INVALID_BLOCK_CONFIG = 'invalid_block_config'

export function issueText(issue: ValidationIssue): string {
  const port = issue.port ? `${issue.side === 'output' ? 'out' : 'in'}:${issue.port}` : null
  const location = port ?? issue.field_path?.join('.')
  return location ? `${issue.message} (${location})` : issue.message
}
