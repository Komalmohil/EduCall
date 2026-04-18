export interface ChatMessage {
  id: string
  role: 'user' | 'assistant' | 'system'
  content: string
  sources?: any[]
  timestamp: Date
}

export interface WebSocketMessage {
  type: 'message' | 'message_chunk' | 'stream_end' | 'typing' | 'sources' | 'error' | 'state_change' | 'end' | 'escalation' | 'agent_joined' | 'agent_left' | 'agent_typing' | 'history'
  content?: string
  /** Streaming: incremental delta from the LLM (message_chunk only) */
  delta?: string
  role?: string
  sources?: any[]
  state?: string
  typing?: boolean
  reason?: string
  message?: string
  agent_name?: string
  sender_name?: string
  created_at?: string
  /** Message list when reconnecting (type === 'history') */
  messages?: Array<{ id?: string; role?: string; content?: string; created_at?: string }>
  /** True when backend reset session (tab closed / 2h inactive); history is empty */
  session_reset?: boolean
}

type MessageHandler = (message: WebSocketMessage) => void

/** Normalize http(s) URL to ws(s) for WebSocket base. */
export function toWebSocketBaseUrl(url: string): string {
  const u = url.trim().replace(/\/+$/, '')
  if (u.startsWith('https://')) return 'wss://' + u.slice(8).replace(/\/.*$/, '')
  if (u.startsWith('http://')) return 'ws://' + u.slice(7).replace(/\/.*$/, '')
  if (u.startsWith('wss://') || u.startsWith('ws://')) return u.replace(/\/.*$/, '')
  return u
}

/** Backend WebSocket origin (no path). Chat and browser voice use `/ws/...` on this host. */
export function resolveWebSocketBase(wsUrlOverride?: string | null): string {
  const o = wsUrlOverride != null ? String(wsUrlOverride).trim() : ''
  const envWsUrl = process.env.NEXT_PUBLIC_WS_URL || ''
  if (o !== '') {
    const resolvedOverride = toWebSocketBaseUrl(o)
    console.log('[ws] resolveWebSocketBase override', {
      input: o,
      resolved: resolvedOverride,
      envWsUrl: envWsUrl || '(empty)',
    })
    return resolvedOverride
  }
  const resolvedEnv = (envWsUrl || 'ws://localhost:8000').replace(/\/+$/, '')
  console.log('[ws] resolveWebSocketBase env/fallback', {
    envWsUrl: envWsUrl || '(empty)',
    resolved: resolvedEnv,
    usedFallback: envWsUrl === '',
  })
  return resolvedEnv
}

export class ChatWebSocket {
  private ws: WebSocket | null = null
  private sessionId: string
  private botId?: string
  private wsUrlOverride?: string
  private messageHandlers: MessageHandler[] = []
  private reconnectAttempts = 0
  private maxReconnectAttempts = 5
  private reconnectDelay = 1000

  constructor(sessionId: string, botId?: string, wsUrlOverride?: string) {
    this.sessionId = sessionId
    this.botId = botId
    this.wsUrlOverride = wsUrlOverride
  }

  connect(): Promise<void> {
    return new Promise((resolve, reject) => {
      const base = resolveWebSocketBase(this.wsUrlOverride)
      const path = this.botId
        ? `${base}/ws/chat/${this.sessionId}?bot_id=${encodeURIComponent(this.botId)}`
        : `${base}/ws/chat/${this.sessionId}`
      console.log('[ws] connect', {
        sessionId: this.sessionId,
        botId: this.botId,
        wsUrlOverride: this.wsUrlOverride || '(empty)',
        path,
      })
      this.ws = new WebSocket(path)

      this.ws.onopen = () => {
        console.log('WebSocket connected')
        this.reconnectAttempts = 0
        resolve()
      }

      this.ws.onmessage = (event) => {
        try {
          const message: WebSocketMessage = JSON.parse(event.data)
          this.messageHandlers.forEach(handler => handler(message))
        } catch (e) {
          console.error('Failed to parse WebSocket message:', e)
        }
      }

      this.ws.onerror = (error) => {
        console.error('WebSocket error:', error)
        reject(error)
      }

      this.ws.onclose = () => {
        console.log('WebSocket closed')
        this.attemptReconnect()
      }
    })
  }

  private attemptReconnect() {
    if (this.reconnectAttempts < this.maxReconnectAttempts) {
      this.reconnectAttempts++
      const delay = this.reconnectDelay * Math.pow(2, this.reconnectAttempts - 1)
      console.log(`Reconnecting in ${delay}ms (attempt ${this.reconnectAttempts})`)
      setTimeout(() => this.connect(), delay)
    }
  }

  sendMessage(content: string, metadata?: Record<string, any>) {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({
        type: 'message',
        content,
        metadata,
      }))
    } else {
      console.error('WebSocket not connected')
    }
  }

  sendTyping() {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: 'typing' }))
    }
  }

  endConversation() {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: 'end' }))
    }
  }

  onMessage(handler: MessageHandler) {
    this.messageHandlers.push(handler)
  }

  removeHandler(handler: MessageHandler) {
    this.messageHandlers = this.messageHandlers.filter(h => h !== handler)
  }

  disconnect() {
    if (this.ws) {
      this.ws.close()
      this.ws = null
    }
  }

  isConnected(): boolean {
    return this.ws?.readyState === WebSocket.OPEN
  }
}

// Generate a unique session ID (used when not in embed)
export function generateSessionId(): string {
  return `chat_${Date.now()}_${Math.random().toString(36).substring(2, 11)}`
}

const EMBED_SESSION_KEY = 'ai_voice_embed_session_id'

/** Stable session ID for embed so remounts (e.g. React Strict Mode) reuse the same session and avoid double greeting. */
export function getOrCreateEmbedSessionId(): string {
  if (typeof window === 'undefined') return generateSessionId()
  let id = sessionStorage.getItem(EMBED_SESSION_KEY)
  if (!id) {
    id = generateSessionId()
    sessionStorage.setItem(EMBED_SESSION_KEY, id)
  }
  return id
}
