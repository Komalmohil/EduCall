/**
 * Parse a date string from the API as UTC, then display in user's local time.
 * Backend sends UTC (Python isoformat() or PostgreSQL) often without 'Z'; we normalize so JS parses as UTC.
 */
export function parseAsUtc(dateStr: string | null | undefined): Date | null {
  if (!dateStr) return null
  let s = String(dateStr).trim()
  if (!s) return null
  // Normalize "YYYY-MM-DD HH:MM..." to "YYYY-MM-DDTHH:MM..." so JS parses consistently as UTC when we add Z
  if (/^\d{4}-\d{2}-\d{2}\s\d/.test(s)) s = s.replace(/\s/, 'T')
  const hasTz = /Z|[+-]\d{2}:?\d{2}$/.test(s)
  const iso = hasTz ? s : s + 'Z'
  const d = new Date(iso)
  return isNaN(d.getTime()) ? null : d
}

/**
 * Format date + time in user's local timezone (browser/PC settings).
 */
export function formatDateTime(dateStr: string | null | undefined): string {
  const d = parseAsUtc(dateStr)
  if (!d) return '—'
  return d.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

/**
 * Format date (with optional time) in user's local timezone.
 */
export function formatDate(dateStr: string | null | undefined): string {
  const d = parseAsUtc(dateStr)
  if (!d) return '—'
  return d.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

/**
 * Format time only in user's local timezone.
 */
export function formatTimeOnly(dateStr: string | null | undefined): string {
  const d = parseAsUtc(dateStr)
  if (!d) return '—'
  return d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })
}

/**
 * Relative time (e.g. "Just now", "5m ago") or local date if older. Uses user's local time.
 */
export function formatRelativeTime(dateStr: string | null | undefined): string {
  const d = parseAsUtc(dateStr)
  if (!d) return '—'
  const now = new Date()
  const diffSec = Math.floor((now.getTime() - d.getTime()) / 1000)
  if (diffSec < 60) return 'Just now'
  if (diffSec < 3600) return `${Math.floor(diffSec / 60)}m ago`
  if (diffSec < 86400) return `${Math.floor(diffSec / 3600)}h ago`
  return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })
}