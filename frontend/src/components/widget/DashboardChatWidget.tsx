'use client'

import { useState, useEffect } from 'react'
import { getDashboardBotId } from '@/lib/dashboard-bot'
import ChatWidget from './ChatWidget'

/**
 * Floating chat widget for dashboard and home page.
 * Uses the bot selected in Settings (or NEXT_PUBLIC_DASHBOARD_BOT_ID).
 * Re-renders when the dashboard bot is changed in Settings.
 */
export default function DashboardChatWidget() {
  const [botId, setBotId] = useState<string | undefined>(() => getDashboardBotId())

  useEffect(() => {
    const onChanged = () => setBotId(getDashboardBotId())
    window.addEventListener('dashboard-bot-changed', onChanged)
    return () => window.removeEventListener('dashboard-bot-changed', onChanged)
  }, [])

  return <ChatWidget botId={botId} />
}
