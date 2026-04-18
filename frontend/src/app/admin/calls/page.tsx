'use client'

import { useState, useEffect, type ChangeEvent } from 'react'
import Link from 'next/link'
import { useSearchParams } from 'next/navigation'
import { getConversations, Conversation, getCallStats, getLeads, getBots, initiateOutboundCall, getAdminHeaders } from '@/lib/api'
import type { Lead, Bot } from '@/lib/api'
import { formatDateTime } from '@/lib/formatDate'
import { Phone, MessageCircle, PhoneOutgoing, RefreshCw, PhoneCall } from 'lucide-react'

export default function CallsPage() {
  const searchParams = useSearchParams()
  const [botFromUrlClient, setBotFromUrlClient] = useState<string | null>(null)
  // Prefer hook param; fallback to client URL so we have ?bot= even when SSR sends empty params
  const botFromUrl = searchParams.get('bot') || botFromUrlClient

  useEffect(() => {
    if (typeof window !== 'undefined' && !searchParams.get('bot')) {
      const bot = new URLSearchParams(window.location.search).get('bot')
      if (bot) setBotFromUrlClient(bot)
    }
  }, [searchParams])

  const [conversations, setConversations] = useState<Conversation[]>([])
  const [stats, setStats] = useState<any>(null)
  const [loading, setLoading] = useState(true)
  const [leadsWithPhone, setLeadsWithPhone] = useState<Lead[]>([])
  const [bots, setBots] = useState<Bot[]>([])
  const [selectedLeadId, setSelectedLeadId] = useState<string>('')
  const [selectedBotId, setSelectedBotId] = useState<string>('') // Which bot (and its KB) handles the call
  const [callStarting, setCallStarting] = useState(false)
  const [callError, setCallError] = useState<string | null>(null)

  useEffect(() => {
    loadData()
  }, [])

  useEffect(() => {
    getLeads().then((leads) => {
      setLeadsWithPhone(leads.filter((l) => l.phone && l.phone.trim() !== ''))
    }).catch(() => setLeadsWithPhone([]))
  }, [])

  useEffect(() => {
    getBots().then((list) => {
      setBots(list)
      // If opened from Playground with ?bot=id, always use that bot (hide dropdown)
      if (botFromUrl) {
        setSelectedBotId(botFromUrl)
        return
      }
      // Default to the bot marked "default for calls" if any
      const defaultBot = list.find((b) => b.is_default_for_calls)
      if (defaultBot && !selectedBotId) setSelectedBotId(defaultBot.id)
      else if (list.length > 0 && !selectedBotId) setSelectedBotId(list[0].id)
    }).catch(() => setBots([]))
  }, [botFromUrl])

  const loadData = async () => {
    try {
      setLoading(true)
      console.log('headers:', getAdminHeaders())
      const [convData, statsData] = await Promise.all([
        getConversations(),
        getCallStats(),
      ])
      setConversations(convData)
      setStats(statsData)
    } catch (err) {
      console.error('Failed to load data:', err)
    } finally {
      setLoading(false)
    }
  }

  const handleStartTestCall = async () => {
    if (!selectedLeadId) return
    setCallError(null)
    setCallStarting(true)
    try {
      await initiateOutboundCall(selectedLeadId, {
        force: true,
        bot_id: selectedBotId || undefined,
      })
      loadData()
    } catch (err: any) {
      setCallError(err.message || 'Failed to start call')
    } finally {
      setCallStarting(false)
    }
  }

  const getChannelIcon = (channel: string) => {
    switch (channel) {
      case 'chat': return <MessageCircle size={18} className="text-blue-600" />
      case 'voice_web': return <Phone size={18} className="text-green-600" />
      case 'outbound': return <PhoneOutgoing size={18} className="text-purple-600" />
      default: return <Phone size={18} className="text-gray-600" />
    }
  }

  const getStateColor = (state: string) => {
    switch (state) {
      case 'greeting': return 'bg-blue-100 text-blue-800'
      case 'answering': return 'bg-green-100 text-green-800'
      case 'qualifying': return 'bg-yellow-100 text-yellow-800'
      case 'booking': return 'bg-purple-100 text-purple-800'
      case 'confirmed': return 'bg-emerald-100 text-emerald-800'
      case 'escalating': return 'bg-red-100 text-red-800'
      case 'ended': return 'bg-gray-100 text-gray-800'
      default: return 'bg-gray-100 text-gray-800'
    }
  }

  const formatDuration = (seconds?: number) => {
    if (!seconds) return '-'
    const mins = Math.floor(seconds / 60)
    const secs = seconds % 60
    return `${mins}:${secs.toString().padStart(2, '0')}`
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary-600" />
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h2 className="text-2xl font-bold text-gray-900">Calls & Conversations</h2>
        <button
          onClick={loadData}
          className="p-2 text-gray-600 hover:text-gray-900 hover:bg-gray-100 rounded-lg"
        >
          <RefreshCw size={20} />
        </button>
      </div>

      {/* Test web voice (no phone/lead required) */}
      <div className="bg-white rounded-xl shadow p-6 border border-primary-100">
        <h3 className="text-lg font-semibold text-gray-900 flex items-center gap-2 mb-2">
          <Phone size={20} className="text-primary-600" />
          Test web voice (no phone required)
        </h3>
        <p className="text-sm text-gray-500 mb-4">
          Simulate the website voice call: AI handles the call in the browser. No lead or phone number needed. Speak after the greeting; the AI will respond.
        </p>
        <a
          href="/?voice=1"
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex items-center gap-2 px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 text-sm font-medium"
        >
          <Phone size={16} />
          Open web voice call
        </a>
      </div>

      {/* Start outbound test call (phone required) */}
      <div className="bg-white rounded-xl shadow p-6 border border-primary-100">
        <h3 className="text-lg font-semibold text-gray-900 flex items-center gap-2 mb-2">
          <PhoneCall size={20} className="text-primary-600" />
          Test outbound voice call (phone)
        </h3>
        <p className="text-sm text-gray-500 mb-4">
          Start an outbound AI call to a lead&apos;s phone (Twilio required). Choose which bot handles the call—each bot answers only from its own knowledge base. The person on the phone will hear one consistent voice (e.g. &quot;Hi, this is Alex from Signity Solutions&quot;) and get answers only from that bot&apos;s documents; they don&apos;t see or choose a bot. Add a lead with a phone number in Leads first if needed.
        </p>
        {leadsWithPhone.length === 0 ? (
          <div className="flex items-center gap-2 text-amber-700 bg-amber-50 rounded-lg px-4 py-3">
            <Phone size={18} />
            <span className="text-sm">No leads with phone numbers.</span>
            <Link href="/admin/leads" className="text-sm font-medium text-primary-600 hover:underline">
              Add a lead →
            </Link>
          </div>
        ) : (
          <div className="flex flex-wrap items-end gap-3">
            <div className="min-w-[220px]">
              <label className="block text-xs font-medium text-gray-500 mb-1">Bot for this call (caller hears this name &amp; only this bot&apos;s knowledge)</label>
              {botFromUrl ? (
                <div className="px-3 py-2 border border-gray-200 rounded-lg bg-gray-50 text-sm text-gray-700">
                  {bots.find((b: Bot) => b.id === botFromUrl)?.name ?? botFromUrl}
                </div>
              ) : (
                <select
                  value={selectedBotId}
                  onChange={(e: ChangeEvent<HTMLSelectElement>) => setSelectedBotId(e.target.value)}
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 text-sm"
                >
                  <option value="">Use default bot</option>
                  {bots.map((b: Bot) => (
                    <option key={b.id} value={b.id}>
                      {b.name}
                      {b.knowledge_bases?.length ? ` (${b.knowledge_bases.map((kb: { name: string }) => kb.name).join(', ')})` : ''}
                      {b.is_default_for_calls ? ' — default' : ''}
                    </option>
                  ))}
                </select>
              )}
            </div>
            <div className="min-w-[200px]">
              <label className="block text-xs font-medium text-gray-500 mb-1">Lead to call</label>
              <select
                value={selectedLeadId}
                onChange={(e: ChangeEvent<HTMLSelectElement>) => setSelectedLeadId(e.target.value)}
                className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 text-sm"
              >
                <option value="">Select a lead...</option>
                {leadsWithPhone.map((l: Lead) => (
                  <option key={l.id} value={l.id}>
                    {l.name} — {l.phone}
                  </option>
                ))}
              </select>
            </div>
            <button
              onClick={handleStartTestCall}
              disabled={!selectedLeadId || callStarting}
              className="inline-flex items-center gap-2 px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50 text-sm font-medium"
            >
              {callStarting ? <RefreshCw size={16} className="animate-spin" /> : <Phone size={16} />}
              {callStarting ? 'Starting…' : 'Start call'}
            </button>
            {callError && (
              <p className="w-full text-sm text-red-600 mt-1">{callError}</p>
            )}
          </div>
        )}
      </div>

      {/* Stats */}
      {stats && (
        <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
          <div className="bg-white rounded-lg shadow p-4">
            <div className="text-2xl font-bold text-gray-900">{stats.total_calls || 0}</div>
            <div className="text-sm text-gray-500">Total Conversations</div>
          </div>
          <div className="bg-white rounded-lg shadow p-4">
            <div className="text-2xl font-bold text-gray-900">
              {stats.by_channel?.chat || 0}
            </div>
            <div className="text-sm text-gray-500">Chat Sessions</div>
          </div>
          <div className="bg-white rounded-lg shadow p-4">
            <div className="text-2xl font-bold text-gray-900">
              {(stats.by_channel?.voice_web || 0) + (stats.by_channel?.outbound || 0)}
            </div>
            <div className="text-sm text-gray-500">Voice Calls</div>
          </div>
          <div className="bg-white rounded-lg shadow p-4">
            <div className="text-2xl font-bold text-gray-900">
              {stats.escalation_rate?.toFixed(1) || 0}%
            </div>
            <div className="text-sm text-gray-500">Escalation Rate</div>
          </div>
        </div>
      )}

      {/* Conversations Table */}
      {conversations.length === 0 ? (
        <div className="bg-white rounded-xl shadow p-12 text-center">
          <div className="text-gray-400 mb-4">
            <Phone size={48} className="mx-auto" />
          </div>
          <h3 className="text-lg font-medium text-gray-900 mb-2">No conversations yet</h3>
          <p className="text-gray-500">
            Conversations will appear here when users chat or call.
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
                  Session ID
                </th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                  State
                </th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                  Duration
                </th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                  Escalated
                </th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                  Started
                </th>
              </tr>
            </thead>
            <tbody className="bg-white divide-y divide-gray-200">
              {conversations.map((conv: Conversation) => (
                <tr key={conv.id} className="hover:bg-gray-50">
                  <td className="px-6 py-4 whitespace-nowrap">
                    <div className="flex items-center gap-2">
                      {getChannelIcon(conv.channel)}
                      <span className="text-sm text-gray-900 capitalize">
                        {conv.channel.replace('_', ' ')}
                      </span>
                    </div>
                  </td>
                  <td className="px-6 py-4 whitespace-nowrap">
                    <span className="text-sm font-mono text-gray-600">
                      {conv.session_id.substring(0, 20)}...
                    </span>
                  </td>
                  <td className="px-6 py-4 whitespace-nowrap">
                    <span className={`px-2 py-1 text-xs font-medium rounded-full ${getStateColor(conv.state)}`}>
                      {conv.state}
                    </span>
                  </td>
                  <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-900">
                    {formatDuration(conv.call_duration)}
                  </td>
                  <td className="px-6 py-4 whitespace-nowrap">
                    {conv.escalated ? (
                      <span className="text-red-600">Yes</span>
                    ) : (
                      <span className="text-gray-400">No</span>
                    )}
                  </td>
                  <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                    {formatDateTime(conv.started_at)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
