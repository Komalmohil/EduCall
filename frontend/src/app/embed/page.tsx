'use client'

import { useEffect } from 'react'
import { useSearchParams } from 'next/navigation'
import ChatWidget from '@/components/widget/ChatWidget'
import { toWebSocketBaseUrl } from '@/lib/websocket'

/**
 * Public embed page for the chatbot widget.
 * Loaded in an iframe with ?bot=BOT_ID so chat and voice use that bot's knowledge base.
 * Optional: ?ws= or ?backend= URL so the widget connects to your backend (use when embed
 * is on another domain, e.g. ngrok or customer site).
 */
export default function EmbedPage() {
  const searchParams = useSearchParams()
  const botId = searchParams.get('bot') || undefined
  const wsParam = searchParams.get('ws') || searchParams.get('backend')
  const wsUrlOverride = wsParam ? toWebSocketBaseUrl(wsParam) : undefined

  useEffect(() => {
    console.log('[embed] env + params', {
      origin: window.location.origin,
      botId,
      wsParam,
      wsUrlOverride,
      NEXT_PUBLIC_APP_URL: process.env.NEXT_PUBLIC_APP_URL || '(empty)',
      NEXT_PUBLIC_API_URL: process.env.NEXT_PUBLIC_API_URL || '(empty)',
      NEXT_PUBLIC_WS_URL: process.env.NEXT_PUBLIC_WS_URL || '(empty)',
    })
  }, [botId, wsParam, wsUrlOverride])

  return (
    <div className="min-h-screen bg-transparent">
      <ChatWidget botId={botId} embedMode wsUrlOverride={wsUrlOverride} />
    </div>
  )
}
