'use client'

import { useState, useEffect } from 'react'
import { useRouter } from 'next/navigation'
import {
  MessageSquare,
  Clock,
  User,
  Bot,
  ArrowRightLeft,
  Eye,
  Send,
  RefreshCw,
  Loader2,
  Inbox,
} from 'lucide-react'

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

interface Conversation {
  id: string
  session_id: string
  channel: string
  control_mode: string
  bot_name: string | null
  agent_name: string | null
  assigned_agent_id: string | null
  handle_time_seconds?: number
  wait_time_seconds?: number
  started_at: string
  last_message?: {
    role: string
    content: string
    created_at: string
  }
}

interface LiveData {
  in_queue: Conversation[]
  active: Conversation[]
  total_in_queue: number
  total_active: number
}

export default function SupervisorConversationsPage() {
  const [data, setData] = useState<LiveData | null>(null)
  const [loading, setLoading] = useState(true)
  const [selectedConv, setSelectedConv] = useState<Conversation | null>(null)
  const [whisperContent, setWhisperContent] = useState('')
  const [reassignAgentId, setReassignAgentId] = useState('')
  const [agents, setAgents] = useState<{ id: string; name: string }[]>([])
  const [showReassignModal, setShowReassignModal] = useState(false)
  const [showWhisperModal, setShowWhisperModal] = useState(false)
  const [actionLoading, setActionLoading] = useState(false)
  const router = useRouter()

  useEffect(() => {
    fetchData()
    fetchAgents()
    const interval = setInterval(fetchData, 5000)
    return () => clearInterval(interval)
  }, [])

  const fetchData = async () => {
    try {
      const res = await fetch(`${API_URL}/api/supervisor/conversations/live`)
      if (res.ok) {
        const result = await res.json()
        setData(result)
      }
    } catch (err) {
      console.error('Failed to fetch conversations:', err)
    } finally {
      setLoading(false)
    }
  }

  const fetchAgents = async () => {
    try {
      const res = await fetch(`${API_URL}/api/agents?is_active=true`)
      if (res.ok) {
        const result = await res.json()
        setAgents(result.items?.map((a: any) => ({ id: a.id, name: a.name })) || [])
      }
    } catch (err) {
      console.error('Failed to fetch agents:', err)
    }
  }

  const reassignConversation = async () => {
    if (!selectedConv || !reassignAgentId) return

    const storedAgent = localStorage.getItem('agent_info')
    if (!storedAgent) return

    setActionLoading(true)
    try {
      const supervisor = JSON.parse(storedAgent)
      await fetch(
        `${API_URL}/api/supervisor/conversations/${selectedConv.id}/reassign?to_agent_id=${reassignAgentId}&supervisor_id=${supervisor.agent_id}`,
        { method: 'POST' }
      )
      await fetchData()
      setShowReassignModal(false)
      setSelectedConv(null)
      setReassignAgentId('')
    } catch (err) {
      console.error('Failed to reassign:', err)
    } finally {
      setActionLoading(false)
    }
  }

  const sendWhisper = async () => {
    if (!selectedConv || !whisperContent.trim() || !selectedConv.assigned_agent_id) return

    const storedAgent = localStorage.getItem('agent_info')
    if (!storedAgent) return

    setActionLoading(true)
    try {
      const supervisor = JSON.parse(storedAgent)
      await fetch(
        `${API_URL}/api/agent-features/whisper/${selectedConv.id}?from_agent_id=${supervisor.agent_id}&to_agent_id=${selectedConv.assigned_agent_id}`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ content: whisperContent }),
        }
      )
      setShowWhisperModal(false)
      setWhisperContent('')
      alert('Whisper sent!')
    } catch (err) {
      console.error('Failed to send whisper:', err)
    } finally {
      setActionLoading(false)
    }
  }

  const formatDuration = (seconds: number) => {
    if (seconds < 60) return `${Math.round(seconds)}s`
    if (seconds < 3600) return `${Math.round(seconds / 60)}m ${Math.round(seconds % 60)}s`
    return `${Math.round(seconds / 3600)}h ${Math.round((seconds % 3600) / 60)}m`
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <Loader2 className="w-8 h-8 animate-spin text-indigo-600" />
      </div>
    )
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Live Conversations</h1>
          <p className="text-gray-500 mt-1">
            {data?.total_active || 0} active, {data?.total_in_queue || 0} in queue
          </p>
        </div>
        <button
          onClick={fetchData}
          className="flex items-center gap-2 px-4 py-2 text-gray-600 hover:bg-gray-100 rounded-lg"
        >
          <RefreshCw size={18} />
          Refresh
        </button>
      </div>

      {/* In Queue */}
      <div className="bg-white rounded-xl shadow-sm border overflow-hidden">
        <div className="p-4 border-b bg-orange-50">
          <h2 className="font-semibold text-orange-800 flex items-center gap-2">
            <Clock size={18} />
            Waiting in Queue ({data?.total_in_queue || 0})
          </h2>
        </div>
        {!data?.in_queue?.length ? (
          <div className="p-8 text-center text-gray-500">
            <Inbox size={32} className="mx-auto mb-2 text-gray-400" />
            <p>No conversations waiting</p>
          </div>
        ) : (
          <div className="divide-y">
            {data.in_queue.map(conv => (
              <div key={conv.id} className="p-4 hover:bg-gray-50 flex items-center justify-between">
                <div className="flex items-center gap-4">
                  <div className="w-10 h-10 bg-orange-100 rounded-full flex items-center justify-center">
                    <Clock className="text-orange-600" size={20} />
                  </div>
                  <div>
                    <p className="font-medium text-gray-900">{conv.session_id.slice(0, 12)}...</p>
                    <div className="flex items-center gap-3 text-sm text-gray-500">
                      {conv.bot_name && (
                        <span className="flex items-center gap-1">
                          <Bot size={14} /> {conv.bot_name}
                        </span>
                      )}
                      <span className="text-orange-600">
                        Waiting: {conv.wait_time_seconds ? formatDuration(conv.wait_time_seconds) : '-'}
                      </span>
                    </div>
                  </div>
                </div>
                <button
                  onClick={() => {
                    setSelectedConv(conv)
                    setShowReassignModal(true)
                  }}
                  className="px-3 py-2 bg-indigo-600 text-white rounded-lg hover:bg-indigo-700 flex items-center gap-2"
                >
                  <ArrowRightLeft size={16} />
                  Assign
                </button>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Active Conversations */}
      <div className="bg-white rounded-xl shadow-sm border overflow-hidden">
        <div className="p-4 border-b bg-green-50">
          <h2 className="font-semibold text-green-800 flex items-center gap-2">
            <MessageSquare size={18} />
            Active Conversations ({data?.total_active || 0})
          </h2>
        </div>
        {!data?.active?.length ? (
          <div className="p-8 text-center text-gray-500">
            <MessageSquare size={32} className="mx-auto mb-2 text-gray-400" />
            <p>No active counselor conversations</p>
          </div>
        ) : (
          <div className="divide-y">
            {data.active.map(conv => (
              <div key={conv.id} className="p-4 hover:bg-gray-50">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-4">
                    <div className="w-10 h-10 bg-green-100 rounded-full flex items-center justify-center">
                      <MessageSquare className="text-green-600" size={20} />
                    </div>
                    <div>
                      <p className="font-medium text-gray-900">{conv.session_id.slice(0, 12)}...</p>
                      <div className="flex items-center gap-3 text-sm text-gray-500">
                        <span className="flex items-center gap-1">
                          <User size={14} /> {conv.agent_name || 'Unknown'}
                        </span>
                        {conv.bot_name && (
                          <span className="flex items-center gap-1">
                            <Bot size={14} /> {conv.bot_name}
                          </span>
                        )}
                        <span>
                          Handle time: {conv.handle_time_seconds ? formatDuration(conv.handle_time_seconds) : '-'}
                        </span>
                      </div>
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => {
                        setSelectedConv(conv)
                        setShowWhisperModal(true)
                      }}
                      className="p-2 text-indigo-600 hover:bg-indigo-50 rounded-lg"
                      title="Send whisper"
                    >
                      <Send size={18} />
                    </button>
                    <button
                      onClick={() => {
                        setSelectedConv(conv)
                        setShowReassignModal(true)
                      }}
                      className="p-2 text-gray-600 hover:bg-gray-100 rounded-lg"
                      title="Reassign"
                    >
                      <ArrowRightLeft size={18} />
                    </button>
                    <button
                      onClick={() => router.push(`/supervisor/conversations/${conv.id}`)}
                      className="p-2 text-gray-600 hover:bg-gray-100 rounded-lg"
                      title="Monitor"
                    >
                      <Eye size={18} />
                    </button>
                  </div>
                </div>
                {conv.last_message && (
                  <div className="mt-3 p-3 bg-gray-50 rounded-lg ml-14">
                    <p className="text-sm text-gray-600">
                      <span className="font-medium capitalize">{conv.last_message.role}:</span>{' '}
                      {conv.last_message.content}
                    </p>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Reassign Modal */}
      {showReassignModal && selectedConv && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50 p-4">
          <div className="bg-white rounded-xl shadow-xl max-w-md w-full p-6">
            <h2 className="text-xl font-semibold text-gray-900 mb-4">
              {selectedConv.assigned_agent_id ? 'Reassign' : 'Assign'} Conversation
            </h2>
            <p className="text-gray-500 mb-4">
              Select a counselor to handle this conversation.
            </p>
            <select
              value={reassignAgentId}
              onChange={(e) => setReassignAgentId(e.target.value)}
              className="w-full px-3 py-2 border rounded-lg mb-4"
            >
              <option value="">Select a counselor...</option>
              {agents
                .filter(a => a.id !== selectedConv.assigned_agent_id)
                .map(agent => (
                  <option key={agent.id} value={agent.id}>{agent.name}</option>
                ))}
            </select>
            <div className="flex justify-end gap-3">
              <button
                onClick={() => {
                  setShowReassignModal(false)
                  setSelectedConv(null)
                  setReassignAgentId('')
                }}
                className="px-4 py-2 text-gray-700 hover:bg-gray-100 rounded-lg"
              >
                Cancel
              </button>
              <button
                onClick={reassignConversation}
                disabled={!reassignAgentId || actionLoading}
                className="px-4 py-2 bg-indigo-600 text-white rounded-lg hover:bg-indigo-700 disabled:opacity-50 flex items-center gap-2"
              >
                {actionLoading && <Loader2 size={16} className="animate-spin" />}
                {selectedConv.assigned_agent_id ? 'Reassign' : 'Assign'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Whisper Modal */}
      {showWhisperModal && selectedConv && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50 p-4">
          <div className="bg-white rounded-xl shadow-xl max-w-md w-full p-6">
            <h2 className="text-xl font-semibold text-gray-900 mb-2">
              Send Whisper to {selectedConv.agent_name}
            </h2>
            <p className="text-gray-500 mb-4">
              This message will only be visible to the counselor, not the student.
            </p>
            <textarea
              value={whisperContent}
              onChange={(e) => setWhisperContent(e.target.value)}
              placeholder="Type your suggestion or instruction..."
              rows={4}
              className="w-full px-3 py-2 border rounded-lg mb-4"
            />
            <div className="flex justify-end gap-3">
              <button
                onClick={() => {
                  setShowWhisperModal(false)
                  setWhisperContent('')
                }}
                className="px-4 py-2 text-gray-700 hover:bg-gray-100 rounded-lg"
              >
                Cancel
              </button>
              <button
                onClick={sendWhisper}
                disabled={!whisperContent.trim() || actionLoading}
                className="px-4 py-2 bg-indigo-600 text-white rounded-lg hover:bg-indigo-700 disabled:opacity-50 flex items-center gap-2"
              >
                {actionLoading && <Loader2 size={16} className="animate-spin" />}
                <Send size={16} />
                Send Whisper
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
