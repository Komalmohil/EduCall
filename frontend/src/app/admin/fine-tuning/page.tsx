'use client'

import { useState, useEffect, useCallback } from 'react'
import { useSearchParams } from 'next/navigation'
import {
  Sparkles,
  Plus,
  Edit2,
  Trash2,
  Check,
  X,
  RefreshCw,
  Filter,
  Bot,
  Loader2,
  Save,
  MessageSquare,
  Phone,
  CheckCircle,
  XCircle,
  Clock,
  Play,
} from 'lucide-react'
import Link from 'next/link'
import { formatDate } from '@/lib/formatDate'
import { getAdminHeaders } from '@/lib/api'

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

interface FineTuneEntry {
  id: string
  bot_id: string
  bot_name: string | null
  source_type: string
  source_id: string
  original_query: string
  original_response: string
  improved_response: string | null
  status: string
  reviewer_notes: string | null
  created_at: string
  approved_at: string | null
  applied_at: string | null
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
        <div className={`relative bg-white rounded-xl shadow-xl w-full ${sizeClasses[size]} max-h-[90vh] overflow-y-auto`}>
          <div className="sticky top-0 bg-white border-b px-6 py-4 flex items-center justify-between z-10">
            <h3 className="text-lg font-semibold text-gray-900">{title}</h3>
            <button onClick={onClose} className="text-gray-400 hover:text-gray-600">
              <X size={20} />
            </button>
          </div>
          <div className="p-6">{children}</div>
        </div>
      </div>
    </div>
  )
}

