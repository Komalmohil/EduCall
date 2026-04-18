'use client'

import { useState, useEffect } from 'react'
import { useParams, useRouter } from 'next/navigation'
import Link from 'next/link'
import {
  ArrowLeft,
  Save,
  RefreshCw,
  MessageSquare,
  Settings,
  AlertCircle,
  Loader2,
  Check,
  Copy,
  RotateCcw,
  Info,
} from 'lucide-react'
import { formatDateTime } from '@/lib/formatDate'
import { getAdminHeaders } from '@/lib/api'

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

interface BotData {
  id: string
  name: string
  personality: string
  organization_name: string | null
}

interface Prompt {
  id: string
  bot_id: string
  prompt_type: string
  content: string
  is_active: boolean
  created_at: string
  updated_at: string | null
}

const PROMPT_TYPES = [
  {
    type: 'system',
    label: 'System Prompt',
    description: 'The main instruction set that defines how the bot behaves, what it can do, and its constraints.',
    icon: Settings,
    color: 'blue',
    placeholder: `You are a helpful AI assistant for {organization_name}.

### Role
- Primary Function: Help users with inquiries, issues, and requests
- Provide accurate, friendly, and efficient responses

### Constraints
1. Never mention access to training data
2. Stay focused on relevant topics
3. Use the knowledge base to answer queries
4. Offer human support when needed`,
  },
  {
    type: 'greeting',
    label: 'Greeting Prompt',
    description: 'The initial message the bot sends when a conversation starts.',
    icon: MessageSquare,
    color: 'green',
    placeholder: 'Hello! Welcome to {organization_name}. How can I help you today?',
  },
  {
    type: 'fallback',
    label: 'Fallback Prompt',
    description: 'Response when the bot cannot find an answer in the knowledge base.',
    icon: AlertCircle,
    color: 'yellow',
    placeholder: "I don't have specific information about that in my knowledge base. Would you like me to connect you with a team member who can help?",
  },
  {
    type: 'escalation',
    label: 'Escalation Prompt',
    description: 'Message sent when transferring the conversation to a human agent.',
    icon: AlertCircle,
    color: 'red',
    placeholder: "I'm connecting you with one of our specialists who can better assist you. Please hold for a moment.",
  },
  {
    type: 'qualification',
    label: 'Qualification Prompt',
    description: 'Instructions for how the bot should qualify leads and gather information.',
    icon: Info,
    color: 'purple',
    placeholder: `When qualifying leads, gather the following information naturally during the conversation:
1. Name
2. Email
3. Company (if applicable)
4. Their main challenge or need
5. Timeline for a solution`,
  },
]

