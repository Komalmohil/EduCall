'use client'

import { useState, useEffect } from 'react'
import { useRouter } from 'next/navigation'
import Link from 'next/link'
import {
  MessageSquare,
  Bot,
  Clock,
  ArrowRight,
  Loader2,
  RefreshCw,
  Inbox,
  User,
} from 'lucide-react'
import { formatDate } from '@/lib/formatDate'

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

interface Conversation {
  id: string
  session_id: string
  channel: string
  bot_id: string | null
  bot_name?: string
  control_mode: string
  agent_joined_at: string | null
  agent_messages_count: number
  started_at: string
  unread_count?: number
  last_message?: {
    role: string
    content: string
    created_at: string
  }
}

export default function ActiveConversationsPage() {
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [loading, setLoading] = useState(true)
  const router = useRouter()

  useEffect(() => {
    fetchActive()
  }, [])

  // Refetch when agent accepts a chat from queue (so this conversation appears in Active Chats)
  useEffect(() => {
    const onActiveUpdated = () => fetchActive()
    window.addEventListener('agent-active-updated', onActiveUpdated)
    return () => window.removeEventListener('agent-active-updated', onActiveUpdated)
  }, [])

  const fetchActive = async () => {
    const storedAgent = localStorage.getItem('agent_info')
    if (!storedAgent) {
      router.push('/counselor/login')
      return
    }

    try {
      const agent = JSON.parse(storedAgent)
      const res = await fetch(`${API_URL}/api/agent/active?agent_id=${agent.agent_id}`)
      if (!res.ok) throw new Error('Failed to fetch active conversations')
      const data = await res.json()
      setConversations(data.items || [])
    } catch (err) {
      console.error('Failed to fetch active conversations:', err)
    } finally {
      setLoading(false)
    }
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <Loader2 className="w-8 h-8 animate-spin text-purple-600" />
      </div>
    )
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Active Conversations</h1>
          <p className="text-gray-500 mt-1">
            {conversations.length} active conversation{conversations.length !== 1 ? 's' : ''}
          </p>
        </div>
        <button
          onClick={fetchActive}
          className="flex items-center gap-2 px-4 py-2 text-gray-600 hover:bg-gray-100 rounded-lg transition-colors"
        >
          <RefreshCw size={18} />
          Refresh
        </button>
      </div>

      {/* Conversations List */}
      {conversations.length === 0 ? (
        <div className="bg-white rounded-xl shadow-sm p-12 text-center">
          <div className="text-gray-400 mb-4">
            <Inbox size={48} className="mx-auto" />
          </div>
          <h3 className="text-lg font-medium text-gray-900 mb-2">No active conversations</h3>
          <p className="text-gray-500 mb-4">
            Take control of a conversation from the queue to start chatting.
          </p>
          <Link
            href="/counselor/queue"
            className="inline-flex items-center gap-2 px-4 py-2 bg-purple-600 text-white rounded-lg hover:bg-purple-700 transition-colors"
          >
            View Queue
            <ArrowRight size={18} />
          </Link>
        </div>
      ) : (
        <div className="space-y-4">
          {conversations.map((conv) => (
            <Link
              key={conv.id}
              href={`/counselor/chat/${conv.id}`}
              className="block bg-white rounded-xl shadow-sm border hover:border-purple-300 hover:shadow-md transition-all overflow-hidden"
            >
              <div className="p-6">
                <div className="flex items-start justify-between">
                  <div className="flex items-center gap-3">
                    <div className="w-12 h-12 bg-purple-100 rounded-xl flex items-center justify-center">
                      <MessageSquare className="text-purple-600" size={24} />
                    </div>
                    <div>
                      <div className="flex items-center gap-2">
                        <h3 className="font-semibold text-gray-900">
                          {conv.session_id.slice(0, 8)}...
                        </h3>
                        <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${
                          conv.control_mode === 'human'
                            ? 'bg-green-100 text-green-700'
                            : conv.control_mode === 'hybrid'
                            ? 'bg-yellow-100 text-yellow-700'
                            : 'bg-gray-100 text-gray-700'
                        }`}>
                          {conv.control_mode === 'human' ? 'You control' : conv.control_mode}
                        </span>
                        {conv.unread_count && conv.unread_count > 0 && (
                          <span className="px-2 py-0.5 bg-red-500 text-white rounded-full text-xs">
                            {conv.unread_count} new
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-4 text-sm text-gray-500 mt-1">
                        <div className="flex items-center gap-1">
                          <Clock size={14} />
                          Joined {conv.agent_joined_at ? formatDate(conv.agent_joined_at) : 'N/A'}
                        </div>
                        {conv.bot_name && (
                          <div className="flex items-center gap-1">
                            <Bot size={14} />
                            {conv.bot_name}
                          </div>
                        )}
                        <div className="flex items-center gap-1">
                          <User size={14} />
                          {conv.agent_messages_count} messages sent
                        </div>
                      </div>
                    </div>
                  </div>
                  <ArrowRight className="text-gray-400" size={20} />
                </div>

                {/* Last message preview */}
                {conv.last_message && (
                  <div className="mt-4 p-3 bg-gray-50 rounded-lg">
                    <p className="text-sm text-gray-600 line-clamp-2">
                      <span className="font-medium capitalize">{conv.last_message.role}: </span>
                      {conv.last_message.content}
                    </p>
                    <p className="text-xs text-gray-400 mt-1">
                      {formatDate(conv.last_message.created_at)}
                    </p>
                  </div>
                )}
              </div>
            </Link>
          ))}
        </div>
      )}
    </div>
  )
}