export default function FineTuningPage() {
  const searchParams = useSearchParams()
  const [entries, setEntries] = useState<FineTuneEntry[]>([])
  const [bots, setBots] = useState<BotData[]>([])
  const [loading, setLoading] = useState(true)
  const [statusFilter, setStatusFilter] = useState('all')
  const [botFilter, setBotFilter] = useState('all')
  const [showEditModal, setShowEditModal] = useState(false)
  const [editingEntry, setEditingEntry] = useState<FineTuneEntry | null>(null)
  const [improvedResponse, setImprovedResponse] = useState('')
  const [reviewerNotes, setReviewerNotes] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [stats, setStats] = useState({
    total: 0,
    pending: 0,
    approved: 0,
    rejected: 0,
    applied: 0,
  })

  const openEditModal = useCallback((entry: FineTuneEntry) => {
    setEditingEntry(entry)
    setImprovedResponse(entry.improved_response || '')
    setReviewerNotes(entry.reviewer_notes || '')
    setShowEditModal(true)
  }, [])

  useEffect(() => {
    loadEntries()
    loadBots()
    loadStats()
  }, [statusFilter, botFilter])

  // When arriving from chat logs with ?message=<id>, open or create fine-tune entry and show edit modal
  useEffect(() => {
    const messageId = searchParams.get('message')
    if (!messageId) return

    const run = async () => {
      try {
        const bySourceRes = await fetch(
          `${API_URL}/api/fine-tuning/by-source?source_type=chat&source_id=${encodeURIComponent(messageId)}`,
          { headers: getAdminHeaders() }
        )
        if (bySourceRes.ok) {
          const entry = await bySourceRes.json()
          setEntries((prev) => {
            const exists = prev.some((e) => e.id === entry.id)
            if (exists) return prev.map((e) => (e.id === entry.id ? { ...e, ...entry } : e))
            return [entry, ...prev]
          })
          openEditModal(entry)
        } else {
          const createRes = await fetch(`${API_URL}/api/fine-tuning/from-message`, {
            method: 'POST',
            headers: { ...getAdminHeaders(), 'Content-Type': 'application/json' },
            body: JSON.stringify({ message_id: messageId }),
          })
          if (!createRes.ok) {
            const err = await createRes.json()
            alert(err.detail || 'Failed to create fine-tune entry')
            return
          }
          const entry = await createRes.json()
          await loadEntries()
          await loadStats()
          openEditModal(entry)
        }
      } catch (e) {
        console.error('Fine-tune from message:', e)
        alert('Failed to open fine-tune entry')
      }
      // Clear ?message= from URL so refresh doesn't create duplicate
      if (typeof window !== 'undefined') {
        const u = new URL(window.location.href)
        u.searchParams.delete('message')
        window.history.replaceState({}, '', u.pathname + u.search)
      }
    }
    run()
  }, [searchParams, openEditModal])

  const loadEntries = async () => {
    try {
      setLoading(true)
      let url = `${API_URL}/api/fine-tuning?limit=100`
      if (statusFilter !== 'all') {
        url += `&status=${statusFilter}`
      }
      if (botFilter !== 'all') {
        url += `&bot_id=${botFilter}`
      }
      const response = await fetch(url, { headers: getAdminHeaders() })
      if (!response.ok) throw new Error('Failed to load entries')
      const data = await response.json()
      setEntries(data.items || [])
    } catch (err) {
      console.error('Failed to load entries:', err)
    } finally {
      setLoading(false)
    }
  }

  const loadBots = async () => {
    try {
      const response = await fetch(`${API_URL}/api/bots`, { headers: getAdminHeaders() })
      if (response.ok) {
        const data = await response.json()
        setBots(data.items || [])
      }
    } catch (err) {
      console.error('Failed to load bots:', err)
    }
  }

  const loadStats = async () => {
    try {
      const response = await fetch(`${API_URL}/api/fine-tuning/stats/summary`, { headers: getAdminHeaders() })
      if (response.ok) {
        const data = await response.json()
        setStats(data)
      }
    } catch (err) {
      console.error('Failed to load stats:', err)
    }
  }

  const handleApprove = async (entryId: string) => {
    try {
      const response = await fetch(`${API_URL}/api/fine-tuning/${entryId}/approve`, {
        method: 'POST',
        headers: getAdminHeaders(),
      })
      if (!response.ok) {
        const error = await response.json()
        alert(error.detail || 'Failed to approve')
        return
      }
      await loadEntries()
      await loadStats()
    } catch (err) {
      console.error('Failed to approve:', err)
    }
  }

  const handleReject = async (entryId: string) => {
    try {
      const response = await fetch(`${API_URL}/api/fine-tuning/${entryId}/reject`, {
        method: 'POST',
        headers: getAdminHeaders(),
      })
      if (!response.ok) throw new Error('Failed to reject')
      await loadEntries()
      await loadStats()
    } catch (err) {
      console.error('Failed to reject:', err)
    }
  }

  const handleDelete = async (entryId: string) => {
    if (!confirm('Delete this fine-tune entry?')) return

    try {
      const raw = localStorage.getItem('agent_info')
      const info = raw ? JSON.parse(raw) : null
      const adminId = info?.admin_id
      console.log('DELETE adminId:', adminId)
      if (!adminId) {
        throw new Error('Missing admin_id in localStorage')
      }
      const deleteUrl = `${API_URL}/api/fine-tuning/${entryId}?admin_id=${encodeURIComponent(String(adminId))}`
      const response = await fetch(deleteUrl, {
        method: 'DELETE',
        headers: {
          'X-Admin-Id': String(adminId),
        },
      })
      if (!response.ok) {
        const body = await response.text()
        console.error('Delete response body:', body)
        throw new Error('Failed to delete')
      }
      await loadEntries()
      await loadStats()
    } catch (err) {
      console.error('Failed to delete:', err)
    }
  }

  const handleSaveEdit = async () => {
    if (!editingEntry) return

    setSubmitting(true)
    try {
      const response = await fetch(`${API_URL}/api/fine-tuning/${editingEntry.id}`, {
        method: 'PUT',
        headers: { ...getAdminHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify({
          improved_response: improvedResponse,
          reviewer_notes: reviewerNotes,
        }),
      })
      if (!response.ok) throw new Error('Failed to save')
      await loadEntries()
      setShowEditModal(false)
      setEditingEntry(null)
    } catch (err) {
      console.error('Failed to save:', err)
      alert('Failed to save changes')
    } finally {
      setSubmitting(false)
    }
  }

  const getStatusIcon = (status: string) => {
    switch (status) {
      case 'approved':
        return <CheckCircle size={16} className="text-green-600" />
      case 'rejected':
        return <XCircle size={16} className="text-red-600" />
      case 'applied':
        return <Play size={16} className="text-blue-600" />
      default:
        return <Clock size={16} className="text-yellow-600" />
    }
  }

  const getStatusLabel = (status: string) => {
    switch (status) {
      case 'approved':
        return 'Approved'
      case 'rejected':
        return 'Rejected'
      case 'applied':
        return 'Applied'
      default:
        return 'Pending'
    }
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-2xl font-bold text-gray-900">Fine-Tuning</h2>
          <p className="text-gray-500 mt-1">
            Improve bot responses based on real conversations
          </p>
        </div>
        <button
          onClick={() => {
            loadEntries()
            loadStats()
          }}
          className="p-2 text-gray-600 hover:text-gray-900 hover:bg-gray-100 rounded-lg"
          title="Refresh"
        >
          <RefreshCw size={20} />
        </button>
      </div>

      {/* Stats Cards */}
      <div className="grid grid-cols-5 gap-4">
        <div className="bg-white rounded-xl shadow p-4">
          <div className="text-sm text-gray-500">Total Entries</div>
          <div className="text-2xl font-bold text-gray-900">{stats.total}</div>
        </div>
        <div className="bg-white rounded-xl shadow p-4">
          <div className="flex items-center gap-2 text-sm text-gray-500">
            <Clock size={14} className="text-yellow-600" />
            Pending
          </div>
          <div className="text-2xl font-bold text-gray-900">{stats.pending}</div>
        </div>
        <div className="bg-white rounded-xl shadow p-4">
          <div className="flex items-center gap-2 text-sm text-gray-500">
            <CheckCircle size={14} className="text-green-600" />
            Approved
          </div>
          <div className="text-2xl font-bold text-gray-900">{stats.approved}</div>
        </div>
        <div className="bg-white rounded-xl shadow p-4">
          <div className="flex items-center gap-2 text-sm text-gray-500">
            <XCircle size={14} className="text-red-600" />
            Rejected
          </div>
          <div className="text-2xl font-bold text-gray-900">{stats.rejected}</div>
        </div>
        <div className="bg-white rounded-xl shadow p-4">
          <div className="flex items-center gap-2 text-sm text-gray-500">
            <Play size={14} className="text-blue-600" />
            Applied
          </div>
          <div className="text-2xl font-bold text-gray-900">{stats.applied}</div>
        </div>
      </div>

      {/* Filters */}
      <div className="bg-white rounded-xl shadow p-4 flex items-center gap-4">
        <Filter size={18} className="text-gray-400" />
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="border border-gray-300 rounded-lg px-3 py-2"
        >
          <option value="all">All Status</option>
          <option value="pending">Pending</option>
          <option value="approved">Approved</option>
          <option value="rejected">Rejected</option>
          <option value="applied">Applied</option>
        </select>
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

      {/* Entries List */}
      {loading ? (
        <div className="flex items-center justify-center h-64">
          <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary-600" />
        </div>
      ) : entries.length === 0 ? (
        <div className="bg-white rounded-xl shadow p-12 text-center">
          <div className="text-gray-400 mb-4">
            <Sparkles size={48} className="mx-auto" />
          </div>
          <h3 className="text-lg font-medium text-gray-900 mb-2">No fine-tune entries yet</h3>
          <p className="text-gray-500 mb-4">
            Create entries from chat logs or call transcripts to improve bot responses.
          </p>
          <Link
            href="/admin/chat-logs"
            className="inline-flex px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700"
          >
            Go to Chat Logs
          </Link>
        </div>
      ) : (
        <div className="space-y-4">
          {entries.map((entry) => (
            <div key={entry.id} className="bg-white rounded-xl shadow p-6">
              <div className="flex items-start justify-between mb-4">
                <div className="flex items-center gap-3">
                  <div className={`w-10 h-10 rounded-full flex items-center justify-center ${
                    entry.source_type === 'chat' ? 'bg-blue-100' : 'bg-purple-100'
                  }`}>
                    {entry.source_type === 'chat' ? (
                      <MessageSquare size={18} className="text-blue-600" />
                    ) : (
                      <Phone size={18} className="text-purple-600" />
                    )}
                  </div>
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="font-medium text-gray-900">{entry.bot_name || 'Unknown Bot'}</span>
                      <span className="text-xs text-gray-500">
                        {entry.source_type === 'chat' ? 'From Chat' : 'From Call'}
                      </span>
                    </div>
                    <div className="text-sm text-gray-500">{formatDate(entry.created_at)}</div>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  {getStatusIcon(entry.status)}
                  <span className={`text-sm font-medium ${
                    entry.status === 'approved' ? 'text-green-600' :
                    entry.status === 'rejected' ? 'text-red-600' :
                    entry.status === 'applied' ? 'text-blue-600' :
                    'text-yellow-600'
                  }`}>
                    {getStatusLabel(entry.status)}
                  </span>
                </div>
              </div>

              {/* Query and Responses */}
              <div className="space-y-4">
                <div>
                  <div className="text-xs text-gray-500 mb-1">User Query</div>
                  <div className="p-3 bg-gray-100 rounded-lg text-sm">
                    {entry.original_query}
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <div className="text-xs text-gray-500 mb-1">Original Response</div>
                    <div className="p-3 bg-red-50 border border-red-200 rounded-lg text-sm max-h-32 overflow-y-auto">
                      {entry.original_response}
                    </div>
                  </div>
                  <div>
                    <div className="text-xs text-gray-500 mb-1">Improved Response</div>
                    <div className={`p-3 rounded-lg text-sm max-h-32 overflow-y-auto ${
                      entry.improved_response
                        ? 'bg-green-50 border border-green-200'
                        : 'bg-gray-50 border border-gray-200 text-gray-400 italic'
                    }`}>
                      {entry.improved_response || 'Not yet provided'}
                    </div>
                  </div>
                </div>

                {entry.reviewer_notes && (
                  <div>
                    <div className="text-xs text-gray-500 mb-1">Reviewer Notes</div>
                    <div className="p-3 bg-yellow-50 rounded-lg text-sm">
                      {entry.reviewer_notes}
                    </div>
                  </div>
                )}
              </div>

              {/* Actions */}
              <div className="flex items-center justify-between mt-4 pt-4 border-t">
                <div className="flex items-center gap-2">
                  <button
                    onClick={() => openEditModal(entry)}
                    className="px-3 py-1.5 bg-gray-100 text-gray-700 rounded-lg hover:bg-gray-200 flex items-center gap-1 text-sm"
                  >
                    <Edit2 size={14} />
                    Edit
                  </button>
                  <button
                    onClick={() => handleDelete(entry.id)}
                    className="px-3 py-1.5 bg-red-50 text-red-700 rounded-lg hover:bg-red-100 flex items-center gap-1 text-sm"
                  >
                    <Trash2 size={14} />
                    Delete
                  </button>
                </div>
                
                {entry.status === 'pending' && (
                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => handleReject(entry.id)}
                      className="px-3 py-1.5 bg-red-100 text-red-700 rounded-lg hover:bg-red-200 flex items-center gap-1 text-sm"
                    >
                      <X size={14} />
                      Reject
                    </button>
                    <button
                      onClick={() => handleApprove(entry.id)}
                      className="px-3 py-1.5 bg-green-600 text-white rounded-lg hover:bg-green-700 disabled:opacity-50 flex items-center gap-1 text-sm"
                    >
                      <Check size={14} />
                      Approve
                    </button>
                  </div>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Edit Modal */}
      <Modal
        isOpen={showEditModal}
        onClose={() => {
          setShowEditModal(false)
          setEditingEntry(null)
        }}
        title="Edit Fine-Tune Entry"
        size="lg"
      >
        {editingEntry && (
          <div className="space-y-4">
            <div>
              <div className="text-sm font-medium text-gray-700 mb-1">User Query</div>
              <div className="p-3 bg-gray-100 rounded-lg text-sm">
                {editingEntry.original_query}
              </div>
            </div>

            <div>
              <div className="text-sm font-medium text-gray-700 mb-1">Original Response</div>
              <div className="p-3 bg-red-50 border border-red-200 rounded-lg text-sm">
                {editingEntry.original_response}
              </div>
            </div>

            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">
                Improved Response *
              </label>
              <textarea
                value={improvedResponse}
                onChange={(e) => setImprovedResponse(e.target.value)}
                placeholder="Write a better response that the bot should give..."
                rows={6}
                className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
              />
            </div>

            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">
                Reviewer Notes (optional)
              </label>
              <textarea
                value={reviewerNotes}
                onChange={(e) => setReviewerNotes(e.target.value)}
                placeholder="Notes about why this response is better..."
                rows={3}
                className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
              />
            </div>

            <div className="flex justify-end gap-3 pt-4 border-t">
              <button
                onClick={() => setShowEditModal(false)}
                className="px-4 py-2 text-gray-700 hover:bg-gray-100 rounded-lg"
              >
                Cancel
              </button>
              <button
                onClick={handleSaveEdit}
                disabled={submitting || !improvedResponse.trim()}
                className="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50 flex items-center gap-2"
              >
                {submitting && <Loader2 size={18} className="animate-spin" />}
                Save Changes
              </button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  )
}
