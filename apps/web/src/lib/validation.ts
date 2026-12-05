import type { ValidationIssue, ValidationReport } from '../api/types'

export const INVALID_BLOCK_CONFIG = 'invalid_block_config'

type RunDecision =
  | { kind: 'blocked'; issues: ValidationIssue[]; saveDraft: boolean }
  | { kind: 'warning'; issues: ValidationIssue[] }
  | { kind: 'run' }

export async function checkRun(
  validate: () => Promise<ValidationReport>,
  saveFirst: boolean,
): Promise<RunDecision> {
  const { issues } = await validate()

  const blocking = issues.filter((issue) => issue.severity === 'error')
  if (blocking.length > 0) {
    return {
      kind: 'blocked',
      issues: blocking,
      saveDraft: saveFirst && blocking.every((issue) => issue.code === INVALID_BLOCK_CONFIG),
    }
  }
  const warnings = issues.filter((issue) => issue.severity === 'warning')
  return warnings.length > 0 ? { kind: 'warning', issues: warnings } : { kind: 'run' }
}

export function issueText(issue: ValidationIssue): string {
  const port = issue.port ? `${issue.side === 'output' ? 'out' : 'in'}:${issue.port}` : null
  const location = port ?? issue.field_path?.join('.')
  return location ? `${issue.message} (${location})` : issue.message
}
