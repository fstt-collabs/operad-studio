export type RelativeStyle = 'compact' | 'day'

export function formatProjectName(name: string): string {
  return formatName(name) || 'Untitled project'
}

export function formatName(name: string): string {
  return name.replace(/\s*[\u00B7\u2022]+\s*/gu, ' ').trim()
}

function toDate(value: string): Date | null {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? null : date
}

/** Relative time. `compact` reads "5m ago"; `day` reads "today" / "N days ago". */
export function formatRelative(
  value: string | null | undefined,
  options: { style?: RelativeStyle; fallback?: string } = {},
): string {
  const { style = 'compact', fallback = '—' } = options
  if (!value) return fallback
  const date = toDate(value)
  if (!date) return fallback

  const elapsed = Date.now() - date.getTime()
  const minutes = Math.floor(elapsed / 60_000)

  if (style === 'day') {
    const days = Math.floor(elapsed / 86_400_000)
    if (days <= 0) return 'today'
    if (days === 1) return 'yesterday'
    if (days < 7) return `${days} days ago`
    return formatAbsolute(value)
  }

  if (minutes < 1) return 'Just now'
  if (minutes < 60) return `${minutes}m ago`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours}h ago`
  return `${Math.floor(hours / 24)}d ago`
}

export function formatAbsolute(value: string | null | undefined, fallback = 'unknown'): string {
  if (!value) return fallback
  const date = toDate(value)
  return date
    ? date.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })
    : fallback
}

export function formatDateTime(value: string | null | undefined, fallback = 'Date unavailable'): string {
  if (!value) return fallback
  const date = toDate(value)
  return date
    ? date.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
    : fallback
}

/** Seconds between two ISO timestamps, formatted like "12.3s". */
export function formatDuration(start: string, end: string | null | undefined, fallback = '—'): string {
  if (!end) return fallback
  const startDate = toDate(start)
  const endDate = toDate(end)
  if (!startDate || !endDate) return fallback
  return `${Math.max(0, (endDate.getTime() - startDate.getTime()) / 1000).toFixed(1)}s`
}

export function plural(count: number, noun: string): string {
  return `${noun}${count === 1 ? '' : 's'}`
}
