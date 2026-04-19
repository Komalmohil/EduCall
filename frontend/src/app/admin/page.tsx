'use client'

import { useState, useEffect } from 'react'
import { getDashboardStats, DashboardStats, getAdminHeaders } from '@/lib/api'
import {
  Users,
  Phone,
  BookOpen,
  TrendingUp,
  Calendar,
} from 'lucide-react'

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

interface ChecklistStatus {
  api_keys: boolean
  knowledge_base: boolean
  twilio: boolean
  google_calendar: boolean
  email: boolean
}

export default function AdminDashboard() {
  const [stats, setStats] = useState<DashboardStats | null>(null)
  const [checklist, setChecklist] = useState<ChecklistStatus | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    loadStats()
  }, [])

  const loadStats = async () => {
    try {
      const [data, cl] = await Promise.all([
        getDashboardStats(),
        fetch(`${API_URL}/api/admin/setup-checklist`, { headers: getAdminHeaders() })
          .then((r) => (r.ok ? r.json() : null))
          .catch(() => null),
      ])
      setStats(data)
      setChecklist(cl)
    } catch (err) {
      setError('Failed to load dashboard stats')
      console.error(err)
    } finally {
      setLoading(false)
    }
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary-600" />
      </div>
    )
  }

  if (error) {
    return (
      <div className="bg-red-50 border border-red-200 rounded-lg p-4 text-red-700">
        {error}
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h2 className="text-2xl font-bold text-gray-900">Dashboard</h2>
        <button
          onClick={loadStats}
          className="px-4 py-2 text-sm bg-white border border-gray-300 rounded-lg hover:bg-gray-50"
        >
          Refresh
        </button>
      </div>

      {/* Stats Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6">
        <StatCard
          title="Total students"
          value={stats?.total_leads || 0}
          subtext={`${stats?.leads_today || 0} new today`}
          icon={Users}
          color="blue"
        />
        <StatCard
          title="Conversations"
          value={stats?.total_conversations || 0}
          subtext={`${stats?.conversations_today || 0} today`}
          icon={Phone}
          color="green"
        />
        <StatCard
          title="Knowledge Sources"
          value={stats?.total_kb_sources || 0}
          subtext={`${stats?.total_kb_chunks || 0} chunks`}
          icon={BookOpen}
          color="purple"
        />
        <StatCard
          title="Booking Rate"
          value={`${(stats?.booking_rate || 0).toFixed(1)}%`}
          subtext={`${(stats?.escalation_rate || 0).toFixed(1)}% escalated`}
          icon={TrendingUp}
          color="orange"
        />
      </div>

      {/* Quick Actions */}
      <div className="bg-white rounded-xl shadow p-6">
        <h3 className="text-lg font-semibold text-gray-900 mb-4">Quick Actions</h3>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <a
            href="/test-form"
            className="flex items-center gap-3 p-4 border border-gray-200 rounded-lg hover:border-primary-500 hover:bg-primary-50 transition-colors"
          >
            <div className="w-10 h-10 bg-primary-100 rounded-lg flex items-center justify-center">
              <Users className="text-primary-600" size={20} />
            </div>
            <div>
              <div className="font-medium text-gray-900">Test inquiry form</div>
              <div className="text-sm text-gray-500">Submit a sample student inquiry</div>
            </div>
          </a>
          
          <a
            href="/admin/knowledge"
            className="flex items-center gap-3 p-4 border border-gray-200 rounded-lg hover:border-primary-500 hover:bg-primary-50 transition-colors"
          >
            <div className="w-10 h-10 bg-purple-100 rounded-lg flex items-center justify-center">
              <BookOpen className="text-purple-600" size={20} />
            </div>
            <div>
              <div className="font-medium text-gray-900">Upload Document</div>
              <div className="text-sm text-gray-500">Add to knowledge base</div>
            </div>
          </a>
          
          <a
            href="/admin/settings#google-calendar"
            className="flex items-center gap-3 p-4 border border-gray-200 rounded-lg hover:border-primary-500 hover:bg-primary-50 transition-colors"
          >
            <div className="w-10 h-10 bg-gray-100 rounded-lg flex items-center justify-center">
              <Calendar className="text-gray-600" size={20} />
            </div>
            <div>
              <div className="font-medium text-gray-900">Google Calendar</div>
              <div className="text-sm text-gray-500">Upload credentials in Settings</div>
            </div>
          </a>
        </div>
      </div>

      {/* Setup Checklist */}
      <div className="bg-white rounded-xl shadow p-6">
        <h3 className="text-lg font-semibold text-gray-900 mb-4">Setup Checklist</h3>
        <div className="space-y-3">
          <ChecklistItem
            title="Configure API Keys"
            description="Set up OpenAI, Deepgram, and ElevenLabs keys"
            completed={checklist?.api_keys ?? false}
          />
          <ChecklistItem
            title="Upload Knowledge Base"
            description="Add documents for the AI to learn from"
            completed={checklist?.knowledge_base ?? (stats?.total_kb_sources || 0) > 0}
          />
          <ChecklistItem
            title="Set Up Twilio"
            description="Configure phone number for outbound calls"
            completed={checklist?.twilio ?? false}
          />
          <ChecklistItem
            title="Connect Google Calendar"
            description="Upload service account credentials in Settings"
            completed={checklist?.google_calendar ?? false}
          />
          <ChecklistItem
            title="Configure Email"
            description="Set up SMTP for call notes"
            completed={checklist?.email ?? false}
          />
        </div>
      </div>
    </div>
  )
}

