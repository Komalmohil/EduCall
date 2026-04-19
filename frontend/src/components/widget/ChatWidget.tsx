'use client'

import { useState, useEffect, useRef, useCallback } from 'react'
import { useSearchParams } from 'next/navigation'
import { MessageCircle, X, Send, Phone, PhoneOff, Mic, MicOff, Volume2, Loader2 } from 'lucide-react'
import { ChatWebSocket, generateSessionId, getOrCreateEmbedSessionId, ChatMessage, WebSocketMessage } from '@/lib/websocket'
import MessageList from './MessageList'
import VoiceCall from './VoiceCall'

interface ChatWidgetProps {
  /** When set (e.g. from /embed?bot=id), chat and voice use this bot's knowledge base. */
  botId?: string
  /** If true, widget opens by default (for embed iframe). */
  embedMode?: boolean
  /** Override WebSocket base URL (e.g. when embed is on another domain). */
  wsUrlOverride?: string
}

export default function ChatWidget({ botId, embedMode = false, wsUrlOverride }: ChatWidgetProps = {}) {
  const searchParams = useSearchParams()
  const [isOpen, setIsOpen] = useState(embedMode)
  const resolvedBotId = botId || searchParams.get('bot') || undefined
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [inputValue, setInputValue] = useState('')
  const [isTyping, setIsTyping] = useState(false)
  const [isConnected, setIsConnected] = useState(false)
  const [waitingForAgent, setWaitingForAgent] = useState(false)
  // In embed mode use a stable session so refresh reuses the same conversation and we get history
  const [sessionId] = useState(() => (embedMode ? getOrCreateEmbedSessionId() : generateSessionId()))
  const [isInCall, setIsInCall] = useState(false)
  const voiceAutoStartDone = useRef(false)
  
  const wsRef = useRef<ChatWebSocket | null>(null)
  const messagesEndRef = useRef<HTMLDivElement>(null)
  const messagesContainerRef = useRef<HTMLDivElement>(null)

  // Scroll: show greeting from top when it's the only message; otherwise scroll to bottom so latest message is visible
  useEffect(() => {
    const container = messagesContainerRef.current
    const last = messages[messages.length - 1]
    const onlyMessageIsGreeting = messages.length === 1 && last?.role === 'assistant'
    if (onlyMessageIsGreeting && container) {
      container.scrollTop = 0
    } else {
      // Scroll to bottom after layout so long replies are fully visible
      const scrollToBottom = () => {
        messagesEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
      }
      requestAnimationFrame(() => {
        requestAnimationFrame(scrollToBottom)
      })
    }
  }, [messages])

  // Optional: ?voice=1 opens widget and starts web voice call (no phone/lead required)
  useEffect(() => {
    if (voiceAutoStartDone.current) return
    if (searchParams.get('voice') !== '1') return
    voiceAutoStartDone.current = true
    setIsOpen(true)
    const t = setTimeout(() => {
      setIsInCall(true)
      setMessages(prev => [...prev, {
        id: Date.now().toString(),
        role: 'system',
        content: 'Voice call started. Speak naturally to interact with the AI.',
        timestamp: new Date(),
      }])
    }, 500)
    return () => clearTimeout(t)
  }, [searchParams])

  // End session when tab/window closes (embed) so backend marks conversation ended and connection is cleaned up
  useEffect(() => {
    if (!embedMode) return
    const endSession = () => {
      if (wsRef.current?.isConnected()) {
        wsRef.current.endConversation()
        wsRef.current.disconnect()
      }
    }
    const handleBeforeUnload = () => endSession()
    const handlePageHide = () => endSession()
    window.addEventListener('beforeunload', handleBeforeUnload)
    window.addEventListener('pagehide', handlePageHide)
    return () => {
      window.removeEventListener('beforeunload', handleBeforeUnload)
      window.removeEventListener('pagehide', handlePageHide)
    }
  }, [embedMode])

  // Connect WebSocket when chat opens
  useEffect(() => {
    if (isOpen && !wsRef.current) {
      const ws = new ChatWebSocket(sessionId, resolvedBotId, wsUrlOverride)
      wsRef.current = ws

      ws.onMessage(handleWebSocketMessage)

      ws.connect()
        .then(() => setIsConnected(true))
        .catch((error) => {
          console.error('Failed to connect:', error)
          setIsConnected(false)
        })
    }

    return () => {
      if (wsRef.current) {
        wsRef.current.disconnect()
        wsRef.current = null
      }
    }
  }, [isOpen, sessionId, resolvedBotId, wsUrlOverride])

  const looksLikeInternalData = (text: string) =>
    text.length > 300 && (
      /conversations\.(state|page_url|session_id|call_sid|assigned_agent_id)/i.test(text) ||
      /FROM\s+conversations\s+WHERE/i.test(text) ||
      /\[parameters:/i.test(text)
    )

  const handleWebSocketMessage = useCallback((message: WebSocketMessage) => {
    switch (message.type) {
      case 'history':
        // Reconnect: restore messages so refresh shows previous chat, or clear if session was reset (tab closed / 2h inactive)
        if (message.session_reset || !message.messages?.length) {
          setMessages([])
        } else {
          const restored: ChatMessage[] = message.messages
            .filter((m) => (m.role === 'user' || m.role === 'assistant') && (m.content || '').trim())
            .map((m) => ({
              id: m.id ?? String(Date.now()),
              role: m.role === 'user' ? 'user' : 'assistant',
              content: (m.content ?? '').trim(),
              timestamp: m.created_at ? new Date(m.created_at) : new Date(),
            }))
          setMessages(prev => (prev.length === 0 ? restored : prev))
        }
        break

      case 'message_chunk':
        setIsTyping(false)
        if (message.delta) {
          setMessages(prev => {
            const last = prev[prev.length - 1]
            const isStreamingAssistant = last?.role === 'assistant' && (last as ChatMessage & { streaming?: boolean }).streaming
            if (isStreamingAssistant) {
              return prev.map((m, i) =>
                i === prev.length - 1
                  ? { ...m, content: m.content + message.delta }
                  : m
              )
            }
            return [...prev, {
              id: `stream-${Date.now()}`,
              role: 'assistant',
              content: message.delta,
              timestamp: new Date(),
              streaming: true,
            } as ChatMessage & { streaming?: boolean }]
          })
        }
        break

      case 'stream_end':
        setIsTyping(false)
        setMessages(prev => {
          const last = prev[prev.length - 1]
          if (last?.role === 'assistant' && (last as ChatMessage & { streaming?: boolean }).streaming) {
            return prev.map((m, i) =>
              i === prev.length - 1 ? { ...m, streaming: false } : m
            )
          }
          return prev
        })
        break

      case 'message':
        setIsTyping(false)
        if (message.content) {
          const content = String(message.content)
          if (looksLikeInternalData(content)) {
            setMessages(prev => [...prev, {
              id: Date.now().toString(),
              role: 'system',
              content: 'Something went wrong. Please try again or refresh the chat.',
              timestamp: new Date(),
            }])
          } else if (message.role === 'agent') {
            setMessages(prev => [...prev, {
              id: Date.now().toString(),
              role: 'assistant',
              content,
              timestamp: new Date(),
            }])
          } else if (message.role === 'assistant') {
            setMessages(prev => {
              const last = prev[prev.length - 1]
              const isStreamingAssistant = last?.role === 'assistant' && (last as ChatMessage & { streaming?: boolean }).streaming
              if (isStreamingAssistant) {
                return prev.map((m, i) =>
                  i === prev.length - 1
                    ? { ...m, content, streaming: false }
                    : m
                )
              }
              const isDuplicateGreeting = last?.role === 'assistant' && last?.content === content
              if (isDuplicateGreeting) return prev
              return [...prev, {
                id: Date.now().toString(),
                role: 'assistant',
                content,
                sources: message.sources,
                timestamp: new Date(),
              }]
            })
          }
        }
        break

      case 'agent_joined':
        setWaitingForAgent(false)
        setMessages(prev => [...prev, {
          id: Date.now().toString(),
          role: 'system',
          content: message.message || (message.agent_name ? `You're now connected with ${message.agent_name}.` : 'A counselor has joined the chat.'),
          timestamp: new Date(),
        }])
        break

      case 'agent_left':
        setWaitingForAgent(false)
        setMessages(prev => [...prev, {
          id: Date.now().toString(),
          role: 'system',
          content: message.message || 'You\'re now chatting with our AI assistant again.',
          timestamp: new Date(),
        }])
        break

      case 'agent_typing':
        setIsTyping(true)
        break
      
      case 'typing':
        setIsTyping(message.typing ?? true)
        break

      case 'error':
        setMessages(prev => [...prev, {
          id: Date.now().toString(),
          role: 'system',
          content: typeof message.content === 'string' && message.content.length < 500 && !/\.(state|page_url|session_id|call_sid|FROM\s+\w+)/i.test(message.content)
            ? `Error: ${message.content}`
            : 'Something went wrong. Please try again or refresh the chat.',
          timestamp: new Date(),
        }])
        break
      
      case 'escalation':
        setWaitingForAgent(true)
        setMessages(prev => [...prev, {
          id: Date.now().toString(),
          role: 'system',
          content: message.message || message.content || 'Connecting you with a team member...',
          timestamp: new Date(),
        }])
        break
      
      case 'end':
        setMessages(prev => [...prev, {
          id: Date.now().toString(),
          role: 'system',
          content: 'Conversation ended. Thank you!',
          timestamp: new Date(),
        }])
        break
    }
  }, [])

  const sendMessage = () => {
    if (!inputValue.trim() || !wsRef.current) return
    
    const userMessage: ChatMessage = {
      id: Date.now().toString(),
      role: 'user',
      content: inputValue,
      timestamp: new Date(),
    }
    
    setMessages(prev => [...prev, userMessage])
    wsRef.current.sendMessage(inputValue, {
      page_url: window.location.href,
    })
    setInputValue('')
    setIsTyping(true)
  }

  const handleKeyPress = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      sendMessage()
    }
  }

  const startVoiceCall = () => {
    setIsInCall(true)
    setMessages(prev => [...prev, {
      id: Date.now().toString(),
      role: 'system',
      content: 'Voice call started. Speak naturally to interact with the AI.',
      timestamp: new Date(),
    }])
  }

  const endVoiceCall = () => {
    setIsInCall(false)
    setMessages(prev => [...prev, {
      id: Date.now().toString(),
      role: 'system',
      content: 'Voice call ended.',
      timestamp: new Date(),
    }])
  }

  return (
    <div className="chat-widget">
      {/* Chat Bubble */}
      {!isOpen && (
        <button
          onClick={() => setIsOpen(true)}
          className="chat-bubble hover:scale-110"
          aria-label="Open chat"
        >
          <MessageCircle size={24} />
        </button>
      )}

      {/* Chat Window - in embed mode fit viewport so header and Voice button stay visible */}
      {isOpen && (
        <div className={`chat-window ${embedMode ? 'chat-window-embed' : ''}`}>
          {/* Header */}
          <div className="bg-primary-600 text-white p-4 flex items-center justify-between shrink-0">
            <div className="flex items-center gap-3 min-w-0">
              <div className="w-10 h-10 rounded-full bg-primary-500 flex items-center justify-center shrink-0" aria-hidden>
                <MessageCircle size={22} strokeWidth={2} />
              </div>
              <div className="min-w-0">
                <h3 className="font-semibold truncate">AI Assistant</h3>
                <p className="text-sm text-primary-200">
                  {waitingForAgent ? 'Waiting for a counselor...' : isInCall ? 'Voice call active' : isConnected ? 'Online' : 'Connecting...'}
                </p>
              </div>
            </div>
            <div className="flex items-center gap-2 shrink-0">
              {/* Voice Call Button - always visible */}
              {!isInCall ? (
                <button
                  onClick={startVoiceCall}
                  className="flex items-center gap-1.5 px-3 py-2 rounded-lg hover:bg-primary-700 transition-colors"
                  title="Start voice call"
                >
                  <Phone size={18} />
                  <span className="text-sm font-medium">Voice</span>
                </button>
              ) : (
                <button
                  onClick={endVoiceCall}
                  className="flex items-center gap-1.5 px-3 py-2 rounded-lg bg-red-500 hover:bg-red-600 transition-colors"
                  title="End call"
                >
                  <PhoneOff size={18} />
                  <span className="text-sm font-medium">End</span>
                </button>
              )}

              {/* Close Button */}
              <button
                onClick={() => {
                  if (isInCall) endVoiceCall()
                  setIsOpen(false)
                }}
                className="p-2 rounded-full hover:bg-primary-700 transition-colors"
              >
                <X size={20} />
              </button>
            </div>
          </div>

          {/* Voice Call UI */}
          {isInCall ? (
            <div className="flex-1 p-4">
              <VoiceCall 
                sessionId={sessionId} 
                onEnd={endVoiceCall}
                botId={resolvedBotId}
                wsUrlOverride={wsUrlOverride}
              />
            </div>
          ) : (
            <>
              {/* Messages */}
              <div
                ref={messagesContainerRef}
                className="flex-1 min-h-0 overflow-y-auto chat-messages"
              >
                <div className="p-4 pb-6 flex flex-col">
                  <MessageList messages={messages} />
                  {/* Typing indicator - directly under last message */}
                  {isTyping && (
                    <div className="typing-indicator mt-2">
                      <span className="typing-dot"></span>
                      <span className="typing-dot"></span>
                      <span className="typing-dot"></span>
                    </div>
                  )}
                  <div ref={messagesEndRef} className="min-h-4" aria-hidden />
                </div>
              </div>

              {/* Waiting for agent banner */}
              {waitingForAgent && (
                <div className="px-4 py-2 bg-amber-500/20 border-t border-amber-500/30 text-amber-800 text-sm">
                  Connecting you with a team member. You can keep typing; they’ll see your messages when they join.
                </div>
              )}
              {/* Input - shrink-0 keeps it visible when messages area has flex-1 */}
              <div className="p-4 border-t border-gray-200 shrink-0 flex-shrink-0">
                <div className="flex gap-2">
                  <input
                    type="text"
                    value={inputValue}
                    onChange={(e) => setInputValue(e.target.value)}
                    onKeyPress={handleKeyPress}
                    placeholder={waitingForAgent ? 'Type a message for when your counselor joins...' : 'Type your message...'}
                    className="flex-1 px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
                    disabled={!isConnected}
                  />
                  <button
                    onClick={sendMessage}
                    disabled={!inputValue.trim() || !isConnected}
                    className="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                  >
                    <Send size={20} />
                  </button>
                </div>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  )
}
