'use client'

import { useState, useEffect } from 'react'
import {
  Users,
  Circle,
  MessageSquare,
  AlertTriangle,
  RefreshCw,
  Loader2,
  Phone,
  Eye,
  UserX,
  Send,
} from 'lucide-react'

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

interface AgentLive {
  id: string
  name: string
  email: string
  phone_number: string | null
  role: string
  is_available: boolean
  current_status: string
  active_conversations: number
  today_conversations: number
  messages_today: number
  pending_sla_issues: number
  avg_quality_score: number | null
  bots: { id: string; name: string }[]
}

interface AgentSummary {
  total: number
  available: number
  busy: number
  offline: number
}

export default function SupervisorAgentsPage() {
  const [agents, setAgents] = useState<AgentLive[]>([])
  const [summary, setSummary] = useState<AgentSummary | null>(null)
  const [loading, setLoading] = useState(true)
  const [selectedAgent, setSelectedAgent] = useState<AgentLive | null>(null)
  const [actionLoading, setActionLoading] = useState(false)

  useEffect(() => {
    fetchAgents()
    const interval = setInterval(fetchAgents, 10000)
    return () => clearInterval(interval)
  }, [])

  const fetchAgents = async () => {
    try {
      const res = await fetch(`${API_URL}/api/supervisor/agents/live`)
      if (res.ok) {
        const data = await res.json()
        setAgents(data.agents || [])
        setSummary(data.summary || null)
      }
    } catch (err) {
      console.error('Failed to fetch agents:', err)
    } finally {
      setLoading(false)
    }
  }

  const forceOffline = async (agentId: string) => {
    const storedAgent = localStorage.getItem('agent_info')
    if (!storedAgent) return

    setActionLoading(true)
    try {
      const supervisor = JSON.parse(storedAgent)
      await fetch(`${API_URL}/api/supervisor/agents/${agentId}/force-offline?supervisor_id=${supervisor.agent_id}`, {
        method: 'POST',
      })
      await fetchAgents()
      setSelectedAgent(null)
    } catch (err) {
      console.error('Failed to force offline:', err)
    } finally {
      setActionLoading(false)
    }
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
          <h1 className="text-2xl font-bold text-gray-900">Counselor monitoring</h1>
          <p className="text-gray-500 mt-1">Real-time counselor status and performance</p>
        </div>
        <button
          onClick={fetchAgents}
          className="flex items-center gap-2 px-4 py-2 text-gray-600 hover:bg-gray-100 rounded-lg transition-colors"
        >
          <RefreshCw size={18} />
          Refresh
        </button>
      </div>

      {/* Summary Stats */}
      {summary && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          <div className="bg-white rounded-lg p-4 shadow-sm border">
            <div className="flex items-center gap-3">
              <div className="p-2 bg-gray-100 rounded-lg">
                <Users className="w-5 h-5 text-gray-600" />
              </div>
              <div>
                <p className="text-sm text-gray-500">Total</p>
                <p className="text-xl font-semibold">{summary.total}</p>
              </div>
            </div>
          </div>
          <div className="bg-white rounded-lg p-4 shadow-sm border">
            <div className="flex items-center gap-3">
              <div className="p-2 bg-green-100 rounded-lg">
                <Circle className="w-5 h-5 text-green-600 fill-green-600" />
              </div>
              <div>
                <p className="text-sm text-gray-500">Available</p>
                <p className="text-xl font-semibold text-green-600">{summary.available}</p>
              </div>
            </div>
          </div>
          <div className="bg-white rounded-lg p-4 shadow-sm border">
            <div className="flex items-center gap-3">
              <div className="p-2 bg-yellow-100 rounded-lg">
                <MessageSquare className="w-5 h-5 text-yellow-600" />
              </div>
              <div>
                <p className="text-sm text-gray-500">Busy</p>
                <p className="text-xl font-semibold text-yellow-600">{summary.busy}</p>
              </div>
            </div>
          </div>
          <div className="bg-white rounded-lg p-4 shadow-sm border">
            <div className="flex items-center gap-3">
              <div className="p-2 bg-gray-100 rounded-lg">
                <Circle className="w-5 h-5 text-gray-400" />
              </div>
              <div>
                <p className="text-sm text-gray-500">Offline</p>
                <p className="text-xl font-semibold text-gray-600">{summary.offline}</p>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Counselors table */}
      <div className="bg-white rounded-xl shadow-sm border overflow-hidden">
        <table className="w-full">
          <thead className="bg-gray-50 border-b">
            <tr>
              <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Counselor</th>
              <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Status</th>
              <th className="px-6 py-3 text-center text-xs font-medium text-gray-500 uppercase">Active</th>
              <th className="px-6 py-3 text-center text-xs font-medium text-gray-500 uppercase">Today</th>
              <th className="px-6 py-3 text-center text-xs font-medium text-gray-500 uppercase">Rating</th>
              <th className="px-6 py-3 text-center text-xs font-medium text-gray-500 uppercase">SLA</th>
              <th className="px-6 py-3 text-right text-xs font-medium text-gray-500 uppercase">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y">
            {agents.map(agent => (
              <tr key={agent.id} className="hover:bg-gray-50">
                <td className="px-6 py-4">
                  <div className="flex items-center gap-3">
                    <div className={`w-10 h-10 rounded-full flex items-center justify-center ${
                      agent.is_available ? 'bg-green-100' : 'bg-gray-100'
                    }`}>
                      <span className={`font-semibold ${
                        agent.is_available ? 'text-green-600' : 'text-gray-600'
                      }`}>
                        {agent.name.charAt(0).toUpperCase()}
                      </span>
                    </div>
                    <div>
                      <p className="font-medium text-gray-900">{agent.name}</p>
                      <p className="text-sm text-gray-500">{agent.email}</p>
                    </div>
                  </div>
                </td>
                <td className="px-6 py-4">
                  <span className={`px-3 py-1 rounded-full text-sm font-medium ${
                    agent.current_status === 'available' ? 'bg-green-100 text-green-700' :
                    agent.current_status === 'busy' ? 'bg-yellow-100 text-yellow-700' :
                    agent.current_status === 'break' ? 'bg-blue-100 text-blue-700' :
                    'bg-gray-100 text-gray-700'
                  }`}>
                    {agent.current_status}
                  </span>
                </td>
                <td className="px-6 py-4 text-center">
                  <span className="text-lg font-semibold text-gray-900">
                    {agent.active_conversations}
                  </span>
                </td>
                <td className="px-6 py-4 text-center text-gray-600">
                  {agent.today_conversations}
                </td>
                <td className="px-6 py-4 text-center">
                  {agent.avg_quality_score ? (
                    <div className="flex items-center justify-center gap-1">
                      <span className="font-medium text-gray-900">
                        {agent.avg_quality_score.toFixed(1)}
                      </span>
                      <span className="text-yellow-500">★</span>
                    </div>
                  ) : (
                    <span className="text-gray-400">-</span>
                  )}
                </td>
                <td className="px-6 py-4 text-center">
                  {agent.pending_sla_issues > 0 ? (
                    <span className="px-2 py-1 bg-red-100 text-red-700 rounded-full text-sm font-medium">
                      {agent.pending_sla_issues}
                    </span>
                  ) : (
                    <span className="text-green-600">✓</span>
                  )}
                </td>
                <td className="px-6 py-4 text-right">
                  <div className="flex items-center justify-end gap-2">
                    <button
                      onClick={() => setSelectedAgent(agent)}
                      className="p-2 text-gray-600 hover:bg-gray-100 rounded-lg"
                      title="View details"
                    >
                      <Eye size={18} />
                    </button>
                    {agent.is_available && (
                      <button
                        onClick={() => forceOffline(agent.id)}
                        className="p-2 text-orange-600 hover:bg-orange-50 rounded-lg"
                        title="Force offline"
                      >
                        <UserX size={18} />
                      </button>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Counselor detail modal */}
      {selectedAgent && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50 p-4">
          <div className="bg-white rounded-xl shadow-xl max-w-lg w-full p-6">
            <div className="flex items-start justify-between mb-4">
              <div className="flex items-center gap-4">
                <div className={`w-14 h-14 rounded-full flex items-center justify-center ${
                  selectedAgent.is_available ? 'bg-green-100' : 'bg-gray-100'
                }`}>
                  <span className={`text-xl font-semibold ${
                    selectedAgent.is_available ? 'text-green-600' : 'text-gray-600'
                  }`}>
                    {selectedAgent.name.charAt(0).toUpperCase()}
                  </span>
                </div>
                <div>
                  <h2 className="text-xl font-semibold text-gray-900">{selectedAgent.name}</h2>
                  <p className="text-gray-500">{selectedAgent.email}</p>
                </div>
              </div>
              <button
                onClick={() => setSelectedAgent(null)}
                className="text-gray-400 hover:text-gray-600"
              >
                ✕
              </button>
            </div>

            <div className="grid grid-cols-2 gap-4 mb-6">
              <div className="p-3 bg-gray-50 rounded-lg">
                <p className="text-sm text-gray-500">Status</p>
                <p className="font-semibold capitalize">{selectedAgent.current_status}</p>
              </div>
              <div className="p-3 bg-gray-50 rounded-lg">
                <p className="text-sm text-gray-500">Role</p>
                <p className="font-semibold capitalize">{selectedAgent.role}</p>
              </div>
              <div className="p-3 bg-gray-50 rounded-lg">
                <p className="text-sm text-gray-500">Active Conversations</p>
                <p className="font-semibold">{selectedAgent.active_conversations}</p>
              </div>
              <div className="p-3 bg-gray-50 rounded-lg">
                <p className="text-sm text-gray-500">Today's Conversations</p>
                <p className="font-semibold">{selectedAgent.today_conversations}</p>
              </div>
              <div className="p-3 bg-gray-50 rounded-lg">
                <p className="text-sm text-gray-500">Messages Today</p>
                <p className="font-semibold">{selectedAgent.messages_today}</p>
              </div>
              <div className="p-3 bg-gray-50 rounded-lg">
                <p className="text-sm text-gray-500">Quality Rating</p>
                <p className="font-semibold">
                  {selectedAgent.avg_quality_score?.toFixed(1) || 'N/A'} ★
                </p>
              </div>
            </div>

            {selectedAgent.bots.length > 0 && (
              <div className="mb-6">
                <p className="text-sm text-gray-500 mb-2">Assigned Bots</p>
                <div className="flex flex-wrap gap-2">
                  {selectedAgent.bots.map(bot => (
                    <span key={bot.id} className="px-3 py-1 bg-indigo-100 text-indigo-700 rounded-full text-sm">
                      {bot.name}
                    </span>
                  ))}
                </div>
              </div>
            )}

            <div className="flex justify-end gap-3">
              {selectedAgent.is_available && (
                <button
                  onClick={() => forceOffline(selectedAgent.id)}
                  disabled={actionLoading}
                  className="px-4 py-2 bg-orange-600 text-white rounded-lg hover:bg-orange-700 disabled:opacity-50 flex items-center gap-2"
                >
                  {actionLoading && <Loader2 size={16} className="animate-spin" />}
                  <UserX size={18} />
                  Force Offline
                </button>
              )}
              <button
                onClick={() => setSelectedAgent(null)}
                className="px-4 py-2 text-gray-700 hover:bg-gray-100 rounded-lg"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
