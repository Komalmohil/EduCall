'use client'

import { useState, useEffect } from 'react'
import { formatDate } from '@/lib/formatDate'
import { 
  Plus, 
  Pencil, 
  Trash2, 
  Phone, 
  Mail, 
  Check,
  X,
  Loader2,
  Users,
  MessageSquare,
  Bot,
  Circle,
} from 'lucide-react'

import { getAdminHeaders } from '@/lib/api'

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

interface Agent {
  id: string
  name: string
  email: string
  phone_number: string | null
  is_active: boolean
  is_available: boolean
  total_conversations: number
  active_conversations_count: number
  created_at: string
  bots: { id: string; name: string }[]
}

interface BotOption {
  id: string
  name: string
}

interface AgentFormData {
  name: string
  email: string
  phone_number: string
  password: string
  bot_ids: string[]
}

export default function AgentsPage() {
  const [agents, setAgents] = useState<Agent[]>([])
  const [bots, setBots] = useState<BotOption[]>([])
  const [loading, setLoading] = useState(true)
  const [isModalOpen, setIsModalOpen] = useState(false)
  const [editingAgent, setEditingAgent] = useState<Agent | null>(null)
  const [formData, setFormData] = useState<AgentFormData>({
    name: '',
    email: '',
    phone_number: '',
    password: '',
    bot_ids: [],
  })
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    fetchAgents()
    fetchBots()
  }, [])

  const fetchAgents = async () => {
    try {
      const res = await fetch(`${API_URL}/api/agents`, { headers: getAdminHeaders() })
      const data = await res.json()
      setAgents(data.items || [])
    } catch (err) {
      console.error('Failed to fetch agents:', err)
    } finally {
      setLoading(false)
    }
  }

  const fetchBots = async () => {
    try {
      const res = await fetch(`${API_URL}/api/bots`, { headers: getAdminHeaders() })
      const data = await res.json()
      setBots(data.items || [])
    } catch (err) {
      console.error('Failed to fetch bots:', err)
    }
  }

  const openModal = (agent?: Agent) => {
    if (agent) {
      setEditingAgent(agent)
      setFormData({
        name: agent.name,
        email: agent.email,
        phone_number: agent.phone_number || '',
        password: '',
        bot_ids: agent.bots.map(b => b.id),
      })
    } else {
      setEditingAgent(null)
      setFormData({
        name: '',
        email: '',
        phone_number: '',
        password: '',
        bot_ids: [],
      })
    }
    setError('')
    setIsModalOpen(true)
  }

  const closeModal = () => {
    setIsModalOpen(false)
    setEditingAgent(null)
    setError('')
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setSaving(true)
    setError('')

    try {
      const url = editingAgent 
        ? `${API_URL}/api/agents/${editingAgent.id}`
        : `${API_URL}/api/agents`
      
      const method = editingAgent ? 'PUT' : 'POST'
      
      const body: any = {
        name: formData.name,
        email: formData.email,
        phone_number: formData.phone_number || null,
      }
      
      if (formData.password) {
        body.password = formData.password
      }

      const res = await fetch(url, {
        method,
        headers: { ...getAdminHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      })

      if (!res.ok) {
        const data = await res.json()
        throw new Error(data.detail || 'Failed to save agent')
      }

      const savedAgent = await res.json()

      // Assign bots if any selected
      if (formData.bot_ids.length > 0) {
        await fetch(`${API_URL}/api/agents/${savedAgent.id}/bots`, {
          method: 'POST',
          headers: { ...getAdminHeaders(), 'Content-Type': 'application/json' },
          body: JSON.stringify({ bot_ids: formData.bot_ids }),
        })
      }

      await fetchAgents()
      closeModal()
    } catch (err: any) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  const handleDelete = async (agent: Agent) => {
    if (!confirm(`Are you sure you want to delete ${agent.name}?`)) return

    try {
      const res = await fetch(`${API_URL}/api/agents/${agent.id}`, {
        method: 'DELETE',
        headers: getAdminHeaders(),
      })

      if (!res.ok) {
        const data = await res.json()
        throw new Error(data.detail || 'Failed to delete agent')
      }

      await fetchAgents()
    } catch (err: any) {
      alert(err.message)
    }
  }

  const toggleActive = async (agent: Agent) => {
    try {
      await fetch(`${API_URL}/api/agents/${agent.id}`, {
        method: 'PUT',
        headers: { ...getAdminHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify({ is_active: !agent.is_active }),
      })
      await fetchAgents()
    } catch (err) {
      console.error('Failed to toggle agent status:', err)
    }
  }

  const toggleBotSelection = (botId: string) => {
    setFormData(prev => ({
      ...prev,
      bot_ids: prev.bot_ids.includes(botId)
        ? prev.bot_ids.filter(id => id !== botId)
        : [...prev.bot_ids, botId],
    }))
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <Loader2 className="w-8 h-8 animate-spin text-primary-600" />
      </div>
    )
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Counselors</h1>
          <p className="text-gray-500 mt-1">
            Manage counselors who can take over conversations from your admissions AI
          </p>
        </div>
        <button
          onClick={() => openModal()}
          className="flex items-center gap-2 px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 transition-colors"
        >
          <Plus size={20} />
          Add counselor
        </button>
      </div>

      {/* Stats */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
        <div className="bg-white rounded-lg p-4 shadow-sm border">
          <div className="flex items-center gap-3">
            <div className="p-2 bg-blue-100 rounded-lg">
              <Users className="w-5 h-5 text-blue-600" />
            </div>
            <div>
              <p className="text-sm text-gray-500">Total counselors</p>
              <p className="text-xl font-semibold">{agents.length}</p>
            </div>
          </div>
        </div>
        <div className="bg-white rounded-lg p-4 shadow-sm border">
          <div className="flex items-center gap-3">
            <div className="p-2 bg-green-100 rounded-lg">
              <Circle className="w-5 h-5 text-green-600 fill-green-600" />
            </div>
            <div>
              <p className="text-sm text-gray-500">Online</p>
              <p className="text-xl font-semibold">
                {agents.filter(a => a.is_available).length}
              </p>
            </div>
          </div>
        </div>
        <div className="bg-white rounded-lg p-4 shadow-sm border">
          <div className="flex items-center gap-3">
            <div className="p-2 bg-purple-100 rounded-lg">
              <MessageSquare className="w-5 h-5 text-purple-600" />
            </div>
            <div>
              <p className="text-sm text-gray-500">Active Chats</p>
              <p className="text-xl font-semibold">
                {agents.reduce((sum, a) => sum + a.active_conversations_count, 0)}
              </p>
            </div>
          </div>
        </div>
        <div className="bg-white rounded-lg p-4 shadow-sm border">
          <div className="flex items-center gap-3">
            <div className="p-2 bg-orange-100 rounded-lg">
              <Bot className="w-5 h-5 text-orange-600" />
            </div>
            <div>
              <p className="text-sm text-gray-500">Assigned Bots</p>
              <p className="text-xl font-semibold">
                {new Set(agents.flatMap(a => a.bots.map(b => b.id))).size}
              </p>
            </div>
          </div>
        </div>
      </div>

      {/* Counselors table */}
      <div className="bg-white rounded-lg shadow-sm border overflow-hidden">
        <table className="w-full">
          <thead className="bg-gray-50 border-b">
            <tr>
              <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                Counselor
              </th>
              <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                Contact
              </th>
              <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                Status
              </th>
              <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                Assigned Bots
              </th>
              <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                Conversations
              </th>
              <th className="px-6 py-3 text-right text-xs font-medium text-gray-500 uppercase tracking-wider">
                Actions
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-200">
            {agents.length === 0 ? (
              <tr>
                <td colSpan={6} className="px-6 py-12 text-center text-gray-500">
                  No counselors configured. Click &quot;Add counselor&quot; to create one.
                </td>
              </tr>
            ) : (
              agents.map(agent => (
                <tr key={agent.id} className="hover:bg-gray-50">
                  <td className="px-6 py-4">
                    <div className="flex items-center gap-3">
                      <div className="w-10 h-10 bg-primary-100 rounded-full flex items-center justify-center">
                        <span className="text-primary-600 font-semibold">
                          {agent.name.charAt(0).toUpperCase()}
                        </span>
                      </div>
                      <div>
                        <p className="font-medium text-gray-900">{agent.name}</p>
                        <p className="text-sm text-gray-500">
                          Added {formatDate(agent.created_at)}
                        </p>
                      </div>
                    </div>
                  </td>
                  <td className="px-6 py-4">
                    <div className="space-y-1">
                      <div className="flex items-center gap-2 text-sm text-gray-600">
                        <Mail size={14} />
                        {agent.email}
                      </div>
                      {agent.phone_number && (
                        <div className="flex items-center gap-2 text-sm text-gray-600">
                          <Phone size={14} />
                          {agent.phone_number}
                        </div>
                      )}
                    </div>
                  </td>
                  <td className="px-6 py-4">
                    <div className="flex flex-col gap-1">
                      <span className={`inline-flex items-center gap-1 px-2 py-1 rounded-full text-xs font-medium ${
                        agent.is_active 
                          ? 'bg-green-100 text-green-700' 
                          : 'bg-gray-100 text-gray-700'
                      }`}>
                        {agent.is_active ? <Check size={12} /> : <X size={12} />}
                        {agent.is_active ? 'Active' : 'Inactive'}
                      </span>
                      {agent.is_available && (
                        <span className="inline-flex items-center gap-1 px-2 py-1 rounded-full text-xs font-medium bg-blue-100 text-blue-700">
                          <Circle size={8} className="fill-blue-500" />
                          Online
                        </span>
                      )}
                    </div>
                  </td>
                  <td className="px-6 py-4">
                    {agent.bots.length > 0 ? (
                      <div className="flex flex-wrap gap-1">
                        {agent.bots.map(bot => (
                          <span
                            key={bot.id}
                            className="px-2 py-1 bg-purple-100 text-purple-700 rounded text-xs"
                          >
                            {bot.name}
                          </span>
                        ))}
                      </div>
                    ) : (
                      <span className="text-gray-400 text-sm">No bots assigned</span>
                    )}
                  </td>
                  <td className="px-6 py-4">
                    <div className="text-sm">
                      <p className="text-gray-900 font-medium">
                        {agent.active_conversations_count} active
                      </p>
                      <p className="text-gray-500">
                        {agent.total_conversations} total
                      </p>
                    </div>
                  </td>
                  <td className="px-6 py-4 text-right">
                    <div className="flex items-center justify-end gap-2">
                      <button
                        onClick={() => toggleActive(agent)}
                        className={`p-2 rounded-lg transition-colors ${
                          agent.is_active
                            ? 'text-orange-600 hover:bg-orange-50'
                            : 'text-green-600 hover:bg-green-50'
                        }`}
                        title={agent.is_active ? 'Deactivate' : 'Activate'}
                      >
                        {agent.is_active ? <X size={18} /> : <Check size={18} />}
                      </button>
                      <button
                        onClick={() => openModal(agent)}
                        className="p-2 text-gray-600 hover:bg-gray-100 rounded-lg transition-colors"
                        title="Edit"
                      >
                        <Pencil size={18} />
                      </button>
                      <button
                        onClick={() => handleDelete(agent)}
                        className="p-2 text-red-600 hover:bg-red-50 rounded-lg transition-colors"
                        title="Delete"
                      >
                        <Trash2 size={18} />
                      </button>
                    </div>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {/* Modal */}
      {isModalOpen && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50">
          <div className="bg-white rounded-xl shadow-xl max-w-lg w-full mx-4 max-h-[90vh] overflow-y-auto">
            <div className="p-6 border-b">
              <h2 className="text-xl font-semibold">
                {editingAgent ? 'Edit counselor' : 'Add counselor'}
              </h2>
            </div>
            
            <form onSubmit={handleSubmit} className="p-6 space-y-4">
              {error && (
                <div className="p-3 bg-red-50 text-red-600 rounded-lg text-sm">
                  {error}
                </div>
              )}

              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">
                  Name *
                </label>
                <input
                  type="text"
                  value={formData.name}
                  onChange={e => setFormData(prev => ({ ...prev, name: e.target.value }))}
                  className="w-full px-3 py-2 border rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
                  required
                />
              </div>

              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">
                  Email *
                </label>
                <input
                  type="email"
                  value={formData.email}
                  onChange={e => setFormData(prev => ({ ...prev, email: e.target.value }))}
                  className="w-full px-3 py-2 border rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
                  required
                />
              </div>

              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">
                  Phone Number (for voice transfers)
                </label>
                <input
                  type="tel"
                  value={formData.phone_number}
                  onChange={e => setFormData(prev => ({ ...prev, phone_number: e.target.value }))}
                  className="w-full px-3 py-2 border rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
                  placeholder="+1234567890"
                />
              </div>

              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">
                  {editingAgent ? 'New Password (leave blank to keep current)' : 'Password *'}
                </label>
                <input
                  type="password"
                  value={formData.password}
                  onChange={e => setFormData(prev => ({ ...prev, password: e.target.value }))}
                  className="w-full px-3 py-2 border rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
                  required={!editingAgent}
                />
              </div>

              <div>
                <label className="block text-sm font-medium text-gray-700 mb-2">
                  Assign to Bots
                </label>
                <div className="space-y-2 max-h-40 overflow-y-auto border rounded-lg p-3">
                  {bots.length === 0 ? (
                    <p className="text-gray-500 text-sm">No bots available</p>
                  ) : (
                    bots.map(bot => (
                      <label
                        key={bot.id}
                        className="flex items-center gap-2 cursor-pointer"
                      >
                        <input
                          type="checkbox"
                          checked={formData.bot_ids.includes(bot.id)}
                          onChange={() => toggleBotSelection(bot.id)}
                          className="rounded border-gray-300 text-primary-600 focus:ring-primary-500"
                        />
                        <span className="text-sm text-gray-700">{bot.name}</span>
                      </label>
                    ))
                  )}
                </div>
              </div>

              <div className="flex justify-end gap-3 pt-4 border-t">
                <button
                  type="button"
                  onClick={closeModal}
                  className="px-4 py-2 text-gray-700 hover:bg-gray-100 rounded-lg transition-colors"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={saving}
                  className="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 transition-colors disabled:opacity-50 flex items-center gap-2"
                >
                  {saving && <Loader2 size={16} className="animate-spin" />}
                  {editingAgent ? 'Save changes' : 'Create counselor'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  )
}
