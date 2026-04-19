'use client'

import { useState, useEffect, useRef } from 'react'
import { createPortal } from 'react-dom'
import { useRouter } from 'next/navigation'
import {
  Clock,
  MessageSquare,
  Bot,
  AlertCircle,
  ArrowRight,
  Loader2,
  RefreshCw,
  Inbox,
  X,
  User,
  Eye,
  CheckCircle,
  XCircle,
} from 'lucide-react'
import { formatDate, formatTimeOnly } from '@/lib/formatDate'

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'
const WS_URL = process.env.NEXT_PUBLIC_WS_URL || (API_URL.replace(/^http/, 'ws'))

interface QueueItem {
  id: string
  conversation_id: string
  bot_id: string | null
  bot_name?: string
  priority: number
  reason: string | null
  status: string
  created_at: string
  source?: 'escalation' | 'transfer'
  transfer_id?: string
  from_agent_name?: string
  conversation?: {
    id: string
    session_id: string
    channel: string
    page_url: string | null
    started_at: string
  }
  recent_messages?: Array<{
    role: string
    content: string
    created_at: string
  }>
}

interface HistoryMessage {
  id: string
  role: string
  content: string
  created_at: string
}

export default function QueuePage() {
  const [queue, setQueue] = useState<QueueItem[]>([])
  const [loading, setLoading] = useState(true)
  const [takingControl, setTakingControl] = useState<string | null>(null)
  const [decliningId, setDecliningId] = useState<string | null>(null)
  const [viewItem, setViewItem] = useState<QueueItem | null>(null)
  const [viewMessages, setViewMessages] = useState<HistoryMessage[]>([])
  const [loadingHistory, setLoadingHistory] = useState(false)
  const [showAutoRefreshToast, setShowAutoRefreshToast] = useState(false)
  const router = useRouter()
  const viewItemRef = useRef<QueueItem | null>(null)
  viewItemRef.current = viewItem
  const fetchQueueRef = useRef<() => void>(() => {})
  const refreshTimeoutsRef = useRef<ReturnType<typeof setTimeout>[]>([])
  const autoRefreshToastTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  const triggerQueueRefresh = () => {
    const run = () => fetchQueueRef.current()
    refreshTimeoutsRef.current.forEach((t) => clearTimeout(t))
    refreshTimeoutsRef.current = []
    run()
    if (autoRefreshToastTimeoutRef.current) clearTimeout(autoRefreshToastTimeoutRef.current)
    setShowAutoRefreshToast(true)
    autoRefreshToastTimeoutRef.current = setTimeout(() => {
      autoRefreshToastTimeoutRef.current = null
      setShowAutoRefreshToast(false)
    }, 2500)
    const t2 = setTimeout(() => {
      refreshTimeoutsRef.current = refreshTimeoutsRef.current.filter((x) => x !== t2)
      run()
    }, 800)
    refreshTimeoutsRef.current.push(t2)
  }

  useEffect(() => {
    fetchQueue()
  }, [])

  useEffect(() => {
    return () => {
      refreshTimeoutsRef.current.forEach((t) => clearTimeout(t))
      refreshTimeoutsRef.current = []
      if (autoRefreshToastTimeoutRef.current) clearTimeout(autoRefreshToastTimeoutRef.current)
    }
  }, [])

  // When user returns to this tab, refresh queue
  useEffect(() => {
    const onVisibilityChange = () => {
      if (document.visibilityState === 'visible') fetchQueueRef.current()
    }
    document.addEventListener('visibilitychange', onVisibilityChange)
    return () => document.removeEventListener('visibilitychange', onVisibilityChange)
  }, [])

  // Poll queue every 5s when page is visible (fallback if WebSocket or event misses)
  useEffect(() => {
    const interval = setInterval(() => {
      if (typeof document !== 'undefined' && document.visibilityState === 'visible') {
        fetchQueueRef.current()
      }
    }, 5000)
    return () => clearInterval(interval)
  }, [])

  // Listen for events from layout's single agent WebSocket — refresh queue when another agent accepts
  useEffect(() => {
    const onQueueUpdated = () => triggerQueueRefresh()
    const onConversationTaken = (e: Event) => {
      const { conversation_id } = (e as CustomEvent).detail || {}
      if (conversation_id) {
        setQueue(prev => prev.filter(item => item.conversation_id !== conversation_id))
        if (viewItemRef.current?.conversation_id === conversation_id) {
          closeViewModal()
        }
        // Always refetch queue so list matches server (avoids two agents joining same chat)
        setTimeout(() => fetchQueueRef.current(), 0)
      }
    }
    const onTransferAccepted = (e: Event) => {
      const { conversation_id, transfer_id } = (e as CustomEvent).detail || {}
      setQueue(prev => prev.filter(item => {
        if (conversation_id && item.conversation_id === conversation_id) return false
        if (transfer_id && item.transfer_id === transfer_id) return false
        return true
      }))
      if (viewItemRef.current?.conversation_id === conversation_id || viewItemRef.current?.transfer_id === transfer_id) {
        closeViewModal()
      }
      setTimeout(() => fetchQueueRef.current(), 0)
    }
    window.addEventListener('agent-queue-updated', onQueueUpdated)
    window.addEventListener('agent-conversation-taken', onConversationTaken)
    window.addEventListener('agent-transfer-accepted', onTransferAccepted)
    return () => {
      window.removeEventListener('agent-queue-updated', onQueueUpdated)
      window.removeEventListener('agent-conversation-taken', onConversationTaken)
      window.removeEventListener('agent-transfer-accepted', onTransferAccepted)
    }
  }, [])

  const fetchQueue = async () => {
    const storedAgent = localStorage.getItem('agent_info')
    if (!storedAgent) {
      router.push('/counselor/login')
      return
    }

    try {
      const agent = JSON.parse(storedAgent)
      const res = await fetch(`${API_URL}/api/agent/queue?agent_id=${agent.agent_id}`)
      if (!res.ok) throw new Error('Failed to fetch queue')
      const data = await res.json()
      setQueue(data.items || [])
    } catch (err) {
      console.error('Failed to fetch queue:', err)
    } finally {
      setLoading(false)
    }
  }
  fetchQueueRef.current = fetchQueue

  const openViewChat = async (item: QueueItem) => {
    setViewItem(item)
    setViewMessages([])
    setLoadingHistory(true)
    try {
      const res = await fetch(`${API_URL}/api/agent/conversations/${item.conversation_id}/history`)
      if (res.ok) {
        const data = await res.json()
        setViewMessages(data.messages || [])
      }
    } catch (err) {
      console.error('Failed to load conversation history:', err)
    } finally {
      setLoadingHistory(false)
    }
  }

  const closeViewModal = () => {
    setViewItem(null)
    setViewMessages([])
  }

  const handleTakeControl = async (item: QueueItem) => {
    const storedAgent = localStorage.getItem('agent_info')
    if (!storedAgent) return

    setTakingControl(item.conversation_id)

    try {
      const agent = JSON.parse(storedAgent)
      if (item.source === 'transfer' && item.transfer_id) {
        const res = await fetch(
          `${API_URL}/api/agent-features/transfers/${item.transfer_id}/accept`,
          { method: 'POST' }
        )
        if (!res.ok) {
          const data = await res.json().catch(() => ({}))
          const msg = typeof data.detail === 'string' ? data.detail : Array.isArray(data.detail) ? (data.detail[0]?.msg ?? data.detail[0]) : 'Failed to accept transfer'
          throw new Error(msg)
        }
      } else {
        const res = await fetch(
          `${API_URL}/api/agent/conversations/${item.conversation_id}/take-control?agent_id=${agent.agent_id}`,
          { method: 'POST' }
        )
        if (!res.ok) {
          const data = await res.json()
          throw new Error(data.detail || 'Failed to take control')
        }
      }
      closeViewModal()
      // So Active Chats list and badge update immediately with the accepted conversation
      window.dispatchEvent(new CustomEvent('agent-active-updated'))
      router.push(`/counselor/chat/${item.conversation_id}`)
    } catch (err: any) {
      alert(err.message)
      setTakingControl(null)
    }
  }

  const handleDecline = async (item: QueueItem) => {
    const storedAgent = localStorage.getItem('agent_info')
    if (!storedAgent) return
    const isTransfer = item.source === 'transfer' && item.transfer_id
    const message = isTransfer
      ? 'Decline this transfer?'
      : 'Decline this conversation? It will be returned to the AI bot.'
    if (!confirm(message)) return

    setDecliningId(item.conversation_id)
    try {
      const agent = JSON.parse(storedAgent)
      if (isTransfer) {
        const res = await fetch(
          `${API_URL}/api/agent-features/transfers/${item.transfer_id}/decline`,
          { method: 'POST' }
        )
        if (!res.ok) {
          const data = await res.json()
          throw new Error(data.detail || 'Failed to decline transfer')
        }
      } else {
        const res = await fetch(
          `${API_URL}/api/agent/conversations/${item.conversation_id}/decline?agent_id=${agent.agent_id}`,
          { method: 'POST' }
        )
        if (!res.ok) {
          const data = await res.json()
          throw new Error(data.detail || 'Failed to decline')
        }
      }
      closeViewModal()
      await fetchQueue()
    } catch (err: any) {
      alert(err.message)
    } finally {
      setDecliningId(null)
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
    <div className="space-y-6 relative">
      {/* Auto-refresh toast — commented out
      {showAutoRefreshToast && (
        <div
          className="fixed top-20 left-1/2 -translate-x-1/2 z-50 flex items-center gap-2 px-4 py-2.5 bg-purple-300 text-white text-sm font-medium rounded-lg shadow-lg"
          role="status"
          aria-live="polite"
        >
          <RefreshCw size={18} className="shrink-0" />
          Queue refreshed automatically
        </div>
      )}
      */}

      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Counseling handoff queue</h1>
          <p className="text-gray-500 mt-1">
            {queue.length} conversation{queue.length !== 1 ? 's' : ''} waiting for a counselor
          </p>
        </div>
        <button
          onClick={fetchQueue}
          className="flex items-center gap-2 px-4 py-2 text-gray-600 hover:bg-gray-100 rounded-lg transition-colors"
        >
          <RefreshCw size={18} />
          Refresh
        </button>
      </div>

      {/* Queue List */}
      {queue.length === 0 ? (
        <div className="bg-white rounded-xl shadow-sm p-12 text-center">
          <div className="text-gray-400 mb-4">
            <Inbox size={48} className="mx-auto" />
          </div>
          <h3 className="text-lg font-medium text-gray-900 mb-2">Queue is empty</h3>
          <p className="text-gray-500">
            No conversations are waiting for assistance right now.
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          {queue.map((item) => (
            <div
              key={item.id}
              className="bg-white rounded-xl shadow-sm border hover:border-purple-300 transition-colors overflow-hidden"
            >
              <div className="p-6">
                <div className="flex items-start justify-between mb-4">
                  <div className="flex items-center gap-3">
                    <div className={`w-12 h-12 rounded-xl flex items-center justify-center ${
                      item.priority > 0 ? 'bg-orange-100' : 'bg-purple-100'
                    }`}>
                      {item.priority > 0 ? (
                        <AlertCircle className="text-orange-600" size={24} />
                      ) : (
                        <MessageSquare className="text-purple-600" size={24} />
                      )}
                    </div>
                    <div>
                      <div className="flex items-center gap-2">
                        <h3 className="font-semibold text-gray-900">
                          Conversation {item.conversation?.session_id?.slice(0, 8)}...
                        </h3>
                        {item.source === 'transfer' && item.from_agent_name && (
                          <span className="px-2 py-0.5 bg-blue-100 text-blue-700 text-xs rounded-full">
                            Transfer from {item.from_agent_name}
                          </span>
                        )}
                        {item.priority > 0 && (
                          <span className="px-2 py-0.5 bg-orange-100 text-orange-700 text-xs rounded-full">
                            Priority
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-4 text-sm text-gray-500 mt-1">
                        <div className="flex items-center gap-1">
                          <Clock size={14} />
                          {formatDate(item.created_at)}
                        </div>
                        {item.bot_name && (
                          <div className="flex items-center gap-1">
                            <Bot size={14} />
                            {item.bot_name}
                          </div>
                        )}
                        <span className="px-2 py-0.5 bg-gray-100 text-gray-600 rounded text-xs">
                          {item.conversation?.channel || 'chat'}
                        </span>
                      </div>
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => openViewChat(item)}
                      className="flex items-center gap-2 px-4 py-2 bg-gray-100 text-gray-700 rounded-lg hover:bg-gray-200 transition-colors"
                      title="View full conversation"
                    >
                      <Eye size={18} />
                      View chat
                    </button>
                    <button
                      onClick={() => handleTakeControl(item)}
                      disabled={takingControl === item.conversation_id}
                      className="flex items-center gap-2 px-4 py-2 bg-green-600 text-white rounded-lg hover:bg-green-700 transition-colors disabled:opacity-50"
                      title="Accept and take control"
                    >
                      {takingControl === item.conversation_id ? (
                        <>
                          <Loader2 size={18} className="animate-spin" />
                          Accepting...
                        </>
                      ) : (
                        <>
                          <CheckCircle size={18} />
                          Accept
                        </>
                      )}
                    </button>
                    <button
                      onClick={() => handleDecline(item)}
                      disabled={decliningId === item.conversation_id}
                      className="flex items-center gap-2 px-4 py-2 bg-red-100 text-red-700 rounded-lg hover:bg-red-200 transition-colors disabled:opacity-50"
                      title="Decline (return to AI)"
                    >
                      {decliningId === item.conversation_id ? (
                        <Loader2 size={18} className="animate-spin" />
                      ) : (
                        <>
                          <XCircle size={18} />
                          Reject
                        </>
                      )}
                    </button>
                  </div>
                </div>

                {/* Escalation reason */}
                {item.reason && (
                  <div className="mb-4 p-3 bg-yellow-50 border border-yellow-200 rounded-lg">
                    <p className="text-sm text-yellow-800">
                      <strong>Reason:</strong> {item.reason}
                    </p>
                  </div>
                )}

                {/* Recent messages preview */}
                {item.recent_messages && item.recent_messages.length > 0 && (
                  <div className="border-t pt-4 mt-4">
                    <h4 className="text-sm font-medium text-gray-700 mb-2">Recent Messages</h4>
                    <div className="space-y-2">
                      {item.recent_messages.map((msg, idx) => (
                        <div
                          key={idx}
                          className={`p-3 rounded-lg text-sm ${
                            msg.role === 'user'
                              ? 'bg-gray-100 text-gray-800'
                              : 'bg-purple-50 text-purple-800'
                          }`}
                        >
                          <span className="font-medium capitalize">{msg.role}: </span>
                          {msg.content.length > 150
                            ? msg.content.slice(0, 150) + '...'
                            : msg.content}
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* View chat modal */}
      {viewItem && (
        <div className="fixed inset-0 z-50 overflow-y-auto">
          <div className="flex min-h-full items-center justify-center p-4">
            <div className="fixed inset-0 bg-black/50" onClick={closeViewModal} />
            <div className="relative bg-white rounded-xl shadow-xl w-full max-w-2xl max-h-[90vh] overflow-hidden flex flex-col">
              <div className="border-b px-6 py-4 flex items-center justify-between flex-shrink-0">
                <h3 className="text-lg font-semibold text-gray-900">
                  {viewItem.source === 'transfer' && viewItem.from_agent_name
                    ? `Transfer from ${viewItem.from_agent_name}`
                    : 'Conversation'
                  } — {viewItem.bot_name || 'Chat'} · {viewItem.conversation?.channel || 'chat'}
                </h3>
                <button onClick={closeViewModal} className="text-gray-400 hover:text-gray-600 p-1">
                  <X size={20} />
                </button>
              </div>
              <div className="flex-1 overflow-y-auto p-6">
                {viewItem.reason && (
                  <div className="mb-4 p-3 bg-amber-50 border border-amber-200 rounded-lg">
                    <p className="text-sm text-amber-800"><strong>Reason:</strong> {viewItem.reason}</p>
                  </div>
                )}
                {loadingHistory ? (
                  <div className="flex items-center justify-center py-12">
                    <Loader2 size={28} className="animate-spin text-purple-600" />
                  </div>
                ) : (
                  <div className="space-y-4">
                    {viewMessages.length === 0 ? (
                      <p className="text-gray-500 text-sm">No messages in this conversation yet.</p>
                    ) : (
                      viewMessages.map((msg) => (
                        <div
                          key={msg.id}
                          className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}
                        >
                          <div
                            className={`max-w-[85%] rounded-lg p-3 text-sm ${
                              msg.role === 'user'
                                ? 'bg-purple-600 text-white'
                                : msg.role === 'assistant' || msg.role === 'agent'
                                ? 'bg-gray-100 text-gray-900'
                                : 'bg-gray-50 text-gray-600 border border-gray-200'
                            }`}
                          >
                            <div className="flex items-center gap-2 mb-1">
                              {msg.role === 'user' ? <User size={14} /> : <Bot size={14} />}
                              <span className="font-medium capitalize text-xs">
                                {msg.role === 'user' ? 'Student' : msg.role === 'agent' ? 'Counselor' : msg.role}
                              </span>
                              <span className="text-xs opacity-75">
                                {formatTimeOnly(msg.created_at)}
                              </span>
                            </div>
                            <p className="whitespace-pre-wrap">{msg.content}</p>
                          </div>
                        </div>
                      ))
                    )}
                  </div>
                )}
              </div>
              <div className="border-t px-6 py-4 flex items-center justify-end gap-2 flex-shrink-0 bg-gray-50">
                <button
                  onClick={() => handleDecline(viewItem)}
                  disabled={decliningId === viewItem.conversation_id}
                  className="flex items-center gap-2 px-4 py-2 bg-red-100 text-red-700 rounded-lg hover:bg-red-200 disabled:opacity-50"
                >
                  {decliningId === viewItem.conversation_id ? (
                    <Loader2 size={18} className="animate-spin" />
                  ) : (
                    <><XCircle size={18} /> Reject</>
                  )}
                </button>
                <button
                  onClick={() => handleTakeControl(viewItem)}
                  disabled={takingControl === viewItem.conversation_id}
                  className="flex items-center gap-2 px-4 py-2 bg-green-600 text-white rounded-lg hover:bg-green-700 disabled:opacity-50"
                >
                  {takingControl === viewItem.conversation_id ? (
                    <Loader2 size={18} className="animate-spin" />
                  ) : (
                    <><CheckCircle size={18} /> {viewItem.source === 'transfer' ? 'Accept transfer' : 'Accept & take control'}</>
                  )}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
