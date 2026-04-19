'use client'

import { useState, useEffect, useRef } from 'react'
import { useSearchParams } from 'next/navigation'
import ReactMarkdown from 'react-markdown'
import {
  Play,
  Send,
  Bot,
  User,
  RefreshCw,
  Settings,
  FileText,
  Loader2,
  Database,
  MessageSquare,
  Phone,
  PhoneCall,
} from 'lucide-react'
import { getAdminHeaders } from '@/lib/api'

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

interface BotData {
  id: string
  name: string
  description: string | null
  personality: string
  model: string
  temperature: number
  knowledge_bases?: Array<{ id: string; name: string }>
  avatar_url?: string | null
}

interface Message {
  role: 'user' | 'assistant'
  content: string
  sources?: Array<{ source_name: string; score: number }>
  /** When set, content is revealed with typing effect up to this length */
  typingLength?: number
}

export default function PlaygroundPage() {
  const searchParams = useSearchParams()
  const initialBotId = searchParams.get('bot')

  const [bots, setBots] = useState<BotData[]>([])
  const [selectedBot, setSelectedBot] = useState<BotData | null>(null)
  const [loading, setLoading] = useState(true)
  const [messages, setMessages] = useState<Message[]>([])
  const [inputValue, setInputValue] = useState('')
  const [sending, setSending] = useState(false)
  const messagesEndRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    loadBots()
  }, [])

  useEffect(() => {
    if (bots.length > 0 && !selectedBot) {
      if (initialBotId) {
        const bot = bots.find(b => b.id === initialBotId)
        if (bot) {
          setSelectedBot(bot)
          return
        }
      }
      setSelectedBot(bots[0])
    }
  }, [bots, initialBotId])

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  const loadBots = async () => {
    try {
      setLoading(true)
      const response = await fetch(`${API_URL}/api/bots`, { headers: getAdminHeaders() })
      if (!response.ok) throw new Error('Failed to load bots')
      const data = await response.json()
      const items = data.items || []
      // Show all bots; deduplicate by name so we don't show repeated names
      const seenNames = new Set<string>()
      const unique = items.filter((b: BotData) => {
        if (seenNames.has(b.name)) return false
        seenNames.add(b.name)
        return true
      })
      setBots(unique)
    } catch (err) {
      console.error('Failed to load bots:', err)
    } finally {
      setLoading(false)
    }
  }

  const loadBotDetails = async (botId: string) => {
    try {
      const response = await fetch(`${API_URL}/api/bots/${botId}`, { headers: getAdminHeaders() })
      if (response.ok) {
        const bot = await response.json()
        setSelectedBot(bot)
      }
    } catch (err) {
      console.error('Failed to load bot details:', err)
    }
  }

  const handleSend = async () => {
    if (!inputValue.trim() || !selectedBot || sending) return

    const userMessage: Message = { role: 'user', content: inputValue }
    setMessages(prev => [...prev, userMessage])
    setInputValue('')
    setSending(true)

    try {
      const response = await fetch(`${API_URL}/api/bots/${selectedBot.id}/test`, {
        method: 'POST',
        headers: { ...getAdminHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify({ query: userMessage.content }),
      })

      if (!response.ok) {
        const error = await response.json()
        throw new Error(error.detail || 'Failed to get response')
      }

      const data = await response.json()
      const fullContent = data.response || ''
      const assistantMessage: Message = {
        role: 'assistant',
        content: fullContent,
        sources: data.sources,
        typingLength: 0,
      }
      setMessages(prev => [...prev, assistantMessage])
      // Typing effect: reveal content gradually
      const totalLen = fullContent.length
      const step = totalLen <= 80 ? 2 : totalLen <= 300 ? 4 : 6
      const delayMs = totalLen <= 80 ? 35 : totalLen <= 300 ? 25 : 18
      let len = 0
      const interval = setInterval(() => {
        len = Math.min(len + step, totalLen)
        setMessages(prev => {
          const next = [...prev]
          const last = next[next.length - 1]
          if (last?.role === 'assistant') next[next.length - 1] = { ...last, typingLength: len }
          return next
        })
        if (len >= totalLen) clearInterval(interval)
      }, delayMs)
    } catch (err: any) {
      console.error('Failed to get response:', err)
      const errorMessage: Message = {
        role: 'assistant',
        content: `Error: ${err.message}`,
      }
      setMessages(prev => [...prev, errorMessage])
    } finally {
      setSending(false)
    }
  }

  const handleBotChange = (botId: string) => {
    const bot = bots.find(b => b.id === botId)
    if (bot) {
      setSelectedBot(bot)
      loadBotDetails(botId)
      setMessages([])
    }
  }

  const handleClear = () => {
    setMessages([])
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary-600" />
      </div>
    )
  }

  if (bots.length === 0) {
    return (
      <div className="bg-white rounded-xl shadow p-12 text-center">
        <div className="text-gray-400 mb-4">
          <Bot size={48} className="mx-auto" />
        </div>
        <h3 className="text-lg font-medium text-gray-900 mb-2">No bots available</h3>
        <p className="text-gray-500 mb-4">
          Create a bot first to use the playground.
        </p>
        <a
          href="/admin/bots"
          className="inline-flex px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700"
        >
          Create a Bot
        </a>
      </div>
    )
  }

  return (
    <div className="h-[calc(100vh-8rem)] flex gap-6">
      {/* Sidebar - Bot Selection & Info */}
      <div className="w-80 bg-white rounded-xl shadow flex flex-col">
        <div className="p-4 border-b">
          <h2 className="text-lg font-semibold text-gray-900 flex items-center gap-2">
            <Play size={20} className="text-primary-600" />
            Bot Playground
          </h2>
          <p className="text-sm text-gray-500 mt-1">Test your bots before deployment</p>
        </div>

        <div className="p-4 border-b">
          <label className="block text-sm font-medium text-gray-700 mb-2">Select Bot</label>
          <select
            value={selectedBot?.id || ''}
            onChange={(e) => handleBotChange(e.target.value)}
            className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
          >
            {bots.map((bot) => (
              <option key={bot.id} value={bot.id}>{bot.name}</option>
            ))}
          </select>
        </div>

        {selectedBot && (
          <div className="flex-1 overflow-y-auto p-4 space-y-4">
            {/* Bot Info */}
            <div>
              <h3 className="text-sm font-medium text-gray-900 mb-2 flex items-center gap-2">
                <Settings size={14} />
                Configuration
              </h3>
              <div className="space-y-2 text-sm">
                <div className="flex justify-between">
                  <span className="text-gray-500">Personality</span>
                  <span className="font-medium capitalize">{selectedBot.personality.replace('_', ' ')}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-gray-500">Model</span>
                  <span className="font-medium">{selectedBot.model}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-gray-500">Temperature</span>
                  <span className="font-medium">{selectedBot.temperature}</span>
                </div>
              </div>
            </div>

            {/* Edit prompts & behavior */}
            {selectedBot?.id && (
              <div>
                <a
                  href={`/admin/bots/${selectedBot.id}/prompts`}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="text-sm text-primary-600 hover:text-primary-700 flex items-center gap-2"
                >
                  <Settings size={14} />
                  Edit prompts & behavior
                </a>
                <p className="text-xs text-gray-500 mt-1">
                  Control system prompt, greeting, fallback, and escalation text per bot.
                </p>
              </div>
            )}

            {/* Knowledge Bases */}
            <div>
              <h3 className="text-sm font-medium text-gray-900 mb-2 flex items-center gap-2">
                <Database size={14} />
                Knowledge Bases
              </h3>
              {selectedBot.knowledge_bases && selectedBot.knowledge_bases.length > 0 ? (
                <ul className="space-y-1">
                  {selectedBot.knowledge_bases.map((kb) => (
                    <li key={kb.id} className="text-sm text-gray-600 flex items-center gap-2">
                      <div className="w-2 h-2 bg-green-500 rounded-full" />
                      {kb.name}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-gray-400 italic">No knowledge bases linked</p>
              )}
            </div>

            {/* Actions */}
            <div className="pt-4 border-t">
              <button
                onClick={handleClear}
                className="w-full px-4 py-2 bg-gray-100 text-gray-700 rounded-lg hover:bg-gray-200 flex items-center justify-center gap-2"
              >
                <RefreshCw size={16} />
                Clear Conversation
              </button>
            </div>

            {/* Voice & conference testing */}
            <div className="pt-4 border-t">
              <h3 className="text-sm font-medium text-gray-900 mb-2 flex items-center gap-2">
                <Phone size={14} />
                Voice & conference
              </h3>
              <p className="text-xs text-gray-500 mb-2">
                Test call and human-agent conference (Twilio required).
              </p>
              <div className="space-y-2">
                <a
                  href={(selectedBot?.id ?? initialBotId) ? `/admin/calls?bot=${selectedBot?.id ?? initialBotId}` : '/admin/calls'}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="flex items-center gap-2 text-sm text-primary-600 hover:text-primary-700"
                >
                  <Phone size={14} />
                  Test voice call
                </a>
                <p className="text-xs text-gray-500 pl-6">
                  Start an outbound call from Admin → Calls (add a student with a phone number first).
                </p>
                <a
                  href="/counselor/login"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="flex items-center gap-2 text-sm text-primary-600 hover:text-primary-700"
                >
                  <PhoneCall size={14} />
                  Test conference with human agent
                </a>
                <p className="text-xs text-gray-500 pl-6">
                  During a voice call, request escalation; join from Agent Panel.
                </p>
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Main Chat Area */}
      <div className="flex-1 bg-white rounded-xl shadow flex flex-col">
        {/* Chat Header */}
        <div className="p-4 border-b flex items-center justify-between">
          <div className="flex items-center gap-3">
            {selectedBot?.avatar_url ? (
              <img
                src={selectedBot.avatar_url}
                alt=""
                className="w-10 h-10 rounded-full object-cover"
              />
            ) : (
              <div className="w-10 h-10 bg-primary-100 rounded-full flex items-center justify-center">
                <Bot size={20} className="text-primary-600" />
              </div>
            )}
            <div>
              <h3 className="font-medium text-gray-900">{selectedBot?.name || 'Select a bot'}</h3>
              <p className="text-xs text-gray-500">{selectedBot?.model || '-'}</p>
            </div>
          </div>
          {messages.length > 0 && (
            <span className="text-xs text-gray-500">
              {messages.length} messages
            </span>
          )}
        </div>

        {/* Messages */}
        <div className="flex-1 overflow-y-auto p-4 space-y-4">
          {messages.length === 0 ? (
            <div className="h-full flex items-center justify-center">
              <div className="text-center text-gray-400">
                <MessageSquare size={48} className="mx-auto mb-4" />
                <p className="text-lg font-medium">Start a conversation</p>
                <p className="text-sm">Send a message to test the bot</p>
              </div>
            </div>
          ) : (
            messages.map((msg, index) => (
              <div
                key={index}
                className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}
              >
                <div
                  className={`max-w-[70%] rounded-xl p-4 ${msg.role === 'user'
                      ? 'bg-primary-600 text-white'
                      : 'bg-gray-100 text-gray-900'
                    }`}
                >
                  <div className="flex items-center gap-2 mb-2">
                    {msg.role === 'user' ? (
                      <User size={16} />
                    ) : (
                      selectedBot?.avatar_url ? (
                        <img
                          src={selectedBot.avatar_url}
                          alt=""
                          className="w-6 h-6 rounded-full object-cover"
                        />
                      ) : (
                        <Bot size={16} />
                      )
                    )}
                    <span className="text-xs opacity-75">
                      {msg.role === 'user' ? 'You' : selectedBot?.name || 'Bot'}
                    </span>
                  </div>
                  <div className="text-sm prose prose-sm max-w-none prose-p:my-1 prose-ul:my-2 prose-li:my-0 prose-headings:font-semibold prose-headings:text-current">
                    {msg.role === 'assistant' ? (
                      typeof msg.typingLength === 'number' ? (
                        <ReactMarkdown>
                          {msg.content.slice(0, msg.typingLength)}
                        </ReactMarkdown>
                      ) : (
                        <ReactMarkdown>{msg.content}</ReactMarkdown>
                      )
                    ) : (
                      <p className="whitespace-pre-wrap m-0">{msg.content}</p>
                    )}
                  </div>

                  {/* Sources - deduplicated, only when typing finished */}
                  {msg.sources && msg.sources.length > 0 && (msg.role !== 'assistant' || typeof msg.typingLength !== 'number' || msg.typingLength >= msg.content.length) && (() => {
                    const seen = new Set<string>()
                    const unique = msg.sources.filter((s) => {
                      const name = (s.source_name || '').trim().replace(/\s+/g, ' ')
                      const key = `${name}|${(s.score * 100).toFixed(0)}`
                      if (seen.has(key)) return false
                      seen.add(key)
                      return true
                    })
                    if (unique.length === 0) return null
                    return (
                      <div className="mt-3 pt-3 border-t border-gray-200/50">
                        <div className="text-xs font-medium text-gray-600 mb-1.5 flex items-center gap-1">
                          <FileText size={12} />
                          Sources used
                        </div>
                        <ul className="space-y-1 text-xs text-gray-600">
                          {unique.map((source, idx) => (
                            <li key={idx} className="flex items-center gap-2">
                              <span className="w-1.5 h-1.5 rounded-full bg-primary-500/70 shrink-0" />
                              <span>
                                {(source.source_name || `Source ${idx + 1}`).trim().replace(/\s+/g, ' ')}
                                <span className="text-gray-400 ml-1">({(source.score * 100).toFixed(0)}% match)</span>
                              </span>
                            </li>
                          ))}
                        </ul>
                      </div>
                    )
                  })()}
                </div>
              </div>
            ))
          )}

          {sending && (
            <div className="flex justify-start">
              <div className="bg-gray-100 rounded-xl px-4 py-3 flex items-center gap-2">
                {selectedBot?.avatar_url ? (
                  <img
                    src={selectedBot.avatar_url}
                    alt=""
                    className="w-8 h-8 rounded-full object-cover"
                  />
                ) : (
                  <Bot size={20} className="text-gray-400" />
                )}
                <div className="flex gap-1">
                  <span className="w-2 h-2 bg-gray-400 rounded-full animate-bounce" style={{ animationDelay: '0ms' }} />
                  <span className="w-2 h-2 bg-gray-400 rounded-full animate-bounce" style={{ animationDelay: '150ms' }} />
                  <span className="w-2 h-2 bg-gray-400 rounded-full animate-bounce" style={{ animationDelay: '300ms' }} />
                </div>
              </div>
            </div>
          )}

          <div ref={messagesEndRef} />
        </div>

        {/* Input */}
        <div className="p-4 border-t">
          <div className="flex gap-2">
            <input
              type="text"
              value={inputValue}
              onChange={(e) => setInputValue(e.target.value)}
              onKeyPress={(e) => e.key === 'Enter' && handleSend()}
              placeholder="Type a message to test the bot..."
              disabled={!selectedBot || sending}
              className="flex-1 px-4 py-3 border border-gray-300 rounded-xl focus:ring-2 focus:ring-primary-500 disabled:bg-gray-50"
            />
            <button
              onClick={handleSend}
              disabled={!inputValue.trim() || !selectedBot || sending}
              className="px-6 py-3 bg-primary-600 text-white rounded-xl hover:bg-primary-700 disabled:opacity-50 disabled:cursor-not-allowed flex items-center gap-2"
            >
              {sending ? (
                <Loader2 size={18} className="animate-spin" />
              ) : (
                <Send size={18} />
              )}
            </button>
          </div>
          <p className="text-xs text-gray-400 mt-2 text-center">
            This is a test environment. Conversations are not saved.
          </p>
        </div>
      </div>
    </div>
  )
}