function StatCard({
  title,
  value,
  subtext,
  icon: Icon,
  color,
}: {
  title: string
  value: string | number
  subtext: string
  icon: any
  color: 'blue' | 'green' | 'purple' | 'orange'
}) {
  const colors = {
    blue: 'bg-blue-100 text-blue-600',
    green: 'bg-green-100 text-green-600',
    purple: 'bg-purple-100 text-purple-600',
    orange: 'bg-orange-100 text-orange-600',
  }

  return (
    <div className="bg-white rounded-xl shadow p-6">
      <div className="flex items-center justify-between mb-4">
        <div className={`w-12 h-12 rounded-lg flex items-center justify-center ${colors[color]}`}>
          <Icon size={24} />
        </div>
      </div>
      <div className="text-3xl font-bold text-gray-900 mb-1">{value}</div>
      <div className="text-sm text-gray-500">{title}</div>
      <div className="text-xs text-gray-400 mt-1">{subtext}</div>
    </div>
  )
}

function ChecklistItem({
  title,
  description,
  completed,
}: {
  title: string
  description: string
  completed: boolean
}) {
  return (
    <div className="flex items-start gap-3">
      <div
        className={`w-6 h-6 rounded-full flex items-center justify-center flex-shrink-0 mt-0.5 ${
          completed
            ? 'bg-green-100 text-green-600'
            : 'bg-gray-100 text-gray-400'
        }`}
      >
        {completed ? (
          <svg className="w-4 h-4" fill="currentColor" viewBox="0 0 20 20">
            <path
              fillRule="evenodd"
              d="M16.707 5.293a1 1 0 010 1.414l-8 8a1 1 0 01-1.414 0l-4-4a1 1 0 011.414-1.414L8 12.586l7.293-7.293a1 1 0 011.414 0z"
              clipRule="evenodd"
            />
          </svg>
        ) : (
          <div className="w-2 h-2 bg-gray-300 rounded-full" />
        )}
      </div>
      <div>
        <div className={`font-medium ${completed ? 'text-gray-500 line-through' : 'text-gray-900'}`}>
          {title}
        </div>
        <div className="text-sm text-gray-500">{description}</div>
      </div>
    </div>
  )
}
