'use client'

import { useState, useEffect } from 'react'
import Link from 'next/link'
import * as formatDateLib from '@/lib/formatDate'
import {
  Bot,
  Plus,
  Edit2,
  Trash2,
  Search,
  RefreshCw,
  Play,
  Settings,
  Database,
  MessageSquare,
  Phone,
  Power,
  PowerOff,
  ChevronRight,
  X,
  Loader2,
  Check,
  Sparkles,
  Headphones,
  PhoneForwarded,
  Code,
  Copy,
} from 'lucide-react'
import { getAdminHeaders } from '@/lib/api'

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'
const EMBED_BASE_URL = process.env.NEXT_PUBLIC_APP_URL || (typeof window !== 'undefined' ? window.location.origin : '')

/**
 * "Open demo page" / download HTML must load /embed from the Next app (this tab's origin).
 * If NEXT_PUBLIC_APP_URL points at the API host, the copied snippet breaks; demo ignores that and uses window.location.origin.
 * When API is another origin, add ?backend= so the widget's WebSocket reaches FastAPI.
 */
function buildDemoEmbedUrl(botId: string): string {
  const u = new URL('/embed', window.location.origin)
  u.searchParams.set('bot', botId)
  try {
    const raw = (process.env.NEXT_PUBLIC_API_URL || '').trim().replace(/\/+$/, '')
    if (!raw) return u.toString()
    const apiOrigin = new URL(raw.startsWith('http') ? raw : `https://${raw}`).origin
    if (apiOrigin !== window.location.origin) {
      u.searchParams.set('backend', raw)
    }
  } catch {
    /* leave bot only */
  }
  return u.toString()
}

function formatDate(value: string | Date | null | undefined): string {
  const fn = typeof formatDateLib.formatDate === 'function' ? formatDateLib.formatDate : null
  const str = value instanceof Date ? value.toISOString() : value
  if (fn) return fn(str)
  if (value == null || value === '') return '—'
  try {
    const d = typeof value === 'string' ? new Date(value) : value
    if (Number.isNaN(d.getTime())) return '—'
    return d.toLocaleString(undefined, { month: 'short', day: 'numeric', year: 'numeric', hour: '2-digit', minute: '2-digit' })
  } catch {
    return '—'
  }
}

interface BotData {
  id: string
  name: string
  description: string | null
  nickname: string | null
  organization_name: string | null
  avatar_url: string | null
  personality: string
  model: string
  temperature: number
  language: string
  fallback_action: string
  fallback_contact: string | null
  escalation_enabled: boolean
  escalation_phone_number: string | null
  escalation_mode: string
  auto_escalate_on_failure: boolean
  escalation_timeout_seconds: number
  is_active: boolean
  is_default_for_calls: boolean
  last_trained_at: string | null
  created_at: string
  updated_at: string | null
  knowledge_base_count?: number
  conversation_count?: number
  knowledge_bases?: Array<{ id: string; name: string }>
}

interface AgentData {
  id: string
  name: string
  email: string
  is_available: boolean
  is_primary?: boolean
}

interface KnowledgeBase {
  id: string
  name: string
  description: string | null
}

