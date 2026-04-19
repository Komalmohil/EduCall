'use client'

import { useState, useEffect } from 'react'
import {
  AlertTriangle,
  Clock,
  Check,
  RefreshCw,
  Loader2,
  Settings,
  TrendingUp,
} from 'lucide-react'
import { formatTimeOnly } from '@/lib/formatDate'

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

interface SLAEvent {
  id: string
  conversation_id: string
  agent_id: string | null
  agent_name: string | null
  event_type: string
  sla_type: string
  threshold_seconds: number
  actual_seconds: number | null
  acknowledged: boolean
  created_at: string
}

interface SLAConfig {
  first_response_threshold: number
  resolution_threshold: number
  message_response_threshold: number
  high_priority_first_response: number
  high_priority_resolution: number
  alert_at_percentage: number
}

interface SLAStats {
  period_days: number
  total_breaches: number
  total_warnings: number
  by_sla_type: Record<string, { breaches: number; warnings: number }>
}

export default function SupervisorSLAPage() {
  const [breaches, setBreaches] = useState<SLAEvent[]>([])
  const [warnings, setWarnings] = useState<SLAEvent[]>([])
  const [config, setConfig] = useState<SLAConfig | null>(null)
  const [stats, setStats] = useState<SLAStats | null>(null)
  const [loading, setLoading] = useState(true)
  const [showConfigModal, setShowConfigModal] = useState(false)
  const [editConfig, setEditConfig] = useState<SLAConfig | null>(null)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    fetchData()
    const interval = setInterval(fetchDashboard, 10000)
    return () => clearInterval(interval)
  }, [])

  const fetchData = async () => {
    await Promise.all([fetchDashboard(), fetchConfig(), fetchStats()])
    setLoading(false)
  }

  const fetchDashboard = async () => {
    try {
      const res = await fetch(`${API_URL}/api/supervisor/sla/dashboard`)
      if (res.ok) {
        const data = await res.json()
        setBreaches(data.active_breaches || [])
        setWarnings(data.active_warnings || [])
      }
    } catch (err) {
      console.error('Failed to fetch SLA dashboard:', err)
    }
  }

  const fetchConfig = async () => {
    try {
      const res = await fetch(`${API_URL}/api/agent-features/sla/config`)
      if (res.ok) {
        const data = await res.json()
        setConfig(data)
      }
    } catch (err) {
      console.error('Failed to fetch SLA config:', err)
    }
  }

  const fetchStats = async () => {
    try {
      const res = await fetch(`${API_URL}/api/agent-features/sla/stats?days=7`)
      if (res.ok) {
        const data = await res.json()
        setStats(data)
      }
    } catch (err) {
      console.error('Failed to fetch SLA stats:', err)
    }
  }

  const acknowledgeEvent = async (eventId: string) => {
    const storedAgent = localStorage.getItem('agent_info')
    if (!storedAgent) return

    try {
      const supervisor = JSON.parse(storedAgent)
      await fetch(
        `${API_URL}/api/agent-features/sla/events/${eventId}/acknowledge?acknowledged_by_id=${supervisor.agent_id}`,
        { method: 'POST' }
      )
      await fetchDashboard()
    } catch (err) {
      console.error('Failed to acknowledge:', err)
    }
  }

  const saveConfig = async () => {
    if (!editConfig) return

    setSaving(true)
    try {
      await fetch(`${API_URL}/api/agent-features/sla/config`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(editConfig),
      })
      await fetchConfig()
      setShowConfigModal(false)
    } catch (err) {
      console.error('Failed to save config:', err)
    } finally {
      setSaving(false)
    }
  }

  const formatSeconds = (seconds: number) => {
    if (seconds < 60) return `${seconds}s`
    if (seconds < 3600) return `${Math.floor(seconds / 60)}m ${seconds % 60}s`
    return `${Math.floor(seconds / 3600)}h ${Math.floor((seconds % 3600) / 60)}m`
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
          <h1 className="text-2xl font-bold text-gray-900">SLA Dashboard</h1>
          <p className="text-gray-500 mt-1">
            Monitor and manage service level agreements
          </p>
        </div>
        <div className="flex items-center gap-3">
          <button
            onClick={() => {
              setEditConfig(config)
              setShowConfigModal(true)
            }}
            className="flex items-center gap-2 px-4 py-2 text-gray-600 hover:bg-gray-100 rounded-lg"
          >
            <Settings size={18} />
            Configure
          </button>
          <button
            onClick={fetchData}
            className="flex items-center gap-2 px-4 py-2 text-gray-600 hover:bg-gray-100 rounded-lg"
          >
            <RefreshCw size={18} />
            Refresh
          </button>
        </div>
      </div>

      {/* Stats Cards */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
        <div className="bg-white rounded-xl p-6 shadow-sm border">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm text-gray-500">Active Breaches</p>
              <p className={`text-3xl font-bold mt-1 ${breaches.length > 0 ? 'text-red-600' : 'text-gray-900'}`}>
                {breaches.length}
              </p>
            </div>
            <div className={`p-3 rounded-xl ${breaches.length > 0 ? 'bg-red-100' : 'bg-gray-100'}`}>
              <AlertTriangle className={breaches.length > 0 ? 'text-red-600' : 'text-gray-600'} size={24} />
            </div>
          </div>
        </div>

        <div className="bg-white rounded-xl p-6 shadow-sm border">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm text-gray-500">Active Warnings</p>
              <p className={`text-3xl font-bold mt-1 ${warnings.length > 0 ? 'text-orange-600' : 'text-gray-900'}`}>
                {warnings.length}
              </p>
            </div>
            <div className={`p-3 rounded-xl ${warnings.length > 0 ? 'bg-orange-100' : 'bg-gray-100'}`}>
              <Clock className={warnings.length > 0 ? 'text-orange-600' : 'text-gray-600'} size={24} />
            </div>
          </div>
        </div>

        <div className="bg-white rounded-xl p-6 shadow-sm border">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm text-gray-500">7-Day Breaches</p>
              <p className="text-3xl font-bold text-gray-900 mt-1">{stats?.total_breaches || 0}</p>
            </div>
            <div className="p-3 bg-gray-100 rounded-xl">
              <TrendingUp className="text-gray-600" size={24} />
            </div>
          </div>
        </div>

        <div className="bg-white rounded-xl p-6 shadow-sm border">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm text-gray-500">7-Day Warnings</p>
              <p className="text-3xl font-bold text-gray-900 mt-1">{stats?.total_warnings || 0}</p>
            </div>
            <div className="p-3 bg-gray-100 rounded-xl">
              <Clock className="text-gray-600" size={24} />
            </div>
          </div>
        </div>
      </div>

      {/* Current Thresholds */}
      {config && (
        <div className="bg-white rounded-xl shadow-sm border p-6">
          <h2 className="font-semibold text-gray-900 mb-4">Current SLA Thresholds</h2>
          <div className="grid grid-cols-2 md:grid-cols-3 gap-4">
            <div className="p-3 bg-gray-50 rounded-lg">
              <p className="text-sm text-gray-500">First Response</p>
              <p className="font-semibold text-gray-900">{formatSeconds(config.first_response_threshold)}</p>
            </div>
            <div className="p-3 bg-gray-50 rounded-lg">
              <p className="text-sm text-gray-500">Message Response</p>
              <p className="font-semibold text-gray-900">{formatSeconds(config.message_response_threshold)}</p>
            </div>
            <div className="p-3 bg-gray-50 rounded-lg">
              <p className="text-sm text-gray-500">Resolution</p>
              <p className="font-semibold text-gray-900">{formatSeconds(config.resolution_threshold)}</p>
            </div>
            <div className="p-3 bg-yellow-50 rounded-lg">
              <p className="text-sm text-gray-500">High Priority First Response</p>
              <p className="font-semibold text-yellow-700">{formatSeconds(config.high_priority_first_response)}</p>
            </div>
            <div className="p-3 bg-yellow-50 rounded-lg">
              <p className="text-sm text-gray-500">High Priority Resolution</p>
              <p className="font-semibold text-yellow-700">{formatSeconds(config.high_priority_resolution)}</p>
            </div>
            <div className="p-3 bg-blue-50 rounded-lg">
              <p className="text-sm text-gray-500">Alert At</p>
              <p className="font-semibold text-blue-700">{config.alert_at_percentage}% of threshold</p>
            </div>
          </div>
        </div>
      )}

      {/* Active Breaches */}
      <div className="bg-white rounded-xl shadow-sm border overflow-hidden">
        <div className="p-4 border-b bg-red-50">
          <h2 className="font-semibold text-red-800 flex items-center gap-2">
            <AlertTriangle size={18} />
            Active SLA Breaches ({breaches.length})
          </h2>
        </div>
        {breaches.length === 0 ? (
          <div className="p-8 text-center text-gray-500">
            <Check size={32} className="mx-auto mb-2 text-green-500" />
            <p>No active SLA breaches</p>
          </div>
        ) : (
          <div className="divide-y">
            {breaches.map(event => (
              <div key={event.id} className="p-4 hover:bg-red-25 flex items-center justify-between">
                <div>
                  <div className="flex items-center gap-3">
                    <span className="px-2 py-1 bg-red-100 text-red-700 rounded text-sm font-medium">
                      {event.sla_type.replace(/_/g, ' ')}
                    </span>
                    <span className="text-gray-600">
                      {event.agent_name || 'Unknown counselor'}
                    </span>
                  </div>
                  <p className="text-sm text-gray-500 mt-1">
                    Threshold: {formatSeconds(event.threshold_seconds)} | 
                    Actual: {event.actual_seconds ? formatSeconds(event.actual_seconds) : 'Ongoing'} |
                    {formatTimeOnly(event.created_at)}
                  </p>
                </div>
                <button
                  onClick={() => acknowledgeEvent(event.id)}
                  className="px-3 py-2 bg-gray-100 text-gray-700 rounded-lg hover:bg-gray-200 flex items-center gap-2"
                >
                  <Check size={16} />
                  Acknowledge
                </button>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Active Warnings */}
      <div className="bg-white rounded-xl shadow-sm border overflow-hidden">
        <div className="p-4 border-b bg-orange-50">
          <h2 className="font-semibold text-orange-800 flex items-center gap-2">
            <Clock size={18} />
            Active Warnings ({warnings.length})
          </h2>
        </div>
        {warnings.length === 0 ? (
          <div className="p-8 text-center text-gray-500">
            <Check size={32} className="mx-auto mb-2 text-green-500" />
            <p>No active warnings</p>
          </div>
        ) : (
          <div className="divide-y">
            {warnings.map(event => (
              <div key={event.id} className="p-4 hover:bg-orange-25 flex items-center justify-between">
                <div>
                  <div className="flex items-center gap-3">
                    <span className="px-2 py-1 bg-orange-100 text-orange-700 rounded text-sm font-medium">
                      {event.sla_type.replace(/_/g, ' ')}
                    </span>
                    <span className="text-gray-600">
                      {event.agent_name || 'Unknown counselor'}
                    </span>
                  </div>
                  <p className="text-sm text-gray-500 mt-1">
                    Approaching: {formatSeconds(event.threshold_seconds)} threshold |
                    {formatTimeOnly(event.created_at)}
                  </p>
                </div>
                <button
                  onClick={() => acknowledgeEvent(event.id)}
                  className="px-3 py-2 bg-gray-100 text-gray-700 rounded-lg hover:bg-gray-200 flex items-center gap-2"
                >
                  <Check size={16} />
                  Dismiss
                </button>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Config Modal */}
      {showConfigModal && editConfig && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50 p-4">
          <div className="bg-white rounded-xl shadow-xl max-w-lg w-full p-6 max-h-[90vh] overflow-y-auto">
            <h2 className="text-xl font-semibold text-gray-900 mb-4">SLA Configuration</h2>
            
            <div className="space-y-4">
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">
                  First Response Threshold (seconds)
                </label>
                <input
                  type="number"
                  value={editConfig.first_response_threshold}
                  onChange={(e) => setEditConfig({ ...editConfig, first_response_threshold: parseInt(e.target.value) })}
                  className="w-full px-3 py-2 border rounded-lg"
                />
              </div>
              
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">
                  Message Response Threshold (seconds)
                </label>
                <input
                  type="number"
                  value={editConfig.message_response_threshold}
                  onChange={(e) => setEditConfig({ ...editConfig, message_response_threshold: parseInt(e.target.value) })}
                  className="w-full px-3 py-2 border rounded-lg"
                />
              </div>
              
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">
                  Resolution Threshold (seconds)
                </label>
                <input
                  type="number"
                  value={editConfig.resolution_threshold}
                  onChange={(e) => setEditConfig({ ...editConfig, resolution_threshold: parseInt(e.target.value) })}
                  className="w-full px-3 py-2 border rounded-lg"
                />
              </div>
              
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">
                  High Priority First Response (seconds)
                </label>
                <input
                  type="number"
                  value={editConfig.high_priority_first_response}
                  onChange={(e) => setEditConfig({ ...editConfig, high_priority_first_response: parseInt(e.target.value) })}
                  className="w-full px-3 py-2 border rounded-lg"
                />
              </div>
              
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">
                  High Priority Resolution (seconds)
                </label>
                <input
                  type="number"
                  value={editConfig.high_priority_resolution}
                  onChange={(e) => setEditConfig({ ...editConfig, high_priority_resolution: parseInt(e.target.value) })}
                  className="w-full px-3 py-2 border rounded-lg"
                />
              </div>
              
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">
                  Alert At (% of threshold)
                </label>
                <input
                  type="number"
                  value={editConfig.alert_at_percentage}
                  onChange={(e) => setEditConfig({ ...editConfig, alert_at_percentage: parseInt(e.target.value) })}
                  min={50}
                  max={99}
                  className="w-full px-3 py-2 border rounded-lg"
                />
              </div>
            </div>

            <div className="flex justify-end gap-3 mt-6">
              <button
                onClick={() => setShowConfigModal(false)}
                className="px-4 py-2 text-gray-700 hover:bg-gray-100 rounded-lg"
              >
                Cancel
              </button>
              <button
                onClick={saveConfig}
                disabled={saving}
                className="px-4 py-2 bg-indigo-600 text-white rounded-lg hover:bg-indigo-700 disabled:opacity-50 flex items-center gap-2"
              >
                {saving && <Loader2 size={16} className="animate-spin" />}
                Save Configuration
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
