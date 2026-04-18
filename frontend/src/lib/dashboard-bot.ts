const STORAGE_KEY = 'dashboard_bot_id'

/** Bot ID for the dashboard floating chat. localStorage override first, then env. */
export function getDashboardBotId(): string | undefined {
  if (typeof window === 'undefined') {
    return process.env.NEXT_PUBLIC_DASHBOARD_BOT_ID || undefined
  }
  const stored = localStorage.getItem(STORAGE_KEY)
  if (stored && stored.trim() !== '') return stored.trim()
  return process.env.NEXT_PUBLIC_DASHBOARD_BOT_ID || undefined
}

export function setDashboardBotId(botId: string | null): void {
  if (typeof window === 'undefined') return
  if (botId === null || botId.trim() === '') {
    localStorage.removeItem(STORAGE_KEY)
  } else {
    localStorage.setItem(STORAGE_KEY, botId.trim())
  }
  window.dispatchEvent(new Event('dashboard-bot-changed'))
}