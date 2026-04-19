'use client'

import { useState, useEffect } from 'react'
import Link from 'next/link'
import {
  Users,
  MessageSquare,
  Clock,
  AlertTriangle,
  TrendingUp,
  Star,
  Activity,
  ArrowRight,
  RefreshCw,
  Loader2,
} from 'lucide-react'

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

interface AgentLive {
  id: string
  name: string
  is_available: boolean
  current_status: string
  active_conversations: number
  today_conversations: number
  messages_today: number
  pending_sla_issues: number
}

interface QueueStats {
  pending_count: number
  avg_wait_seconds: number
  longest_wait_seconds: number
  today_escalations: number
  today_completed: number
}

interface SLADashboard {
  breach_count: number
  warning_count: number
  active_breaches: any[]
}

export default function SupervisorOverviewPage() {
  const [agents, setAgents] = useState<AgentLive[]>([])
  const [queueStats, setQueueStats] = useState<QueueStats | null>(null)
  const [slaData, setSlaData] = useState<SLADashboard | null>(null)
  const [loading, setLoading] = useState(true)
  const [lastUpdated, setLastUpdated] = useState<Date>(new Date())

  useEffect(() => {
    fetchData()
    const interval = setInterval(fetchData, 15000)
    return () => clearInterval(interval)
  }, [])

  const fetchData = async () => {
    try {
      const [agentsRes, queueRes, slaRes] = await Promise.all([
        fetch(`${API_URL}/api/supervisor/agents/live`),
        fetch(`${API_URL}/api/supervisor/queue/stats`),
        fetch(`${API_URL}/api/supervisor/sla/dashboard`),
      ])

      if (agentsRes.ok) {
        const data = await agentsRes.json()
        setAgents(data.agents || [])
      }

      if (queueRes.ok) {
        const data = await queueRes.json()
        setQueueStats(data)
      }

      if (slaRes.ok) {
        const data = await slaRes.json()
        setSlaData(data)
      }

      setLastUpdated(new Date())
    } catch (err) {
      console.error('Failed to fetch data:', err)
    } finally {
      setLoading(false)
    }
  }

  const formatDuration = (seconds: number) => {
    if (seconds < 60) return `${Math.round(seconds)}s`
    if (seconds < 3600) return `${Math.round(seconds / 60)}m`
    return `${Math.round(seconds / 3600)}h ${Math.round((seconds % 3600) / 60)}m`
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <Loader2 className="w-8 h-8 animate-spin text-indigo-600" />
      </div>
    )
  }

  const availableAgents = agents.filter(a => a.is_available).length
  const totalActive = agents.reduce((sum, a) => sum + a.active_conversations, 0)

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Real-Time Overview</h1>
          <p className="text-gray-500 mt-1">
            Last updated: {lastUpdated.toLocaleTimeString()}
          </p>
        </div>
        <button
          onClick={fetchData}
          className="flex items-center gap-2 px-4 py-2 text-gray-600 hover:bg-gray-100 rounded-lg transition-colors"
        >
          <RefreshCw size={18} />
          Refresh
        </button>
      </div>

      {/* Key Metrics */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-white rounded-xl p-6 shadow-sm border">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm text-gray-500">Counselors online</p>
              <p className="text-3xl font-bold text-gray-900 mt-1">
                {availableAgents}/{agents.length}
              </p>
            </div>
            <div className="p-3 bg-green-100 rounded-xl">
              <Users className="text-green-600" size={24} />
            </div>
          </div>
        </div>

        <div className="bg-white rounded-xl p-6 shadow-sm border">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm text-gray-500">Active Conversations</p>
              <p className="text-3xl font-bold text-gray-900 mt-1">{totalActive}</p>
            </div>
            <div className="p-3 bg-blue-100 rounded-xl">
              <MessageSquare className="text-blue-600" size={24} />
            </div>
          </div>
        </div>

        <div className="bg-white rounded-xl p-6 shadow-sm border">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm text-gray-500">Queue Wait</p>
              <p className="text-3xl font-bold text-gray-900 mt-1">
                {queueStats ? formatDuration(queueStats.avg_wait_seconds) : '0s'}
              </p>
            </div>
            <div className="p-3 bg-orange-100 rounded-xl">
              <Clock className="text-orange-600" size={24} />
            </div>
          </div>
          <p className="text-xs text-gray-500 mt-2">
            {queueStats?.pending_count || 0} in queue
          </p>
        </div>

        <div className={`rounded-xl p-6 shadow-sm border ${
          (slaData?.breach_count || 0) > 0 ? 'bg-red-50 border-red-200' : 'bg-white'
        }`}>
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm text-gray-500">SLA Breaches</p>
              <p className={`text-3xl font-bold mt-1 ${
                (slaData?.breach_count || 0) > 0 ? 'text-red-600' : 'text-gray-900'
              }`}>
                {slaData?.breach_count || 0}
              </p>
            </div>
            <div className={`p-3 rounded-xl ${
              (slaData?.breach_count || 0) > 0 ? 'bg-red-100' : 'bg-gray-100'
            }`}>
              <AlertTriangle className={
                (slaData?.breach_count || 0) > 0 ? 'text-red-600' : 'text-gray-600'
              } size={24} />
            </div>
          </div>
          {(slaData?.warning_count || 0) > 0 && (
            <p className="text-xs text-orange-600 mt-2">
              {slaData?.warning_count} warnings
            </p>
          )}
        </div>
      </div>

      {/* Agent Status Grid */}
      <div className="bg-white rounded-xl shadow-sm border overflow-hidden">
        <div className="p-4 border-b flex items-center justify-between">
          <h2 className="font-semibold text-gray-900">Counselor status</h2>
          <Link
            href="/supervisor/agents"
            className="text-sm text-indigo-600 hover:text-indigo-700 flex items-center gap-1"
          >
            View all <ArrowRight size={14} />
          </Link>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead className="bg-gray-50">
              <tr>
                <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Counselor</th>
                <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Status</th>
                <th className="px-4 py-3 text-center text-xs font-medium text-gray-500 uppercase">Active</th>
                <th className="px-4 py-3 text-center text-xs font-medium text-gray-500 uppercase">Today</th>
                <th className="px-4 py-3 text-center text-xs font-medium text-gray-500 uppercase">Messages</th>
                <th className="px-4 py-3 text-center text-xs font-medium text-gray-500 uppercase">SLA Issues</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {agents.slice(0, 6).map(agent => (
                <tr key={agent.id} className="hover:bg-gray-50">
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-3">
                      <div className={`w-2 h-2 rounded-full ${
                        agent.is_available ? 'bg-green-500' : 'bg-gray-400'
                      }`} />
                      <span className="font-medium text-gray-900">{agent.name}</span>
                    </div>
                  </td>
                  <td className="px-4 py-3">
                    <span className={`px-2 py-1 rounded-full text-xs font-medium ${
                      agent.current_status === 'available' ? 'bg-green-100 text-green-700' :
                      agent.current_status === 'busy' ? 'bg-yellow-100 text-yellow-700' :
                      agent.current_status === 'break' ? 'bg-blue-100 text-blue-700' :
                      'bg-gray-100 text-gray-700'
                    }`}>
                      {agent.current_status}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-center">
                    <span className="font-semibold text-gray-900">{agent.active_conversations}</span>
                  </td>
                  <td className="px-4 py-3 text-center text-gray-600">{agent.today_conversations}</td>
                  <td className="px-4 py-3 text-center text-gray-600">{agent.messages_today}</td>
                  <td className="px-4 py-3 text-center">
                    {agent.pending_sla_issues > 0 ? (
                      <span className="px-2 py-1 bg-red-100 text-red-700 rounded-full text-xs font-medium">
                        {agent.pending_sla_issues}
                      </span>
                    ) : (
                      <span className="text-gray-400">-</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Two Column Layout */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Queue Stats */}
        <div className="bg-white rounded-xl shadow-sm border p-6">
          <div className="flex items-center justify-between mb-4">
            <h2 className="font-semibold text-gray-900">Queue Performance</h2>
            <Activity className="text-gray-400" size={20} />
          </div>
          <div className="space-y-4">
            <div className="flex justify-between items-center">
              <span className="text-gray-600">Pending in Queue</span>
              <span className="font-semibold text-gray-900">{queueStats?.pending_count || 0}</span>
            </div>
            <div className="flex justify-between items-center">
              <span className="text-gray-600">Avg Wait Time</span>
              <span className="font-semibold text-gray-900">
                {queueStats ? formatDuration(queueStats.avg_wait_seconds) : '-'}
              </span>
            </div>
            <div className="flex justify-between items-center">
              <span className="text-gray-600">Longest Wait</span>
              <span className={`font-semibold ${
                (queueStats?.longest_wait_seconds || 0) > 300 ? 'text-red-600' : 'text-gray-900'
              }`}>
                {queueStats ? formatDuration(queueStats.longest_wait_seconds) : '-'}
              </span>
            </div>
            <div className="border-t pt-4 mt-4">
              <div className="flex justify-between items-center">
                <span className="text-gray-600">Today's Escalations</span>
                <span className="font-semibold text-gray-900">{queueStats?.today_escalations || 0}</span>
              </div>
              <div className="flex justify-between items-center mt-2">
                <span className="text-gray-600">Completed Today</span>
                <span className="font-semibold text-green-600">{queueStats?.today_completed || 0}</span>
              </div>
            </div>
          </div>
        </div>

        {/* Active SLA Breaches */}
        <div className="bg-white rounded-xl shadow-sm border p-6">
          <div className="flex items-center justify-between mb-4">
            <h2 className="font-semibold text-gray-900">Active SLA Issues</h2>
            <Link
              href="/supervisor/sla"
              className="text-sm text-indigo-600 hover:text-indigo-700 flex items-center gap-1"
            >
              View all <ArrowRight size={14} />
            </Link>
          </div>
          {(slaData?.active_breaches?.length || 0) === 0 ? (
            <div className="text-center py-8 text-gray-500">
              <AlertTriangle size={32} className="mx-auto mb-2 text-gray-400" />
              <p>No active SLA breaches</p>
            </div>
          ) : (
            <div className="space-y-3">
              {slaData?.active_breaches.slice(0, 4).map((breach: any) => (
                <div
                  key={breach.id}
                  className="p-3 bg-red-50 border border-red-200 rounded-lg"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-medium text-red-800">{breach.sla_type}</span>
                    <span className="text-xs text-red-600">{breach.agent_name}</span>
                  </div>
                  <p className="text-sm text-red-700 mt-1">
                    Threshold: {breach.threshold_seconds}s | Actual: {breach.actual_seconds}s
                  </p>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
