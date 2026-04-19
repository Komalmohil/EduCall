/**
 * Defaults for local development when NEXT_PUBLIC_* is unset or empty.
 * next.config.js also injects these so the browser bundle resolves the API origin.
 */
export const DEFAULT_PUBLIC_API_URL = 'http://127.0.0.1:8000'

export function getPublicApiUrl(): string {
  const v = process.env.NEXT_PUBLIC_API_URL
  if (typeof v === 'string' && v.trim()) return v.trim()
  return DEFAULT_PUBLIC_API_URL
}

export function getPublicWsUrl(): string {
  const v = process.env.NEXT_PUBLIC_WS_URL
  if (typeof v === 'string' && v.trim()) return v.trim()
  return getPublicApiUrl().replace(/^http/, 'ws')
}
