'use client'
import { useRouter } from 'next/navigation'

import { useState, useEffect, useMemo } from 'react'
import Link from 'next/link'
import {
  MessageSquare,
  Phone,
  PhoneCall,
  Search,
  RefreshCw,
  Filter,
  ChevronRight,
  User,
  Bot,
  Clock,
  X,
  Loader2,
  Play,
  Sparkles,
  Calendar,
} from 'lucide-react'
import { formatDate, formatTimeOnly } from '@/lib/formatDate'
import { getAdminHeaders } from '@/lib/api'

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

interface Conversation {
  id: string
  session_id: string
  channel: string
  bot_id: string | null
  bot_name: string | null
  lead_id: string | null
  state: string
  state_label?: string | null
  page_url: string | null
  call_sid: string | null
  call_duration: number | null
  escalated: boolean
  started_at: string
  ended_at: string | null
  message_count: number
  has_recording: boolean
  has_booking?: boolean
  booking_link?: string | null
  booking_status?: string | null
}

interface Message {
  id: string
  role: string
  content: string
  sources: any[] | null
  created_at: string
}

interface BotData {
  id: string
  name: string
}

// Modal Component
function Modal({ isOpen, onClose, title, children, size = 'lg' }: {
  isOpen: boolean
  onClose: () => void
  title: string
  children: React.ReactNode
  size?: 'md' | 'lg' | 'xl'
}) {
  if (!isOpen) return null

  const sizeClasses = {
    md: 'max-w-lg',
    lg: 'max-w-2xl',
    xl: 'max-w-4xl',
  }

  return (
    <div className="fixed inset-0 z-50 overflow-y-auto">
      <div className="flex min-h-full items-center justify-center p-4">
        <div className="fixed inset-0 bg-black/50" onClick={onClose} />
        <div className={`relative bg-white rounded-xl shadow-xl w-full ${sizeClasses[size]} max-h-[90vh] overflow-hidden flex flex-col`}>
          <div className="border-b px-6 py-4 flex items-center justify-between flex-shrink-0">
            <h3 className="text-lg font-semibold text-gray-900">{title}</h3>
            <button onClick={onClose} className="text-gray-400 hover:text-gray-600">
              <X size={20} />
            </button>
          </div>
          <div className="flex-1 overflow-y-auto">{children}</div>
        </div>
      </div>
    </div>
  )
}