// Modal Component
function Modal({ isOpen, onClose, title, children, size = 'md' }: {
  isOpen: boolean
  onClose: () => void
  title: string
  children: React.ReactNode
  size?: 'sm' | 'md' | 'lg' | 'xl'
}) {
  if (!isOpen) return null

  const sizeClasses = {
    sm: 'max-w-sm',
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

// Personality options
const PERSONALITY_OPTIONS = [
  { value: 'factual', label: 'Factual', description: 'Precise, fact-based responses' },
  { value: 'creative', label: 'Creative', description: 'More creative and engaging' },
  { value: 'customer_support', label: 'Customer Support', description: 'Friendly and helpful' },
  { value: 'technical_support', label: 'Technical Support', description: 'Technical troubleshooting' },
  { value: 'employee_helpdesk', label: 'Employee Helpdesk', description: 'Internal IT/HR support' },
  { value: 'marketing', label: 'Marketing', description: 'Promotional and persuasive' },
  { value: 'guided', label: 'Guided', description: 'Step-by-step guidance' },
  { value: 'base_ai', label: 'Base AI', description: 'Minimal personality' },
]

const MODEL_OPTIONS = [
  { value: 'gpt-4o-mini', label: 'GPT-4o Mini', description: 'Fast & cost-effective' },
  { value: 'gpt-4o', label: 'GPT-4o', description: 'Most capable' },
  { value: 'gpt-4-turbo-preview', label: 'GPT-4 Turbo', description: 'Fast, long context' },
  { value: 'claude-3.5-sonnet', label: 'Claude 3.5 Sonnet', description: 'Balanced performance' },
]

const FALLBACK_OPTIONS = [
  { value: 'nothing', label: 'Do Nothing', description: "Say you don't know" },
  { value: 'best_guess', label: 'Best Guess', description: 'Attempt an answer anyway' },
  { value: 'contact_support', label: 'Contact Support', description: 'Offer to connect with human' },
]

const ESCALATION_MODE_OPTIONS = [
  { value: 'first_available', label: 'First Available', description: 'Assign to first available agent' },
  { value: 'round_robin', label: 'Round Robin', description: 'Distribute evenly among agents' },
  { value: 'broadcast', label: 'Broadcast (parallel ring)', description: 'All linked agents get a ring in parallel; first to pick handles the call' },
  { value: 'specific_agent', label: 'Specific Agent', description: 'Always assign to primary agent' },
]

export default function BotsPage() {
  const [bots, setBots] = useState<BotData[]>([])
  const [knowledgeBases, setKnowledgeBases] = useState<KnowledgeBase[]>([])
  const [loading, setLoading] = useState(true)
  const [searchQuery, setSearchQuery] = useState('')
  const [showCreateModal, setShowCreateModal] = useState(false)
  const [showEditModal, setShowEditModal] = useState(false)
  const [showKbModal, setShowKbModal] = useState(false)
  const [showEscalationModal, setShowEscalationModal] = useState(false)
  const [showEmbedModal, setShowEmbedModal] = useState(false)
  const [embedCopied, setEmbedCopied] = useState(false)
  const [editingBot, setEditingBot] = useState<BotData | null>(null)
  const [embedBot, setEmbedBot] = useState<BotData | null>(null)
  const [botAgents, setBotAgents] = useState<AgentData[]>([])
  const [allAgents, setAllAgents] = useState<AgentData[]>([])
  const [submitting, setSubmitting] = useState(false)
  const [wizardStep, setWizardStep] = useState(1)

  // Escalation form states
  const [formEscalationEnabled, setFormEscalationEnabled] = useState(true)
  const [formEscalationPhone, setFormEscalationPhone] = useState('')
  const [formEscalationMode, setFormEscalationMode] = useState('first_available')
  const [formAutoEscalate, setFormAutoEscalate] = useState(false)
  const [formEscalationTimeout, setFormEscalationTimeout] = useState(300)
  const [selectedAgentIds, setSelectedAgentIds] = useState<Set<string>>(new Set())
  const [primaryAgentId, setPrimaryAgentId] = useState<string | null>(null)

  // Form states
  const [formName, setFormName] = useState('')
  const [formDescription, setFormDescription] = useState('')
  const [formNickname, setFormNickname] = useState('')
  const [formOrganization, setFormOrganization] = useState('')
  const [formAvatarUrl, setFormAvatarUrl] = useState('')
  const [formPersonality, setFormPersonality] = useState('customer_support')
  const [formModel, setFormModel] = useState('gpt-4o-mini')
  const [formTemperature, setFormTemperature] = useState(0.7)
  const [formLanguage, setFormLanguage] = useState('auto')
  const [formFallbackAction, setFormFallbackAction] = useState('contact_support')
  const [formFallbackContact, setFormFallbackContact] = useState('')
  const [selectedKbIds, setSelectedKbIds] = useState<Set<string>>(new Set())

  useEffect(() => {
    loadBots()
    loadKnowledgeBases()
    loadAllAgents()
  }, [])

  const loadAllAgents = async () => {
    try {
      const response = await fetch(`${API_URL}/api/agents`, { headers: getAdminHeaders() })
      if (!response.ok) throw new Error('Failed to load agents')
      const data = await response.json()
      setAllAgents(data.items || [])
    } catch (err) {
      console.error('Failed to load agents:', err)
    }
  }

  const loadBotAgents = async (botId: string) => {
    try {
      const response = await fetch(`${API_URL}/api/agents/by-bot/${botId}`, { headers: getAdminHeaders() })
      if (!response.ok) throw new Error('Failed to load bot agents')
      const data = await response.json()
      setBotAgents(data.agents || [])
      setSelectedAgentIds(new Set(data.agents?.map((a: AgentData) => a.id) || []))
      setPrimaryAgentId(data.primary_agent_id || null)
    } catch (err) {
      console.error('Failed to load bot agents:', err)
    }
  }

  const loadBots = async () => {
    try {
      setLoading(true)
      const response = await fetch(`${API_URL}/api/bots`, { headers: getAdminHeaders() })
      if (!response.ok) throw new Error('Failed to load bots')
      const data = await response.json()
      setBots(data.items || [])
    } catch (err) {
      console.error('Failed to load bots:', err)
    } finally {
      setLoading(false)
    }
  }

  const loadKnowledgeBases = async () => {
    try {
      const response = await fetch(`${API_URL}/api/knowledge/bases`, { headers: getAdminHeaders() })
      if (!response.ok) throw new Error('Failed to load knowledge bases')
      const data = await response.json()
      setKnowledgeBases(data.items || [])
    } catch (err) {
      console.error('Failed to load knowledge bases:', err)
    }
  }

  const resetForm = () => {
    setFormName('')
    setFormDescription('')
    setFormNickname('')
    setFormOrganization('')
    setFormAvatarUrl('')
    setFormPersonality('customer_support')
    setFormModel('gpt-4o-mini')
    setFormTemperature(0.7)
    setFormLanguage('auto')
    setFormFallbackAction('contact_support')
    setFormFallbackContact('')
    setSelectedKbIds(new Set())
    setWizardStep(1)
  }

  const handleCreate = async () => {
    if (!formName.trim()) {
      alert('Please provide a name')
      return
    }

    setSubmitting(true)
    try {
      const response = await fetch(`${API_URL}/api/bots`, {
        method: 'POST',
        headers: { ...getAdminHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: formName,
          description: formDescription || null,
          nickname: formNickname || null,
          organization_name: formOrganization || null,
          avatar_url: formAvatarUrl || null,
          personality: formPersonality,
          model: formModel,
          temperature: formTemperature,
          language: formLanguage,
          fallback_action: formFallbackAction,
          fallback_contact: formFallbackContact || null,
          knowledge_base_ids: Array.from(selectedKbIds),
        }),
      })
      if (!response.ok) throw new Error('Failed to create bot')
      await loadBots()
      setShowCreateModal(false)
      resetForm()
    } catch (err) {
      console.error('Failed to create bot:', err)
      alert('Failed to create bot')
    } finally {
      setSubmitting(false)
    }
  }

  const handleUpdate = async () => {
    if (!editingBot || !formName.trim()) {
      alert('Please provide a name')
      return
    }

    setSubmitting(true)
    try {
      const response = await fetch(`${API_URL}/api/bots/${editingBot.id}`, {
        method: 'PUT',
        headers: { ...getAdminHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: formName,
          description: formDescription || null,
          nickname: formNickname || null,
          organization_name: formOrganization || null,
          avatar_url: formAvatarUrl || null,
          personality: formPersonality,
          model: formModel,
          temperature: formTemperature,
          language: formLanguage,
          fallback_action: formFallbackAction,
          fallback_contact: formFallbackContact || null,
        }),
      })
      if (!response.ok) throw new Error('Failed to update bot')
      await loadBots()
      setShowEditModal(false)
      setEditingBot(null)
      resetForm()
    } catch (err) {
      console.error('Failed to update bot:', err)
      alert('Failed to update bot')
    } finally {
      setSubmitting(false)
    }
  }

  const handleDelete = async (bot: BotData) => {
    if (!confirm(`Delete "${bot.name}"? This will remove all prompts and fine-tuning data.`)) return

    try {
      const response = await fetch(`${API_URL}/api/bots/${bot.id}`, {
        method: 'DELETE',
        headers: getAdminHeaders(),
      })
      if (!response.ok) throw new Error('Failed to delete bot')
      await loadBots()
    } catch (err) {
      console.error('Failed to delete bot:', err)
      alert('Failed to delete bot')
    }
  }

  const handleToggleActive = async (bot: BotData) => {
    try {
      const response = await fetch(`${API_URL}/api/bots/${bot.id}`, {
        method: 'PUT',
        headers: { ...getAdminHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify({ is_active: !bot.is_active }),
      })
      if (!response.ok) throw new Error('Failed to update bot')
      await loadBots()
    } catch (err) {
      console.error('Failed to toggle bot status:', err)
    }
  }

  const handleSetDefaultForCalls = async (bot: BotData) => {
    try {
      const response = await fetch(`${API_URL}/api/bots/${bot.id}`, {
        method: 'PUT',
        headers: { ...getAdminHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify({ is_default_for_calls: true }),
      })
      if (!response.ok) throw new Error('Failed to update bot')
      await loadBots()
    } catch (err) {
      console.error('Failed to set default for calls:', err)
    }
  }

  const handleLinkKnowledgeBases = async () => {
    if (!editingBot) return

    setSubmitting(true)
    try {
      const response = await fetch(`${API_URL}/api/bots/${editingBot.id}/knowledge-bases`, {
        method: 'POST',
        headers: { ...getAdminHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify({
          knowledge_base_ids: Array.from(selectedKbIds),
        }),
      })
      if (!response.ok) throw new Error('Failed to link knowledge bases')
      await loadBots()
      setShowKbModal(false)
    } catch (err) {
      console.error('Failed to link knowledge bases:', err)
      alert('Failed to link knowledge bases')
    } finally {
      setSubmitting(false)
    }
  }

  const openEditModal = (bot: BotData) => {
    setEditingBot(bot)
    setFormName(bot.name)
    setFormDescription(bot.description || '')
    setFormNickname(bot.nickname || '')
    setFormOrganization(bot.organization_name || '')
    setFormAvatarUrl(bot.avatar_url || '')
    setFormPersonality(bot.personality)
    setFormModel(bot.model)
    setFormTemperature(bot.temperature)
    setFormLanguage(bot.language)
    setFormFallbackAction(bot.fallback_action)
    setFormFallbackContact(bot.fallback_contact || '')
    setShowEditModal(true)
  }

  const openKbModal = (bot: BotData) => {
    setEditingBot(bot)
    const linkedIds = new Set(bot.knowledge_bases?.map(kb => kb.id) || [])
    setSelectedKbIds(linkedIds)
    setShowKbModal(true)
  }

  const openEscalationModal = async (bot: BotData) => {
    setEditingBot(bot)
    setFormEscalationEnabled(bot.escalation_enabled ?? true)
    setFormEscalationPhone(bot.escalation_phone_number || '')
    setFormEscalationMode(bot.escalation_mode || 'first_available')
    setFormAutoEscalate(bot.auto_escalate_on_failure ?? false)
    setFormEscalationTimeout(bot.escalation_timeout_seconds || 300)
    await loadBotAgents(bot.id)
    setShowEscalationModal(true)
  }

  const handleUpdateEscalation = async () => {
    if (!editingBot) return

    setSubmitting(true)
    try {
      // Update escalation config
      const configResponse = await fetch(`${API_URL}/api/agents/by-bot/${editingBot.id}/escalation-config`, {
        method: 'PUT',
        headers: { ...getAdminHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify({
          escalation_enabled: formEscalationEnabled,
          escalation_phone_number: formEscalationPhone || null,
          escalation_mode: formEscalationMode,
          auto_escalate_on_failure: formAutoEscalate,
          escalation_timeout_seconds: formEscalationTimeout,
        }),
      })
      if (!configResponse.ok) throw new Error('Failed to update escalation config')

      // Update agent assignments
      const agentResponse = await fetch(`${API_URL}/api/agents/by-bot/${editingBot.id}`, {
        method: 'POST',
        headers: { ...getAdminHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify({
          agent_ids: Array.from(selectedAgentIds),
          primary_agent_id: primaryAgentId,
        }),
      })
      if (!agentResponse.ok) throw new Error('Failed to update agent assignments')

      await loadBots()
      setShowEscalationModal(false)
    } catch (err) {
      console.error('Failed to update escalation settings:', err)
      alert('Failed to update escalation settings')
    } finally {
      setSubmitting(false)
    }
  }

  const getPersonalityLabel = (value: string) => {
    return PERSONALITY_OPTIONS.find(p => p.value === value)?.label || value
  }

  const getModelLabel = (value: string) => {
    return MODEL_OPTIONS.find(m => m.value === value)?.label || value
  }

  const filteredBots = searchQuery
    ? bots.filter(bot =>
      bot.name.toLowerCase().includes(searchQuery.toLowerCase()) ||
      bot.description?.toLowerCase().includes(searchQuery.toLowerCase())
    )
    : bots

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-2xl font-bold text-gray-900">AI Bots</h2>
          <p className="text-gray-500 mt-1">
            Create and manage AI bots with custom personalities and knowledge bases
          </p>
        </div>
        <div className="flex items-center gap-3">
          <button
            onClick={() => setShowCreateModal(true)}
            className="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 flex items-center gap-2"
          >
            <Plus size={18} />
            Create Bot
          </button>
          <button
            onClick={loadBots}
            className="p-2 text-gray-600 hover:text-gray-900 hover:bg-gray-100 rounded-lg"
            title="Refresh"
          >
            <RefreshCw size={20} />
          </button>
        </div>
      </div>

      {/* Search */}
      <div className="bg-white rounded-xl shadow p-4">
        <div className="relative">
          <Search size={18} className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search bots..."
            className="w-full pl-10 pr-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
          />
        </div>
      </div>

      {/* Bots Grid */}
      {loading ? (
        <div className="flex items-center justify-center h-64">
          <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary-600" />
        </div>
      ) : filteredBots.length === 0 ? (
        <div className="bg-white rounded-xl shadow p-12 text-center">
          <div className="text-gray-400 mb-4">
            <Bot size={48} className="mx-auto" />
          </div>
          <h3 className="text-lg font-medium text-gray-900 mb-2">No bots yet</h3>
          <p className="text-gray-500 mb-4">
            Create your first AI bot to start handling conversations.
          </p>
          <button
            onClick={() => setShowCreateModal(true)}
            className="inline-flex px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700"
          >
            Create Your First Bot
          </button>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          {filteredBots.map((bot) => (
            <div
              key={bot.id}
              className={`bg-white rounded-xl shadow hover:shadow-md transition-shadow ${!bot.is_active ? 'opacity-60' : ''
                }`}
            >
              <div className="p-6">
                <div className="flex items-start justify-between mb-4">
                  <div className="flex items-center gap-3">
                    <div className={`w-12 h-12 rounded-xl flex items-center justify-center ${bot.is_active ? 'bg-primary-100' : 'bg-gray-100'
                      }`}>
                      <Bot size={24} className={bot.is_active ? 'text-primary-600' : 'text-gray-400'} />
                    </div>
                    <div>
                      <div className="flex items-center gap-2">
                        <h3 className="font-semibold text-gray-900">{bot.name}</h3>
                        {bot.is_default_for_calls && (
                          <span className="px-2 py-0.5 bg-blue-100 text-blue-700 text-xs rounded-full flex items-center gap-1">
                            <Phone size={10} />
                            Calls
                          </span>
                        )}
                      </div>
                      <p className="text-sm text-gray-500">
                        {getPersonalityLabel(bot.personality)} - {getModelLabel(bot.model)}
                      </p>
                    </div>
                  </div>
                  <button
                    onClick={() => handleToggleActive(bot)}
                    className={`p-2 rounded-lg ${bot.is_active
                        ? 'text-green-600 hover:bg-green-50'
                        : 'text-gray-400 hover:bg-gray-100'
                      }`}
                    title={bot.is_active ? 'Active - Click to deactivate' : 'Inactive - Click to activate'}
                  >
                    {bot.is_active ? <Power size={20} /> : <PowerOff size={20} />}
                  </button>
                </div>

                {bot.description && (
                  <p className="text-sm text-gray-600 mb-4 line-clamp-2">{bot.description}</p>
                )}

                <div className="grid grid-cols-3 gap-4 mb-4">
                  <button
                    type="button"
                    onClick={() => openKbModal(bot)}
                    className="text-center p-2 bg-gray-50 rounded-lg hover:bg-gray-100 focus:bg-gray-100 focus:outline-none focus:ring-2 focus:ring-primary-500 focus:ring-inset cursor-pointer transition-colors"
                    title="Link Knowledge Bases"
                  >
                    <div className="text-lg font-semibold text-gray-900">{bot.knowledge_base_count || 0}</div>
                    <div className="text-xs text-gray-500">Knowledge Bases</div>
                  </button>
                  <div className="text-center p-2 bg-gray-50 rounded-lg">
                    <div className="text-lg font-semibold text-gray-900">{bot.conversation_count || 0}</div>
                    <div className="text-xs text-gray-500">Conversations</div>
                  </div>
                  <div className="text-center p-2 bg-gray-50 rounded-lg">
                    <div className="text-xs font-semibold text-gray-900">{formatDate(bot.last_trained_at) === '—' ? 'Never' : formatDate(bot.last_trained_at)}</div>
                    <div className="text-xs text-gray-500">Last Trained</div>
                  </div>
                </div>

                <div className="flex items-center justify-between pt-4 border-t">
                  <div className="flex items-center gap-2">
                    <Link
                      href={`/admin/playground?bot=${bot.id}`}
                      className="px-3 py-1.5 bg-primary-50 text-primary-700 rounded-lg hover:bg-primary-100 flex items-center gap-1 text-sm"
                    >
                      <Play size={14} />
                      Test
                    </Link>
                    <button
                      type="button"
                      onClick={() => { setEmbedBot(bot); setShowEmbedModal(true); setEmbedCopied(false) }}
                      className="px-3 py-1.5 bg-gray-100 text-gray-700 rounded-lg hover:bg-gray-200 flex items-center gap-1 text-sm"
                      title="Get embed code"
                    >
                      <Code size={14} />
                      Embed
                    </button>
                    <Link
                      href={`/admin/bots/${bot.id}/prompts`}
                      className="px-3 py-1.5 bg-gray-100 text-gray-700 rounded-lg hover:bg-gray-200 flex items-center gap-1 text-sm"
                    >
                      <Settings size={14} />
                      Prompts
                    </Link>
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => openKbModal(bot)}
                      className="p-1.5 text-gray-500 hover:text-gray-700 hover:bg-gray-100 rounded"
                      title="Link Knowledge Bases"
                    >
                      <Database size={16} />
                    </button>
                    <button
                      onClick={() => openEscalationModal(bot)}
                      className="p-1.5 text-purple-600 hover:text-purple-800 hover:bg-purple-50 rounded"
                      title="Escalation & Agents"
                    >
                      <Headphones size={16} />
                    </button>
                    {!bot.is_default_for_calls && (
                      <button
                        onClick={() => handleSetDefaultForCalls(bot)}
                        className="p-1.5 text-blue-600 hover:text-blue-800 hover:bg-blue-50 rounded"
                        title="Set as default for phone calls"
                      >
                        <Phone size={16} />
                      </button>
                    )}
                    <button
                      onClick={() => openEditModal(bot)}
                      className="p-1.5 text-gray-500 hover:text-gray-700 hover:bg-gray-100 rounded"
                      title="Edit"
                    >
                      <Edit2 size={16} />
                    </button>
                    <button
                      onClick={() => handleDelete(bot)}
                      className="p-1.5 text-red-600 hover:text-red-800 hover:bg-red-50 rounded"
                      title="Delete"
                    >
                      <Trash2 size={16} />
                    </button>
                  </div>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Create Bot Modal - Wizard */}
      <Modal
        isOpen={showCreateModal}
        onClose={() => {
          setShowCreateModal(false)
          resetForm()
        }}
        title={`Create Bot - Step ${wizardStep} of 3`}
        size="lg"
      >
        <div className="space-y-6">
          {/* Progress bar */}
          <div className="flex items-center gap-2">
            {[1, 2, 3].map((step) => (
              <div
                key={step}
                className={`flex-1 h-2 rounded-full ${step <= wizardStep ? 'bg-primary-600' : 'bg-gray-200'
                  }`}
              />
            ))}
          </div>

          {/* Step 1: Basic Info */}
          {wizardStep === 1 && (
            <div className="space-y-4">
              <h4 className="text-lg font-medium text-gray-900">Basic Information</h4>
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Bot Name *</label>
                <input
                  type="text"
                  value={formName}
                  onChange={(e) => setFormName(e.target.value)}
                  placeholder="e.g., Customer Support Bot"
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Description</label>
                <textarea
                  value={formDescription}
                  onChange={(e) => setFormDescription(e.target.value)}
                  placeholder="What is this bot for?"
                  rows={2}
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
                />
              </div>
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">Bot Nickname</label>
                  <input
                    type="text"
                    value={formNickname}
                    onChange={(e) => setFormNickname(e.target.value)}
                    placeholder="e.g., Alex"
                    className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
                  />
                  <p className="text-xs text-gray-500 mt-1">How the bot refers to itself</p>
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">Organization Name</label>
                  <input
                    type="text"
                    value={formOrganization}
                    onChange={(e) => setFormOrganization(e.target.value)}
                    placeholder="e.g., Acme Inc"
                    className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
                  />
                  <p className="text-xs text-gray-500 mt-1">Used in greetings and context</p>
                </div>
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Profile image URL (optional)</label>
                <input
                  type="url"
                  value={formAvatarUrl}
                  onChange={(e) => setFormAvatarUrl(e.target.value)}
                  placeholder="https://example.com/agent-avatar.jpg"
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
                />
                <p className="text-xs text-gray-500 mt-1">Shown in Playground and chat as the bot avatar</p>
              </div>
            </div>
          )}

          {/* Step 2: Personality & Model */}
          {wizardStep === 2 && (
            <div className="space-y-4">
              <h4 className="text-lg font-medium text-gray-900">Personality & Model</h4>

              <div>
                <label className="block text-sm font-medium text-gray-700 mb-2">Personality</label>
                <div className="grid grid-cols-2 gap-2">
                  {PERSONALITY_OPTIONS.map((option) => (
                    <button
                      key={option.value}
                      onClick={() => setFormPersonality(option.value)}
                      className={`p-3 text-left rounded-lg border-2 transition-colors ${formPersonality === option.value
                          ? 'border-primary-600 bg-primary-50'
                          : 'border-gray-200 hover:border-gray-300'
                        }`}
                    >
                      <div className="font-medium text-gray-900">{option.label}</div>
                      <div className="text-xs text-gray-500">{option.description}</div>
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <label className="block text-sm font-medium text-gray-700 mb-2">AI Model</label>
                <div className="grid grid-cols-2 gap-2">
                  {MODEL_OPTIONS.map((option) => (
                    <button
                      key={option.value}
                      onClick={() => setFormModel(option.value)}
                      className={`p-3 text-left rounded-lg border-2 transition-colors ${formModel === option.value
                          ? 'border-primary-600 bg-primary-50'
                          : 'border-gray-200 hover:border-gray-300'
                        }`}
                    >
                      <div className="font-medium text-gray-900">{option.label}</div>
                      <div className="text-xs text-gray-500">{option.description}</div>
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">
                  Temperature: {formTemperature}
                </label>
                <input
                  type="range"
                  min="0"
                  max="1"
                  step="0.1"
                  value={formTemperature}
                  onChange={(e) => setFormTemperature(parseFloat(e.target.value))}
                  className="w-full"
                />
                <div className="flex justify-between text-xs text-gray-500">
                  <span>More Focused (0)</span>
                  <span>More Creative (1)</span>
                </div>
              </div>
            </div>
          )}

          {/* Step 3: Knowledge Bases & Fallback */}
          {wizardStep === 3 && (
            <div className="space-y-4">
              <h4 className="text-lg font-medium text-gray-900">Knowledge & Fallback</h4>

              <div>
                <label className="block text-sm font-medium text-gray-700 mb-2">
                  Link Knowledge Bases
                </label>
                {knowledgeBases.length === 0 ? (
                  <div className="p-4 bg-gray-50 rounded-lg text-center text-gray-500">
                    No knowledge bases available.{' '}
                    <Link href="/admin/knowledge-bases" className="text-primary-600 hover:underline">
                      Create one first
                    </Link>
                  </div>
                ) : (
                  <div className="space-y-2 max-h-48 overflow-y-auto border rounded-lg p-2">
                    {knowledgeBases.map((kb) => (
                      <button
                        key={kb.id}
                        onClick={() => {
                          const newSet = new Set(selectedKbIds)
                          if (newSet.has(kb.id)) {
                            newSet.delete(kb.id)
                          } else {
                            newSet.add(kb.id)
                          }
                          setSelectedKbIds(newSet)
                        }}
                        className={`w-full flex items-center justify-between p-3 rounded-lg transition-colors ${selectedKbIds.has(kb.id)
                            ? 'bg-primary-50 border-2 border-primary-600'
                            : 'bg-gray-50 border-2 border-transparent hover:bg-gray-100'
                          }`}
                      >
                        <div className="flex items-center gap-3">
                          <Database size={18} className="text-gray-400" />
                          <div className="text-left">
                            <div className="font-medium text-gray-900">{kb.name}</div>
                            {kb.description && (
                              <div className="text-xs text-gray-500 truncate max-w-xs">{kb.description}</div>
                            )}
                          </div>
                        </div>
                        {selectedKbIds.has(kb.id) && (
                          <Check size={18} className="text-primary-600" />
                        )}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              <div>
                <label className="block text-sm font-medium text-gray-700 mb-2">Fallback Action</label>
                <div className="space-y-2">
                  {FALLBACK_OPTIONS.map((option) => (
                    <button
                      key={option.value}
                      onClick={() => setFormFallbackAction(option.value)}
                      className={`w-full p-3 text-left rounded-lg border-2 transition-colors ${formFallbackAction === option.value
                          ? 'border-primary-600 bg-primary-50'
                          : 'border-gray-200 hover:border-gray-300'
                        }`}
                    >
                      <div className="font-medium text-gray-900">{option.label}</div>
                      <div className="text-xs text-gray-500">{option.description}</div>
                    </button>
                  ))}
                </div>
              </div>

              {formFallbackAction === 'contact_support' && (
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    Fallback Contact (email or phone)
                  </label>
                  <input
                    type="text"
                    value={formFallbackContact}
                    onChange={(e) => setFormFallbackContact(e.target.value)}
                    placeholder="e.g., support@company.com"
                    className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
                  />
                </div>
              )}
            </div>
          )}

          {/* Navigation */}
          <div className="flex justify-between pt-4 border-t">
            {wizardStep > 1 ? (
              <button
                onClick={() => setWizardStep(wizardStep - 1)}
                className="px-4 py-2 text-gray-700 hover:bg-gray-100 rounded-lg"
              >
                Back
              </button>
            ) : (
              <button
                onClick={() => {
                  setShowCreateModal(false)
                  resetForm()
                }}
                className="px-4 py-2 text-gray-700 hover:bg-gray-100 rounded-lg"
              >
                Cancel
              </button>
            )}

            {wizardStep < 3 ? (
              <button
                onClick={() => setWizardStep(wizardStep + 1)}
                disabled={wizardStep === 1 && !formName.trim()}
                className="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50"
              >
                Next
              </button>
            ) : (
              <button
                onClick={handleCreate}
                disabled={submitting || !formName.trim()}
                className="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50 flex items-center gap-2"
              >
                {submitting && <Loader2 size={18} className="animate-spin" />}
                Create Bot
              </button>
            )}
          </div>
        </div>
      </Modal>

      {/* Edit Bot Modal */}
      <Modal
        isOpen={showEditModal}
        onClose={() => {
          setShowEditModal(false)
          setEditingBot(null)
          resetForm()
        }}
        title="Edit Bot"
        size="lg"
      >
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Bot Name *</label>
              <input
                type="text"
                value={formName}
                onChange={(e) => setFormName(e.target.value)}
                className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Nickname</label>
              <input
                type="text"
                value={formNickname}
                onChange={(e) => setFormNickname(e.target.value)}
                className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
              />
            </div>
          </div>
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Description</label>
            <textarea
              value={formDescription}
              onChange={(e) => setFormDescription(e.target.value)}
              rows={2}
              className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Organization</label>
            <input
              type="text"
              value={formOrganization}
              onChange={(e) => setFormOrganization(e.target.value)}
              className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Profile image URL</label>
            <input
              type="url"
              value={formAvatarUrl}
              onChange={(e) => setFormAvatarUrl(e.target.value)}
              placeholder="https://example.com/agent-avatar.jpg"
              className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
            />
            <p className="text-xs text-gray-500 mt-1">Shown in Playground and chat as the bot avatar</p>
          </div>
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Personality</label>
              <select
                value={formPersonality}
                onChange={(e) => setFormPersonality(e.target.value)}
                className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
              >
                {PERSONALITY_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>{opt.label}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Model</label>
              <select
                value={formModel}
                onChange={(e) => setFormModel(e.target.value)}
                className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
              >
                {MODEL_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>{opt.label}</option>
                ))}
              </select>
            </div>
          </div>
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              Temperature: {formTemperature}
            </label>
            <input
              type="range"
              min="0"
              max="1"
              step="0.1"
              value={formTemperature}
              onChange={(e) => setFormTemperature(parseFloat(e.target.value))}
              className="w-full"
            />
          </div>
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Fallback Action</label>
              <select
                value={formFallbackAction}
                onChange={(e) => setFormFallbackAction(e.target.value)}
                className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
              >
                {FALLBACK_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>{opt.label}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Fallback Contact</label>
              <input
                type="text"
                value={formFallbackContact}
                onChange={(e) => setFormFallbackContact(e.target.value)}
                placeholder="support@company.com"
                className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
              />
            </div>
          </div>

          <div className="flex justify-end gap-3 pt-4 border-t">
            <button
              onClick={() => {
                setShowEditModal(false)
                setEditingBot(null)
                resetForm()
              }}
              className="px-4 py-2 text-gray-700 hover:bg-gray-100 rounded-lg"
            >
              Cancel
            </button>
            <button
              onClick={handleUpdate}
              disabled={submitting || !formName.trim()}
              className="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50 flex items-center gap-2"
            >
              {submitting && <Loader2 size={18} className="animate-spin" />}
              Save Changes
            </button>
          </div>
        </div>
      </Modal>

      {/* Link Knowledge Bases Modal */}
      <Modal
        isOpen={showKbModal}
        onClose={() => {
          setShowKbModal(false)
          setEditingBot(null)
          setSelectedKbIds(new Set())
        }}
        title={`Link Knowledge Bases to "${editingBot?.name || ''}"`}
        size="md"
      >
        <div className="space-y-4">
          {knowledgeBases.length === 0 ? (
            <div className="p-4 bg-gray-50 rounded-lg text-center text-gray-500">
              No knowledge bases available.{' '}
              <Link href="/admin/knowledge-bases" className="text-primary-600 hover:underline">
                Create one first
              </Link>
            </div>
          ) : (
            <div className="space-y-2 max-h-64 overflow-y-auto">
              {knowledgeBases.map((kb) => (
                <button
                  key={kb.id}
                  onClick={() => {
                    const newSet = new Set(selectedKbIds)
                    if (newSet.has(kb.id)) {
                      newSet.delete(kb.id)
                    } else {
                      newSet.add(kb.id)
                    }
                    setSelectedKbIds(newSet)
                  }}
                  className={`w-full flex items-center justify-between p-3 rounded-lg transition-colors ${selectedKbIds.has(kb.id)
                      ? 'bg-primary-50 border-2 border-primary-600'
                      : 'bg-gray-50 border-2 border-transparent hover:bg-gray-100'
                    }`}
                >
                  <div className="flex items-center gap-3">
                    <Database size={18} className="text-gray-400" />
                    <span className="font-medium text-gray-900">{kb.name}</span>
                  </div>
                  {selectedKbIds.has(kb.id) && (
                    <Check size={18} className="text-primary-600" />
                  )}
                </button>
              ))}
            </div>
          )}

          <div className="flex justify-end gap-3 pt-4 border-t">
            <button
              onClick={() => setShowKbModal(false)}
              className="px-4 py-2 text-gray-700 hover:bg-gray-100 rounded-lg"
            >
              Cancel
            </button>
            <button
              onClick={handleLinkKnowledgeBases}
              disabled={submitting}
              className="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50 flex items-center gap-2"
            >
              {submitting && <Loader2 size={18} className="animate-spin" />}
              Update Links
            </button>
          </div>
        </div>
      </Modal>

      {/* Escalation Configuration Modal */}
      <Modal
        isOpen={showEscalationModal}
        onClose={() => {
          setShowEscalationModal(false)
          setEditingBot(null)
          setBotAgents([])
          setSelectedAgentIds(new Set())
          setPrimaryAgentId(null)
        }}
        title={`Escalation Settings - "${editingBot?.name || ''}"`}
        size="lg"
      >
        <div className="space-y-6">
          {/* Enable/Disable Escalation */}
          <div className="flex items-center justify-between p-4 bg-gray-50 rounded-lg">
            <div>
              <h4 className="font-medium text-gray-900">Enable Escalation</h4>
              <p className="text-sm text-gray-500">Allow conversations to be transferred to human agents</p>
            </div>
            <button
              onClick={() => setFormEscalationEnabled(!formEscalationEnabled)}
              className={`relative inline-flex h-6 w-11 items-center rounded-full transition-colors ${formEscalationEnabled ? 'bg-primary-600' : 'bg-gray-300'
                }`}
            >
              <span
                className={`inline-block h-4 w-4 transform rounded-full bg-white transition-transform ${formEscalationEnabled ? 'translate-x-6' : 'translate-x-1'
                  }`}
              />
            </button>
          </div>

          {formEscalationEnabled && (
            <>
              {/* Voice Escalation Phone */}
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">
                  <div className="flex items-center gap-2">
                    <PhoneForwarded size={16} />
                    Voice Escalation Phone Number
                  </div>
                </label>
                <input
                  type="tel"
                  value={formEscalationPhone}
                  onChange={(e) => setFormEscalationPhone(e.target.value)}
                  placeholder="+1234567890"
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
                />
                <p className="text-xs text-gray-500 mt-1">
                  Phone number to dial when escalating voice calls
                </p>
              </div>

              {/* Escalation Mode */}
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-2">Escalation Mode</label>
                <div className="grid grid-cols-2 gap-2">
                  {ESCALATION_MODE_OPTIONS.map((option) => (
                    <button
                      key={option.value}
                      onClick={() => setFormEscalationMode(option.value)}
                      className={`p-3 text-left rounded-lg border-2 transition-colors ${formEscalationMode === option.value
                          ? 'border-primary-600 bg-primary-50'
                          : 'border-gray-200 hover:border-gray-300'
                        }`}
                    >
                      <div className="font-medium text-gray-900">{option.label}</div>
                      <div className="text-xs text-gray-500">{option.description}</div>
                    </button>
                  ))}
                </div>
              </div>

              {/* Auto-escalate toggle */}
              <div className="flex items-center justify-between p-4 border rounded-lg">
                <div>
                  <h4 className="font-medium text-gray-900">Auto-escalate on Failure</h4>
                  <p className="text-sm text-gray-500">Automatically escalate when AI can't answer</p>
                </div>
                <button
                  onClick={() => setFormAutoEscalate(!formAutoEscalate)}
                  className={`relative inline-flex h-6 w-11 items-center rounded-full transition-colors ${formAutoEscalate ? 'bg-primary-600' : 'bg-gray-300'
                    }`}
                >
                  <span
                    className={`inline-block h-4 w-4 transform rounded-full bg-white transition-transform ${formAutoEscalate ? 'translate-x-6' : 'translate-x-1'
                      }`}
                  />
                </button>
              </div>

              {/* Timeout */}
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">
                  Escalation Timeout (seconds)
                </label>
                <input
                  type="number"
                  value={formEscalationTimeout}
                  onChange={(e) => setFormEscalationTimeout(parseInt(e.target.value) || 300)}
                  min={30}
                  max={3600}
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
                />
                <p className="text-xs text-gray-500 mt-1">
                  How long to wait for an agent before timing out
                </p>
              </div>

              {/* Agent Assignment */}
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-2">
                  <div className="flex items-center gap-2">
                    <Headphones size={16} />
                    Assigned Agents
                  </div>
                </label>
                <p className="text-xs text-gray-500 mb-2">
                  Link human agents for handover. With Broadcast mode, all linked agents are rung in parallel; the first to pick handles the call. Agent phone numbers are used for conference/transfer.
                </p>
                {allAgents.length === 0 ? (
                  <div className="p-4 bg-gray-50 rounded-lg text-center text-gray-500">
                    No agents available.{' '}
                    <Link href="/admin/agents" className="text-primary-600 hover:underline">
                      Create one first
                    </Link>
                  </div>
                ) : (
                  <div className="space-y-2 max-h-48 overflow-y-auto border rounded-lg p-2">
                    {allAgents.map((agent) => (
                      <div
                        key={agent.id}
                        className={`flex items-center justify-between p-3 rounded-lg transition-colors ${selectedAgentIds.has(agent.id)
                            ? 'bg-primary-50 border-2 border-primary-600'
                            : 'bg-gray-50 border-2 border-transparent hover:bg-gray-100'
                          }`}
                      >
                        <button
                          onClick={() => {
                            const newSet = new Set(selectedAgentIds)
                            if (newSet.has(agent.id)) {
                              newSet.delete(agent.id)
                              if (primaryAgentId === agent.id) {
                                setPrimaryAgentId(null)
                              }
                            } else {
                              newSet.add(agent.id)
                            }
                            setSelectedAgentIds(newSet)
                          }}
                          className="flex items-center gap-3 flex-1 text-left"
                        >
                          <div className="w-8 h-8 bg-gray-200 rounded-full flex items-center justify-center">
                            <span className="text-sm font-medium text-gray-600">
                              {agent.name.charAt(0).toUpperCase()}
                            </span>
                          </div>
                          <div>
                            <div className="font-medium text-gray-900">{agent.name}</div>
                            <div className="text-xs text-gray-500">{agent.email}</div>
                          </div>
                          {agent.is_available && (
                            <span className="px-2 py-0.5 bg-green-100 text-green-700 text-xs rounded-full">
                              Online
                            </span>
                          )}
                        </button>
                        {selectedAgentIds.has(agent.id) && (
                          <div className="flex items-center gap-2">
                            <button
                              onClick={() => setPrimaryAgentId(
                                primaryAgentId === agent.id ? null : agent.id
                              )}
                              className={`px-2 py-1 text-xs rounded transition-colors ${primaryAgentId === agent.id
                                  ? 'bg-blue-600 text-white'
                                  : 'bg-gray-200 text-gray-600 hover:bg-gray-300'
                                }`}
                            >
                              {primaryAgentId === agent.id ? 'Primary' : 'Set Primary'}
                            </button>
                            <Check size={18} className="text-primary-600" />
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </>
          )}

          <div className="flex justify-end gap-3 pt-4 border-t">
            <button
              onClick={() => setShowEscalationModal(false)}
              className="px-4 py-2 text-gray-700 hover:bg-gray-100 rounded-lg"
            >
              Cancel
            </button>
            <button
              onClick={handleUpdateEscalation}
              disabled={submitting}
              className="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50 flex items-center gap-2"
            >
              {submitting && <Loader2 size={18} className="animate-spin" />}
              Save Escalation Settings
            </button>
          </div>
        </div>
      </Modal>

      {/* Embed code modal - per bot */}
      <Modal
        isOpen={showEmbedModal}
        onClose={() => { setShowEmbedModal(false); setEmbedBot(null); setEmbedCopied(false) }}
        title={embedBot ? `Embed chatbot: ${embedBot.name}` : 'Embed chatbot'}
        size="lg"
      >
        {embedBot && (
          (() => {
            const embedUrl = typeof window !== 'undefined'
              ? buildDemoEmbedUrl(embedBot.id)
              : `${EMBED_BASE_URL}/embed?bot=${embedBot.id}`
            const snippet = `<div id="ai-voice-chat-root"></div>\n<script>\n(function() {\n  var iframe = document.createElement('iframe');\n  iframe.src = '${embedUrl}';\n  iframe.style.cssText = 'position:fixed;bottom:20px;right:20px;width:400px;height:600px;max-height:80vh;border:0;border-radius:12px;box-shadow:0 4px 24px rgba(0,0,0,0.15);z-index:999999;';\n  document.getElementById('ai-voice-chat-root').appendChild(iframe);\n})();\n</script>`

          return <div className="space-y-4">
            <p className="text-sm text-gray-600">
              Add this widget to your website so visitors can chat and start a voice call with this bot. Chat and call both use this bot&apos;s knowledge base.
            </p>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">1. Paste this before <code className="bg-gray-100 px-1 rounded">&lt;/body&gt;</code></label>
              <div className="relative">
                <pre className="p-4 bg-gray-900 text-gray-100 rounded-lg text-xs overflow-x-auto whitespace-pre-wrap break-all">
{snippet}
                </pre>
                <button
                  type="button"
                  onClick={() => {
                    navigator.clipboard.writeText(snippet).then(() => { setEmbedCopied(true); setTimeout(() => setEmbedCopied(false), 2000) })
                  }}
                  className="absolute top-2 right-2 px-3 py-1.5 bg-white/90 hover:bg-white text-gray-800 rounded-lg flex items-center gap-2 text-sm"
                >
                  {embedCopied ? <Check size={16} /> : <Copy size={16} />}
                  {embedCopied ? 'Copied' : 'Copy'}
                </button>
              </div>
            </div>
            <p className="text-xs text-gray-500">
              The snippet uses <code className="bg-gray-100 px-1 rounded">NEXT_PUBLIC_APP_URL</code> from your <strong>root .env</strong> (Next.js is configured to load it). It must be the <strong>frontend</strong> origin where this Next.js app is hosted (e.g. <code className="bg-gray-100 px-1 rounded">https://ava.demo.in</code>), <strong>not</strong> your FastAPI URL — if you point it at the API host, <code className="bg-gray-100 px-1 rounded">/embed</code> returns 404. Set <code className="bg-gray-100 px-1 rounded">NEXT_PUBLIC_APP_URL=https://your-frontend-domain</code>, rebuild/restart the frontend, then use <code className="bg-gray-100 px-1 rounded">&amp;ws=https://your-api-domain</code> below if chat needs to reach a separate API host.
            </p>
            <p className="text-xs text-amber-700 bg-amber-50 border border-amber-200 rounded p-2">
              <strong>Embed not getting responses?</strong> If the embed is on another domain (e.g. your site or ngrok) and chat connects but does not reply, the browser may be connecting to the wrong backend. Add your backend URL to the iframe: <code className="bg-amber-100 px-1 rounded">/embed?bot={embedBot?.id}&amp;ws=YOUR_BACKEND_URL</code> (e.g. <code className="bg-amber-100 px-1 rounded">&amp;ws=https://your-backend.ngrok-free.app</code>).
            </p>
            <div className="flex flex-wrap gap-2 pt-2">
              <button
                type="button"
                onClick={() => {
                  const html = `<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>AI Voice Chat</title>
</head>
<body>

    <!-- AI Voice Chat Container -->
    <div id="ai-voice-chat-root"></div>

    <!-- AI Voice Chat Embed Script -->
    <script>
    (function() {
      var iframe = document.createElement('iframe');
      iframe.src = ${JSON.stringify(embedUrl)};
      iframe.style.cssText = 'position:fixed;bottom:20px;right:20px;width:400px;height:600px;max-height:80vh;border:0;border-radius:12px;box-shadow:0 4px 24px rgba(0,0,0,0.15);z-index:999999;';
      document.getElementById('ai-voice-chat-root').appendChild(iframe);
    })();
    </script>

</body>
</html>`
                  const blob = new Blob([html], { type: 'text/html' })
                  const url = URL.createObjectURL(blob)
                  window.open(url, '_blank', 'noopener,noreferrer')
                  setTimeout(() => URL.revokeObjectURL(url), 60000)
                }}
                className="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 flex items-center gap-2 text-sm"
              >
                <Play size={16} />
                Open demo page
              </button>
              <button
                type="button"
                onClick={() => {
                  const embedUrl = buildDemoEmbedUrl(embedBot.id)
                  const html = `<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>AI Voice Chat</title>
</head>
<body>

    <!-- AI Voice Chat Container -->
    <div id="ai-voice-chat-root"></div>

    <!-- AI Voice Chat Embed Script -->
    <script>
    (function() {
      var iframe = document.createElement('iframe');
      iframe.src = ${JSON.stringify(embedUrl)};
      iframe.style.cssText = 'position:fixed;bottom:20px;right:20px;width:400px;height:600px;max-height:80vh;border:0;border-radius:12px;box-shadow:0 4px 24px rgba(0,0,0,0.15);z-index:999999;';
      document.getElementById('ai-voice-chat-root').appendChild(iframe);
    })();
    </script>

</body>
</html>`
                  const blob = new Blob([html], { type: 'text/html' })
                  const url = URL.createObjectURL(blob)
                  const a = document.createElement('a')
                  a.href = url
                  a.download = 'index.html'
                  a.click()
                  URL.revokeObjectURL(url)
                }}
                className="px-4 py-2 bg-gray-100 text-gray-800 rounded-lg hover:bg-gray-200 flex items-center gap-2 text-sm"
              >
                <Code size={16} />
                Download index.html
              </button>
            </div>
          </div>
          })()
        )}
      </Modal>
    </div>
  )
}