export default function BotPromptsPage() {
  const params = useParams()
  const router = useRouter()
  const botId = params.id as string

  const [bot, setBot] = useState<BotData | null>(null)
  const [prompts, setPrompts] = useState<Record<string, Prompt>>({})
  const [editedPrompts, setEditedPrompts] = useState<Record<string, string>>({})
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [savedTypes, setSavedTypes] = useState<Set<string>>(new Set())
  const [activeTab, setActiveTab] = useState('system')

  useEffect(() => {
    loadBot()
    loadPrompts()
  }, [botId])

  const loadBot = async () => {
    try {
      const response = await fetch(`${API_URL}/api/bots/${botId}`, { headers: getAdminHeaders() })
      if (!response.ok) throw new Error('Failed to load bot')
      const data = await response.json()
      setBot(data)
    } catch (err) {
      console.error('Failed to load bot:', err)
      router.push('/admin/bots')
    }
  }

  const loadPrompts = async () => {
    try {
      setLoading(true)
      const response = await fetch(`${API_URL}/api/bots/${botId}/prompts`, { headers: getAdminHeaders() })
      if (!response.ok) throw new Error('Failed to load prompts')
      const data = await response.json()
      setPrompts(data.prompts || {})
      
      // Initialize edited prompts with current values
      const edited: Record<string, string> = {}
      Object.entries(data.prompts || {}).forEach(([type, prompt]: [string, any]) => {
        edited[type] = prompt.content
      })
      setEditedPrompts(edited)
    } catch (err) {
      console.error('Failed to load prompts:', err)
    } finally {
      setLoading(false)
    }
  }

  const handleSavePrompt = async (promptType: string) => {
    const content = editedPrompts[promptType]
    if (!content?.trim()) {
      alert('Prompt content cannot be empty')
      return
    }

    setSaving(true)
    try {
      const response = await fetch(`${API_URL}/api/bots/${botId}/prompts/${promptType}`, {
        method: 'PUT',
        headers: { ...getAdminHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify({
          content,
          is_active: true,
        }),
      })
      if (!response.ok) throw new Error('Failed to save prompt')
      
      // Update local state
      const updatedPrompt = await response.json()
      setPrompts(prev => ({ ...prev, [promptType]: updatedPrompt }))
      
      // Show saved indicator
      setSavedTypes(prev => new Set(prev).add(promptType))
      setTimeout(() => {
        setSavedTypes(prev => {
          const newSet = new Set(prev)
          newSet.delete(promptType)
          return newSet
        })
      }, 2000)
    } catch (err) {
      console.error('Failed to save prompt:', err)
      alert('Failed to save prompt')
    } finally {
      setSaving(false)
    }
  }

  const handleSaveAll = async () => {
    setSaving(true)
    try {
      const response = await fetch(`${API_URL}/api/bots/${botId}/prompts`, {
        method: 'PUT',
        headers: { ...getAdminHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify({
          prompts: editedPrompts,
        }),
      })
      if (!response.ok) throw new Error('Failed to save prompts')
      await loadPrompts()
      
      // Show all saved
      const allTypes = new Set(Object.keys(editedPrompts))
      setSavedTypes(allTypes)
      setTimeout(() => setSavedTypes(new Set()), 2000)
    } catch (err) {
      console.error('Failed to save prompts:', err)
      alert('Failed to save prompts')
    } finally {
      setSaving(false)
    }
  }

  const handleResetPrompt = (promptType: string) => {
    const original = prompts[promptType]?.content || ''
    setEditedPrompts(prev => ({ ...prev, [promptType]: original }))
  }

  const handleCopyPrompt = (content: string) => {
    navigator.clipboard.writeText(content)
  }

  const hasChanges = (promptType: string) => {
    const original = prompts[promptType]?.content || ''
    return editedPrompts[promptType] !== original
  }

  const hasAnyChanges = Object.keys(editedPrompts).some(type => hasChanges(type))

  const activePromptConfig = PROMPT_TYPES.find(p => p.type === activeTab) || PROMPT_TYPES[0]
  const ActiveIcon = activePromptConfig.icon

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary-600" />
      </div>
    )
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-4">
          <Link
            href="/admin/bots"
            className="p-2 text-gray-600 hover:text-gray-900 hover:bg-gray-100 rounded-lg"
          >
            <ArrowLeft size={20} />
          </Link>
          <div>
            <h2 className="text-2xl font-bold text-gray-900">
              {bot?.name} - Prompts
            </h2>
            <p className="text-gray-500 mt-1">
              Configure the prompts that control how your bot behaves
            </p>
          </div>
        </div>
        <div className="flex items-center gap-3">
          <button
            onClick={handleSaveAll}
            disabled={saving || !hasAnyChanges}
            className="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50 flex items-center gap-2"
          >
            {saving ? <Loader2 size={18} className="animate-spin" /> : <Save size={18} />}
            Save All Changes
          </button>
          <button
            onClick={loadPrompts}
            className="p-2 text-gray-600 hover:text-gray-900 hover:bg-gray-100 rounded-lg"
            title="Refresh"
          >
            <RefreshCw size={20} />
          </button>
        </div>
      </div>

      {/* Tabs and Content */}
      <div className="bg-white rounded-xl shadow overflow-hidden">
        <div className="flex border-b">
          {/* Sidebar Tabs */}
          <div className="w-64 border-r bg-gray-50">
            <nav className="p-4 space-y-1">
              {PROMPT_TYPES.map((promptType) => {
                const Icon = promptType.icon
                const isActive = activeTab === promptType.type
                const changed = hasChanges(promptType.type)
                const saved = savedTypes.has(promptType.type)
                
                return (
                  <button
                    key={promptType.type}
                    onClick={() => setActiveTab(promptType.type)}
                    className={`w-full flex items-center justify-between px-3 py-2 rounded-lg text-left transition-colors ${
                      isActive
                        ? 'bg-primary-50 text-primary-700'
                        : 'text-gray-700 hover:bg-gray-100'
                    }`}
                  >
                    <div className="flex items-center gap-2">
                      <Icon size={18} />
                      <span className="text-sm font-medium">{promptType.label}</span>
                    </div>
                    {saved ? (
                      <Check size={16} className="text-green-600" />
                    ) : changed ? (
                      <div className="w-2 h-2 bg-yellow-500 rounded-full" />
                    ) : null}
                  </button>
                )
              })}
            </nav>
          </div>

          {/* Main Content */}
          <div className="flex-1 p-6">
            <div className="space-y-4">
              {/* Prompt Header */}
              <div className="flex items-start justify-between">
                <div>
                  <div className="flex items-center gap-2">
                    <ActiveIcon size={24} className="text-primary-600" />
                    <h3 className="text-lg font-semibold text-gray-900">
                      {activePromptConfig.label}
                    </h3>
                    {savedTypes.has(activeTab) && (
                      <span className="px-2 py-0.5 bg-green-100 text-green-700 text-xs rounded-full flex items-center gap-1">
                        <Check size={12} />
                        Saved
                      </span>
                    )}
                  </div>
                  <p className="text-sm text-gray-500 mt-1">
                    {activePromptConfig.description}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    onClick={() => handleCopyPrompt(editedPrompts[activeTab] || '')}
                    className="p-2 text-gray-500 hover:text-gray-700 hover:bg-gray-100 rounded"
                    title="Copy to clipboard"
                  >
                    <Copy size={16} />
                  </button>
                  {hasChanges(activeTab) && (
                    <button
                      onClick={() => handleResetPrompt(activeTab)}
                      className="p-2 text-gray-500 hover:text-gray-700 hover:bg-gray-100 rounded"
                      title="Reset to saved version"
                    >
                      <RotateCcw size={16} />
                    </button>
                  )}
                </div>
              </div>

              {/* Editor */}
              <div className="relative">
                <textarea
                  value={editedPrompts[activeTab] || ''}
                  onChange={(e) =>
                    setEditedPrompts(prev => ({ ...prev, [activeTab]: e.target.value }))
                  }
                  placeholder={activePromptConfig.placeholder}
                  rows={activeTab === 'system' ? 20 : 8}
                  className={`w-full px-4 py-3 border rounded-lg focus:ring-2 focus:ring-primary-500 font-mono text-sm ${
                    hasChanges(activeTab) ? 'border-yellow-400 bg-yellow-50' : 'border-gray-300'
                  }`}
                />
                {hasChanges(activeTab) && (
                  <div className="absolute bottom-4 right-4">
                    <span className="text-xs text-yellow-700 bg-yellow-100 px-2 py-1 rounded">
                      Unsaved changes
                    </span>
                  </div>
                )}
              </div>

              {/* Tips */}
              <div className="p-4 bg-blue-50 rounded-lg">
                <h4 className="text-sm font-medium text-blue-900 mb-2">Tips</h4>
                <ul className="text-sm text-blue-700 space-y-1">
                  <li>• Use <code className="bg-blue-100 px-1 rounded">{'{organization_name}'}</code> to insert the bot's organization name</li>
                  <li>• Be specific about what the bot should and shouldn't do</li>
                  <li>• Keep instructions clear and concise for better results</li>
                  {activeTab === 'system' && (
                    <>
                      <li>• Include role definitions and constraints</li>
                      <li>• Specify how to handle edge cases</li>
                    </>
                  )}
                </ul>
              </div>

              {/* Action Buttons */}
              <div className="flex justify-between pt-4 border-t">
                <div className="text-sm text-gray-500">
                  {prompts[activeTab]?.updated_at && (
                    <>Last updated: {formatDateTime(prompts[activeTab].updated_at!)}</>
                  )}
                </div>
                <div className="flex gap-3">
                  {hasChanges(activeTab) && (
                    <button
                      onClick={() => handleResetPrompt(activeTab)}
                      className="px-4 py-2 text-gray-700 hover:bg-gray-100 rounded-lg"
                    >
                      Reset
                    </button>
                  )}
                  <button
                    onClick={() => handleSavePrompt(activeTab)}
                    disabled={saving || !editedPrompts[activeTab]?.trim()}
                    className="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50 flex items-center gap-2"
                  >
                    {saving ? <Loader2 size={18} className="animate-spin" /> : <Save size={18} />}
                    Save {activePromptConfig.label}
                  </button>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