export default function ChatLogsPage() {
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [bots, setBots] = useState<BotData[]>([])
  const [loading, setLoading] = useState(true)
  const [searchQuery, setSearchQuery] = useState('')
  const [botFilter, setBotFilter] = useState('all')
  const [showConversationModal, setShowConversationModal] = useState(false)
  const [creatingFineTuneForMessageId, setCreatingFineTuneForMessageId] = useState<string | null>(null)
  const router = useRouter()
  const [selectedConversation, setSelectedConversation] = useState<Conversation | null>(null)
  const [conversationMessages, setConversationMessages] = useState<Message[]>([])
  const [loadingMessages, setLoadingMessages] = useState(false)
  const [stats, setStats] = useState({
    total_conversations: 0,
    chat_conversations: 0,
    voice_web_conversations: 0,
    voice_phone_conversations: 0,
  })
  useEffect(() => {
    loadBots()
  }, [])

  useEffect(() => {
    loadConversations()
    loadStats()
  }, [botFilter])

  const loadConversations = async () => {
    try {
      setLoading(true)
      let url = `${API_URL}/api/logs/conversations?limit=100&channel=chat`
      if (botFilter !== 'all') {
        url += `&bot_id=${botFilter}`
      }
      if (searchQuery) {
        url += `&search=${encodeURIComponent(searchQuery)}`
      }
      const response = await fetch(url, { headers: getAdminHeaders() })
      if (!response.ok) throw new Error('Failed to load conversations')
      const data = await response.json()
      // Deduplicate by id and session_id so each chat is shown once
      const items = data.items || []
      const seenIds = new Set<string>()
      const seenSessions = new Set<string>()
      const unique = items.filter((c: Conversation) => {
        if (seenIds.has(c.id) || seenSessions.has(c.session_id)) return false
        seenIds.add(c.id)
        seenSessions.add(c.session_id)
        return true
      })
      setConversations(unique)
    } catch (err) {
      console.error('Failed to load conversations:', err)
    } finally {
      setLoading(false)
    }
  }

  const loadStats = async () => {
    try {
      const response = await fetch(`${API_URL}/api/logs/stats`, { headers: getAdminHeaders() })
      if (response.ok) {
        const data = await response.json()
        setStats(data)
      }
    } catch (err) {
      console.error('Failed to load stats:', err)
    }
  }

  const loadBots = async () => {
    try {
      const response = await fetch(`${API_URL}/api/bots`, { headers: getAdminHeaders() })
      if (!response.ok) throw new Error('Failed to load bots')
      const data = await response.json()
      setBots(data.items || [])
    } catch (err) {
      console.error('Failed to load bots:', err)
    }
  }

  const loadConversationDetails = async (conv: Conversation) => {
    setSelectedConversation(conv)
    setShowConversationModal(true)
    setLoadingMessages(true)
    try {
      const response = await fetch(`${API_URL}/api/logs/conversations/${conv.id}`, { headers: getAdminHeaders() })
      if (response.ok) {
        const data = await response.json()
        const raw = data.messages || []
        // Deduplicate by id so each message is shown once; keep order by created_at
        const seen = new Set<string>()
        const unique = raw.filter((m: Message) => {
          if (seen.has(m.id)) return false
          seen.add(m.id)
          return true
        })
        setConversationMessages(unique)
      }
    } catch (err) {
      console.error('Failed to load conversation details:', err)
    } finally {
      setLoadingMessages(false)
    }
  }

  const getChannelIcon = (channel: string) => {
    switch (channel) {
      case 'chat':
        return <MessageSquare size={18} className="text-blue-600" />
      case 'voice_web':
        return <PhoneCall size={18} className="text-green-600" />
      case 'voice_phone':
        return <Phone size={18} className="text-purple-600" />
      default:
        return <MessageSquare size={18} className="text-gray-600" />
    }
  }

  const getChannelLabel = (channel: string) => {
    switch (channel) {
      case 'chat':
        return 'Chat'
      case 'voice_web':
        return 'Web Call'
      case 'voice_phone':
        return 'Phone Call'
      case 'outbound':
        return 'Outbound'
      default:
        return channel
    }
  }

  const formatDuration = (seconds: number | null) => {
    if (!seconds) return '-'
    const mins = Math.floor(seconds / 60)
    const secs = seconds % 60
    return `${mins}:${secs.toString().padStart(2, '0')}`
  }

  const handleSearch = () => {
    loadConversations()
  }

  // Ensure each chat is shown only once in the UI (deduplicate by id, then by session_id)
  const displayConversations = useMemo(() => {
    const seenIds = new Set<string>()
    const seenSessions = new Set<string>()
    return conversations.filter((c) => {
      if (seenIds.has(c.id) || seenSessions.has(c.session_id)) return false
      seenIds.add(c.id)
      seenSessions.add(c.session_id)
      return true
    })
  }, [conversations])

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-2xl font-bold text-gray-900">Chat Logs</h2>
          <p className="text-gray-500 mt-1">
            View and analyze all conversations with your AI bots
          </p>
        </div>
        <button
          onClick={() => {
            loadConversations()
            loadStats()
          }}
          className="p-2 text-gray-600 hover:text-gray-900 hover:bg-gray-100 rounded-lg"
          title="Refresh"
        >
          <RefreshCw size={20} />
        </button>
      </div>

      {/* Stats Cards */}
      <div className="grid grid-cols-4 gap-4">
        <div className="bg-white rounded-xl shadow p-4">
          <div className="text-sm text-gray-500">Total Conversations</div>
          <div className="text-2xl font-bold text-gray-900">{stats.total_conversations}</div>
        </div>
        <div className="bg-white rounded-xl shadow p-4">
          <div className="flex items-center gap-2 text-sm text-gray-500">
            <MessageSquare size={14} className="text-blue-600" />
            Chat
          </div>
          <div className="text-2xl font-bold text-gray-900">{stats.chat_conversations}</div>
        </div>
        <div className="bg-white rounded-xl shadow p-4">
          <div className="flex items-center gap-2 text-sm text-gray-500">
            <PhoneCall size={14} className="text-green-600" />
            Web Calls
          </div>
          <div className="text-2xl font-bold text-gray-900">{stats.voice_web_conversations}</div>
        </div>
        <div className="bg-white rounded-xl shadow p-4">
          <div className="flex items-center gap-2 text-sm text-gray-500">
            <Phone size={14} className="text-purple-600" />
            Phone Calls
          </div>
          <div className="text-2xl font-bold text-gray-900">{stats.voice_phone_conversations}</div>
        </div>
      </div>

      {/* Filters */}
      <div className="bg-white rounded-xl shadow p-4 flex items-center gap-4">
        <div className="relative flex-1">
          <Search size={18} className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            onKeyPress={(e) => e.key === 'Enter' && handleSearch()}
            placeholder="Search conversations..."
            className="w-full pl-10 pr-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
          />
        </div>
        <div className="flex items-center gap-2">
          <Filter size={18} className="text-gray-400" />
          <select
            value={botFilter}
            onChange={(e) => setBotFilter(e.target.value)}
            className="border border-gray-300 rounded-lg px-3 py-2"
          >
            <option value="all">All Bots</option>
            {bots.map((bot) => (
              <option key={bot.id} value={bot.id}>{bot.name}</option>
            ))}
          </select>
        </div>
        <button
          onClick={handleSearch}
          className="px-4 py-2 bg-gray-800 text-white rounded-lg hover:bg-gray-900"
        >
          Search
        </button>
      </div>

      {/* Conversations List */}
      {loading ? (
        <div className="flex items-center justify-center h-64">
          <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary-600" />
        </div>
      ) : displayConversations.length === 0 ? (
        <div className="bg-white rounded-xl shadow p-12 text-center">
          <div className="text-gray-400 mb-4">
            <MessageSquare size={48} className="mx-auto" />
          </div>
          <h3 className="text-lg font-medium text-gray-900 mb-2">No conversations yet</h3>
          <p className="text-gray-500">
            Conversations will appear here once users start chatting with your bots.
          </p>
        </div>
      ) : (
        <div className="bg-white rounded-xl shadow overflow-hidden">
          <table className="min-w-full divide-y divide-gray-200">
            <thead className="bg-gray-50">
              <tr>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                  Channel
                </th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                  Bot
                </th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                  Messages
                </th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                  Duration
                </th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                  Started
                </th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                  Status
                </th>
                <th className="px-6 py-3 text-right text-xs font-medium text-gray-500 uppercase tracking-wider">
                  Actions
                </th>
              </tr>
            </thead>
            <tbody className="bg-white divide-y divide-gray-200">
              {displayConversations.map((conv) => (
                <tr key={conv.id} className="hover:bg-gray-50">
                  <td className="px-6 py-4 whitespace-nowrap">
                    <div className="flex items-center gap-2">
                      {getChannelIcon(conv.channel)}
                      <span className="text-sm text-gray-900">{getChannelLabel(conv.channel)}</span>
                    </div>
                  </td>
                  <td className="px-6 py-4 whitespace-nowrap">
                    <span className="text-sm text-gray-900">{conv.bot_name || '-'}</span>
                  </td>
                  <td className="px-6 py-4 whitespace-nowrap">
                    <span className="text-sm text-gray-900">{conv.message_count}</span>
                  </td>
                  <td className="px-6 py-4 whitespace-nowrap">
                    <span className="text-sm text-gray-900">{formatDuration(conv.call_duration)}</span>
                  </td>
                  <td className="px-6 py-4 whitespace-nowrap">
                    <span className="text-sm text-gray-500">{formatDate(conv.started_at)}</span>
                  </td>
                  <td className="px-6 py-4 whitespace-nowrap">
                    <div className="flex items-center gap-2 flex-wrap">
                      {conv.has_booking && (
                        <span className="px-2 py-0.5 bg-emerald-100 text-emerald-700 text-xs rounded-full flex items-center gap-1">
                          <Calendar size={12} />
                          Booking
                        </span>
                      )}
                      {conv.escalated && (
                        <span className="px-2 py-0.5 bg-red-100 text-red-700 text-xs rounded-full">
                          Escalated
                        </span>
                      )}
                      {conv.has_recording && (
                        <span className="px-2 py-0.5 bg-purple-100 text-purple-700 text-xs rounded-full">
                          Recording
                        </span>
                      )}
                      <span className={`px-2 py-0.5 text-xs rounded-full ${conv.ended_at ? 'bg-gray-100 text-gray-700' : 'bg-green-100 text-green-700'
                        }`}>
                        {conv.ended_at ? 'Ended' : 'Active'}
                      </span>
                    </div>
                  </td>
                  <td className="px-6 py-4 whitespace-nowrap text-right">
                    <div className="flex items-center justify-end gap-2">
                      <button
                        onClick={() => loadConversationDetails(conv)}
                        className="p-1.5 text-primary-600 hover:text-primary-800 hover:bg-primary-50 rounded"
                        title="View Conversation"
                      >
                        <ChevronRight size={18} />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Conversation Detail Modal */}
      <Modal
        isOpen={showConversationModal}
        onClose={() => {
          setShowConversationModal(false)
          setSelectedConversation(null)
          setConversationMessages([])
        }}
        title="Conversation Details"
        size="xl"
      >
        {selectedConversation && (
          <div className="p-6">
            {/* Conversation Info */}
            <div className="grid grid-cols-4 gap-4 mb-6 p-4 bg-gray-50 rounded-lg">
              <div>
                <div className="text-xs text-gray-500">Channel</div>
                <div className="flex items-center gap-2 font-medium">
                  {getChannelIcon(selectedConversation.channel)}
                  {getChannelLabel(selectedConversation.channel)}
                </div>
              </div>
              <div>
                <div className="text-xs text-gray-500">Bot</div>
                <div className="font-medium">{selectedConversation.bot_name || '-'}</div>
              </div>
              <div>
                <div className="text-xs text-gray-500">Started</div>
                <div className="font-medium">{formatDate(selectedConversation.started_at)}</div>
              </div>
              <div>
                <div className="text-xs text-gray-500">Duration</div>
                <div className="font-medium">{formatDuration(selectedConversation.call_duration)}</div>
              </div>
              {selectedConversation.state_label && (
                <div>
                  <div className="text-xs text-gray-500">State</div>
                  <div className="font-medium text-gray-700">{selectedConversation.state_label}</div>
                </div>
              )}
            </div>

            {/* Booking (chat-originated) */}
            {selectedConversation.has_booking && (
              <div className="mb-6 p-4 bg-emerald-50 border border-emerald-200 rounded-lg">
                <div className="flex items-center gap-2 font-medium text-emerald-800 mb-2">
                  <Calendar size={18} />
                  Booking
                </div>
                <div className="text-sm text-emerald-700">
                  {selectedConversation.booking_status && (
                    <span className="capitalize">{selectedConversation.booking_status}</span>
                  )}
                  {(selectedConversation.lead_id || selectedConversation.booking_link) && (
                    <Link
                      href={selectedConversation.lead_id ? `/admin/calendar?leadId=${selectedConversation.lead_id}` : '/admin/calendar'}
                      className="ml-2 inline-flex items-center gap-1 text-emerald-600 hover:underline"
                    >
                      View in calendar
                      <ChevronRight size={14} />
                    </Link>
                  )}
                </div>
              </div>
            )}

            {/* Messages */}
            <h4 className="font-medium text-gray-900 mb-4">Messages ({conversationMessages.length})</h4>

            {loadingMessages ? (
              <div className="flex items-center justify-center py-8">
                <Loader2 size={24} className="animate-spin text-primary-600" />
              </div>
            ) : (
              <div className="space-y-4 max-h-96 overflow-y-auto">
                {conversationMessages.map((msg) => (
                  <div
                    key={msg.id}
                    className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}
                  >
                    <div
                      className={`max-w-[80%] rounded-lg p-3 ${msg.role === 'user'
                          ? 'bg-primary-600 text-white'
                          : msg.role === 'assistant'
                            ? 'bg-gray-100 text-gray-900'
                            : 'bg-yellow-100 text-yellow-900'
                        }`}
                    >
                      <div className="flex items-center gap-2 mb-1">
                        {msg.role === 'user' ? (
                          <User size={14} />
                        ) : msg.role === 'assistant' ? (
                          <Bot size={14} />
                        ) : (
                          <Clock size={14} />
                        )}
                        <span className="text-xs opacity-75">
                          {msg.role === 'user' ? 'User' : msg.role === 'assistant' ? 'Bot' : 'System'}
                        </span>
                        <span className="text-xs opacity-50">
                          {formatTimeOnly(msg.created_at)}
                        </span>
                      </div>
                      <p className="text-sm whitespace-pre-wrap">{msg.content}</p>

                      {/* Fine-tune: link to improve this response (opens fine-tuning page, creates entry if needed) */}
                      {msg.role === 'assistant' && (
                        <div className="mt-2 pt-2 border-t border-gray-200">
                          <Link
                            href={`/admin/fine-tuning?message=${msg.id}`}
                            className="text-xs text-primary-600 hover:text-primary-700 flex items-center gap-1"
                          >
                            <Sparkles size={12} />
                            Improve this response
                          </Link>
                        </div>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}

            {/* Actions */}
            <div className="flex justify-between items-center mt-6 pt-4 border-t flex-wrap gap-2">
              <div className="flex items-center gap-2 flex-wrap">
                {selectedConversation.has_booking && (selectedConversation.lead_id || selectedConversation.booking_link) && (
                  <Link
                    href={selectedConversation.lead_id ? `/admin/calendar?leadId=${selectedConversation.lead_id}` : '/admin/calendar'}
                    className="text-sm text-primary-600 hover:text-primary-700 flex items-center gap-1"
                  >
                    <Calendar size={14} />
                    View in calendar
                  </Link>
                )}
                {selectedConversation.has_recording && (
                  <Link
                    href={`/admin/recordings?conversation=${selectedConversation.id}`}
                    className="text-sm text-primary-600 hover:text-primary-700 flex items-center gap-1"
                  >
                    <Play size={14} />
                    View Recording
                  </Link>
                )}
                {selectedConversation.escalated && (
                  <span className="px-2 py-1 bg-red-100 text-red-700 text-xs rounded-full">
                    Escalated
                  </span>
                )}
              </div>
              <div className="ml-auto">
                <button
                  onClick={() => setShowConversationModal(false)}
                  className="px-4 py-2 bg-gray-100 text-gray-700 rounded-lg hover:bg-gray-200"
                >
                  Close
                </button>
              </div>
            </div>
          </div>
        )}
      </Modal>
    </div>
  )
}
