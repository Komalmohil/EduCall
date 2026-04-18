'use client'

import { useState, useEffect, useRef } from 'react'
import {
  Save,
  Key,
  Phone,
  Mail,
  Volume2,
  Loader2,
  MessageCircle,
  Calendar,
  BookOpen,
  Upload,
  CheckCircle2,
  X,
  ExternalLink,
  FileJson,
  Trash2,
} from 'lucide-react'
import { getDashboardBotId, setDashboardBotId } from '@/lib/dashboard-bot'
import { getAdminHeaders } from '@/lib/api'
import {
  openGoogleCalendarSetupGuide,
  documentPictureInPictureSupported,
} from '@/lib/googleCalendarSetupGuide'

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

interface BotItem {
  id: string
  name: string
  description?: string
}

interface SettingsKeys {
  openai_api_key?: string | null
  deepgram_api_key?: string | null
  elevenlabs_api_key?: string | null
  groq_api_key?: string | null
  smallest_ai_api_key?: string | null
  twilio_account_sid?: string | null
  twilio_auth_token?: string | null
  twilio_phone_number?: string | null
  manager_phone_number?: string | null
  manager_email?: string | null
  calendly_api_key?: string | null
  calendly_event_type_uri?: string | null
  smtp_host?: string | null
  smtp_port?: number
  smtp_user?: string | null
  smtp_password?: string | null
  from_email?: string | null
  elevenlabs_voice_id?: string | null
  tts_provider?: string | null
  smallest_ai_voice_id?: string | null
  voice_llm_provider?: string | null
  voice_groq_model?: string | null
  business_hours_start?: number
  business_hours_end?: number
  outbound_call_delay_seconds?: number
  outbound_max_retries?: number
  outbound_retry_interval_minutes?: number
  google_calendar_credentials_uploaded?: boolean
  google_calendar_upload_filename?: string | null
  google_calendar_id?: string | null
  google_calendar_env_credentials_file?: string | null
  google_calendar_env_calendar_id?: string | null
}

export default function SettingsPage() {
  const [saved, setSaved] = useState(false)
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [keys, setKeys] = useState<SettingsKeys | null>(null)
  const [authError, setAuthError] = useState<string | null>(null)
  const [bots, setBots] = useState<BotItem[]>([])
  const [dashboardBotId, setDashboardBotIdState] = useState<string>('')
  const formRef = useRef<HTMLFormElement>(null)
  const [googleCalendarId, setGoogleCalendarId] = useState('')
  const [gcMessage, setGcMessage] = useState<string | null>(null)
  const [gcUploading, setGcUploading] = useState(false)
  const [gcDeleting, setGcDeleting] = useState(false)
  const [gcOpening, setGcOpening] = useState(false)
  const [gcSavingCalendarId, setGcSavingCalendarId] = useState(false)
  const [gcGuideModalOpen, setGcGuideModalOpen] = useState(false)
  const [gcSelectedFileName, setGcSelectedFileName] = useState<string | null>(null)
  const gcFileInputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    setDashboardBotIdState(getDashboardBotId() || '')
  }, [])

  useEffect(() => {
    const loadBots = async () => {
      try {
        const res = await fetch(`${API_URL}/api/bots?limit=100`, { headers: getAdminHeaders() })
        if (res.ok) {
          const data = await res.json()
          setBots(data.items || [])
        }
      } catch (err) {
        console.error('Failed to load bots:', err)
      }
    }
    loadBots()
  }, [])

  useEffect(() => {
    const load = async () => {
      try {
        setAuthError(null)
        const res = await fetch(`${API_URL}/api/admin/settings-keys`, {
          headers: { ...getAdminHeaders() },
        })
        if (res.status === 401) {
          setAuthError('Sign in as admin to load API settings (X-Admin-Id). Open the admin login page first.')
          setKeys(null)
          return
        }
        if (res.ok) {
          const data = await res.json()
          setKeys(data)
          setGoogleCalendarId(data.google_calendar_id || '')
        }
      } catch (err) {
        console.error('Failed to load settings keys:', err)
      } finally {
        setLoading(false)
      }
    }
    load()
  }, [])

  const handleDashboardBotChange = (botId: string) => {
    const value = botId === '' ? null : botId
    setDashboardBotId(value)
    setDashboardBotIdState(botId)
  }

  const handleSave = async () => {
    if (!formRef.current) return
    setSaving(true)
    setSaveError(null)
    try {
      const formData = new FormData(formRef.current)
      const payload: Record<string, string | number> = {}
      formData.forEach((value, key) => {
        const str = typeof value === 'string' ? value.trim() : ''
        if (str && !str.includes('***')) {
          payload[key] = str
        }
      })

      const res = await fetch(`${API_URL}/api/admin/settings-keys`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json', ...getAdminHeaders() },
        body: JSON.stringify(payload),
      })

      if (!res.ok) {
        const err = await res.json().catch(() => ({}))
        throw new Error((err as { detail?: string }).detail || 'Save failed')
      }

      const reload = await fetch(`${API_URL}/api/admin/settings-keys`, { headers: getAdminHeaders() })
      if (reload.ok) {
        const data = await reload.json()
        setKeys(data)
        setGoogleCalendarId(data.google_calendar_id || '')
      }

      setSaved(true)
      setTimeout(() => setSaved(false), 3000)
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Failed to save settings'
      setSaveError(msg)
    } finally {
      setSaving(false)
    }
  }

  const place = (value: string | number | null | undefined, fallback: string) =>
    value !== undefined && value !== null && String(value).trim() !== '' ? String(value) : fallback

  const handleUploadGoogleCredentials = async () => {
    if (keys?.google_calendar_credentials_uploaded) {
      setGcMessage('Delete the current credentials file before uploading a new one.')
      return
    }
    const input = gcFileInputRef.current
    const file = input?.files?.[0]
    if (!file) {
      setGcMessage('Choose a JSON file first.')
      return
    }
    if (!file.name.toLowerCase().endsWith('.json')) {
      setGcMessage('Please select a .json file.')
      return
    }
    const headers = getAdminHeaders()
    if (!headers['X-Admin-Id']) {
      setGcMessage('Sign in as admin to upload.')
      return
    }
    setGcMessage(null)
    setGcUploading(true)
    try {
      const fd = new FormData()
      fd.append('file', file)
      const res = await fetch(`${API_URL}/api/admin/settings/google-calendar/credentials`, {
        method: 'POST',
        headers,
        body: fd,
      })
      const data = await res.json().catch(() => ({}))
      if (res.status === 401) {
        setGcMessage('Unauthorized — sign in as admin again.')
        return
      }
      if (res.status === 409) {
        setGcMessage(
          (data as { detail?: string }).detail ||
            'A file is already stored. Delete it first, then upload again.',
        )
        return
      }
      if (!res.ok) {
        setGcMessage((data as { detail?: string }).detail || 'Upload failed.')
        return
      }
      if (input) input.value = ''
      setGcSelectedFileName(null)
      const reload = await fetch(`${API_URL}/api/admin/settings-keys`, { headers: getAdminHeaders() })
      if (reload.ok) {
        const k = await reload.json()
        setKeys(k)
        setGoogleCalendarId(k.google_calendar_id || '')
      }
      setGcMessage('Credentials file uploaded. It overrides GOOGLE_CALENDAR_CREDENTIALS_FILE from .env on this server.')
    } catch {
      setGcMessage('Network error during upload.')
    } finally {
      setGcUploading(false)
    }
  }

  const handleOpenGoogleCredentials = async () => {
    const headers = getAdminHeaders()
    if (!headers['X-Admin-Id']) {
      setGcMessage('Sign in as admin to view credentials.')
      return
    }
    setGcMessage(null)
    setGcOpening(true)
    try {
      const res = await fetch(`${API_URL}/api/admin/settings/google-calendar/credentials`, { headers })
      if (res.status === 401) {
        setGcMessage('Unauthorized — sign in as admin again.')
        return
      }
      if (!res.ok) {
        const data = await res.json().catch(() => ({}))
        setGcMessage((data as { detail?: string }).detail || 'Could not open credentials file.')
        return
      }
      const blob = await res.blob()
      const url = URL.createObjectURL(blob)
      window.open(url, '_blank', 'noopener,noreferrer')
      window.setTimeout(() => URL.revokeObjectURL(url), 120_000)
    } catch {
      setGcMessage('Network error while opening file.')
    } finally {
      setGcOpening(false)
    }
  }

  const handleDeleteGoogleCredentials = async () => {
    if (
      !window.confirm(
        'Remove the uploaded JSON from the server and database? Booking will use GOOGLE_CALENDAR_CREDENTIALS_FILE from .env when set.',
      )
    ) {
      return
    }
    const headers = getAdminHeaders()
    if (!headers['X-Admin-Id']) {
      setGcMessage('Sign in as admin to delete credentials.')
      return
    }
    setGcMessage(null)
    setGcDeleting(true)
    try {
      const res = await fetch(`${API_URL}/api/admin/settings/google-calendar/credentials`, {
        method: 'DELETE',
        headers,
      })
      const data = await res.json().catch(() => ({}))
      if (res.status === 401) {
        setGcMessage('Unauthorized — sign in as admin again.')
        return
      }
      if (!res.ok) {
        setGcMessage((data as { detail?: string }).detail || 'Delete failed.')
        return
      }
      setGcSelectedFileName(null)
      const input = gcFileInputRef.current
      if (input) input.value = ''
      const reload = await fetch(`${API_URL}/api/admin/settings-keys`, { headers: getAdminHeaders() })
      if (reload.ok) {
        const k = await reload.json()
        setKeys(k)
        setGoogleCalendarId(k.google_calendar_id || '')
      }
      setGcMessage('Uploaded credentials removed. Using GOOGLE_CALENDAR_CREDENTIALS_FILE from .env when configured.')
    } catch {
      setGcMessage('Network error while deleting.')
    } finally {
      setGcDeleting(false)
    }
  }

  const handleSaveGoogleCalendarId = async () => {
    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
      ...getAdminHeaders(),
    }
    if (!headers['X-Admin-Id']) {
      setGcMessage('Sign in as admin to save.')
      return
    }
    setGcSavingCalendarId(true)
    setGcMessage(null)
    try {
      const res = await fetch(`${API_URL}/api/admin/settings/google-calendar`, {
        method: 'PUT',
        headers,
        body: JSON.stringify({ google_calendar_id: googleCalendarId.trim() }),
      })
      if (!res.ok) {
        const err = await res.json().catch(() => ({}))
        setGcMessage((err as { detail?: string }).detail || 'Save failed.')
        return
      }
      const reload = await fetch(`${API_URL}/api/admin/settings-keys`, { headers: getAdminHeaders() })
      if (reload.ok) {
        const k = await reload.json()
        setKeys(k)
        setGoogleCalendarId(k.google_calendar_id || '')
      }
      setGcMessage('Calendar ID saved to the database (overrides GOOGLE_CALENDAR_ID from .env when set).')
    } catch {
      setGcMessage('Network error while saving.')
    } finally {
      setGcSavingCalendarId(false)
    }
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center py-12">
        <Loader2 size={32} className="text-primary-600 animate-spin" />
      </div>
    )
  }

  const gcPipAvailable = documentPictureInPictureSupported()

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h2 className="text-2xl font-bold text-gray-900">Settings</h2>
        <button
          onClick={handleSave}
          disabled={saving}
          className="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 flex items-center gap-2 disabled:opacity-60"
        >
          {saving ? <Loader2 size={18} className="animate-spin" /> : <Save size={18} />}
          {saved ? 'Saved!' : saving ? 'Saving…' : 'Save Changes'}
        </button>
      </div>
      {authError && (
        <p className="text-sm text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-4 py-2">{authError}</p>
      )}

      {saveError && (
        <div className="bg-red-50 border border-red-200 text-red-700 rounded-lg px-4 py-3 text-sm">
          {saveError}
        </div>
      )}
      {saved && (
        <div className="bg-green-50 border border-green-200 text-green-700 rounded-lg px-4 py-3 text-sm">
          Settings saved and applied.
        </div>
      )}

      <p className="text-sm text-gray-500">
        Masked values (***) mean the key is already configured. Clear a field and enter a new value to update it.
        Leave fields blank to keep existing values.
      </p>

      {/* Dashboard chatbot — outside the form, managed by localStorage */}
      <div className="bg-white rounded-xl shadow p-6">
        <div className="flex items-center gap-2 mb-4">
          <MessageCircle className="text-gray-600" size={20} />
          <h3 className="text-lg font-semibold text-gray-900">Dashboard Chatbot</h3>
        </div>
        <p className="text-sm text-gray-500 mb-4">
          Choose which bot powers the floating chat on the home page and admin dashboard. You can embed any bot, not just one.
        </p>
        <div>
          <label className="block text-sm font-medium text-gray-700 mb-1">
            Bot for dashboard widget
          </label>
          <select
            value={dashboardBotId}
            onChange={(e) => handleDashboardBotChange(e.target.value)}
            className="w-full max-w-md px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
          >
            <option value="">— No bot (hide or use default) —</option>
            {bots.map((bot) => (
              <option key={bot.id} value={bot.id}>
                {bot.name}
              </option>
            ))}
          </select>
          <p className="text-xs text-gray-500 mt-1">
            Optional: set <code className="bg-gray-100 px-1 rounded">NEXT_PUBLIC_DASHBOARD_BOT_ID</code> in .env for a default before opening Settings.
          </p>
        </div>
      </div>

      {/* All credential fields — inside a <form> so FormData collects them */}
      <form ref={formRef} onSubmit={(e) => e.preventDefault()} className="space-y-6">

        {/* AI API Keys */}
        <div className="bg-white rounded-xl shadow p-6">
          <div className="flex items-center gap-2 mb-4">
            <Key className="text-gray-600" size={20} />
            <h3 className="text-lg font-semibold text-gray-900">AI API Keys</h3>
          </div>
          <div className="space-y-4">
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">OpenAI API Key</label>
              <input
                type="password"
                name="openai_api_key"
                placeholder={place(keys?.openai_api_key, 'sk-...')}
                defaultValue={keys?.openai_api_key ?? undefined}
                className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
              />
              <p className="text-xs text-gray-500 mt-1">Used for TTS (gpt-4o-mini-tts) and fallback LLM</p>
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Groq API Key <span className="text-green-600 font-normal">(active — voice LLM)</span></label>
              <input
                type="password"
                name="groq_api_key"
                placeholder={place(keys?.groq_api_key, 'gsk_...')}
                defaultValue={keys?.groq_api_key ?? undefined}
                className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
              />
              <p className="text-xs text-gray-500 mt-1">Powers voice calls via Llama ({keys?.voice_groq_model ?? 'llama-3.1-8b-instant'})</p>
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Deepgram API Key <span className="text-gray-400 font-normal">(browser voice STT)</span></label>
              <input
                type="password"
                name="deepgram_api_key"
                placeholder={place(keys?.deepgram_api_key, 'Enter Deepgram API key')}
                defaultValue={keys?.deepgram_api_key ?? undefined}
                className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
              />
              <p className="text-xs text-gray-500 mt-1">Used for browser voice calls only — Twilio Conversation Relay uses Google STT</p>
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Smallest.ai API Key <span className="text-green-600 font-normal">(active — TTS)</span></label>
              <input
                type="password"
                name="smallest_ai_api_key"
                placeholder={place(keys?.smallest_ai_api_key, 'sk_...')}
                defaultValue={keys?.smallest_ai_api_key ?? undefined}
                className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
              />
              <p className="text-xs text-gray-500 mt-1">Powers voice TTS (Lightning ~200ms latency)</p>
            </div>
          </div>
        </div>

        {/* Twilio */}
        <div className="bg-white rounded-xl shadow p-6">
          <div className="flex items-center gap-2 mb-4">
            <Phone className="text-gray-600" size={20} />
            <h3 className="text-lg font-semibold text-gray-900">Twilio Settings</h3>
          </div>
          <p className="text-xs text-gray-500 mb-4">
            Included in <strong>Save Changes</strong> (stored in the database and applied immediately). Masked values (***) are already set — leave blank to keep them; enter a new auth token only when rotating.
          </p>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Account SID</label>
              <input
                type="text"
                name="twilio_account_sid"
                placeholder={place(keys?.twilio_account_sid, 'AC...')}
                defaultValue={keys?.twilio_account_sid ?? undefined}
                className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Auth Token</label>
              <input
                type="password"
                name="twilio_auth_token"
                placeholder="Leave blank to keep current; enter new token to replace"
                defaultValue={keys?.twilio_auth_token ?? undefined}
                className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Phone Number</label>
              <input
                type="tel"
                name="twilio_phone_number"
                placeholder={place(keys?.twilio_phone_number, '+1234567890')}
                defaultValue={keys?.twilio_phone_number ?? undefined}
                className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Manager Phone (for escalation)</label>
              <input
                type="tel"
                name="manager_phone_number"
                placeholder={place(keys?.manager_phone_number, '+1234567890')}
                defaultValue={keys?.manager_phone_number ?? undefined}
                className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
              />
            </div>
          </div>
        </div>

        {/* Email */}
        <div className="bg-white rounded-xl shadow p-6">
          <div className="flex items-center gap-2 mb-4">
            <Mail className="text-gray-600" size={20} />
            <h3 className="text-lg font-semibold text-gray-900">Email Settings</h3>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">SMTP Host</label>
              <input
                type="text"
                name="smtp_host"
                placeholder={place(keys?.smtp_host, 'smtp.gmail.com')}
                defaultValue={keys?.smtp_host ?? undefined}
                className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">SMTP Port</label>
              <input
                type="number"
                name="smtp_port"
                placeholder={place(keys?.smtp_port, '587')}
                defaultValue={keys?.smtp_port ?? undefined}
                className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">SMTP Username</label>
              <input
                type="text"
                name="smtp_user"
                placeholder={place(keys?.smtp_user, 'your-email@gmail.com')}
                defaultValue={keys?.smtp_user ?? undefined}
                className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">SMTP Password</label>
              <input
                type="password"
                name="smtp_password"
                placeholder={place(keys?.smtp_password, 'Enter password')}
                defaultValue={keys?.smtp_password ?? undefined}
                className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">From Email</label>
              <input
                type="email"
                name="from_email"
                placeholder={place(keys?.from_email, 'noreply@yourcompany.com')}
                defaultValue={keys?.from_email ?? undefined}
                className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Manager Email (for call notes)</label>
              <input
                type="email"
                name="manager_email"
                placeholder={place(keys?.manager_email, 'manager@yourcompany.com')}
                defaultValue={keys?.manager_email ?? undefined}
                className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
              />
            </div>
          </div>
        </div>

        {/* Voice Settings */}
        <div className="bg-white rounded-xl shadow p-6">
          <div className="flex items-center gap-2 mb-1">
            <Volume2 className="text-gray-600" size={20} />
            <h3 className="text-lg font-semibold text-gray-900">Voice Settings</h3>
          </div>
          <p className="text-xs text-gray-500 mb-5">
            Provider and model configuration is managed via environment variables. Enter the API keys below for the services in use.
          </p>

          {/* Active configuration — read-only, from .env */}
          <div className="grid grid-cols-1 md:grid-cols-4 gap-3 p-4 bg-gray-50 rounded-lg">
            <div>
              <p className="text-xs text-gray-500 mb-1">Voice LLM</p>
              <span className="inline-block px-3 py-1 bg-blue-100 text-blue-800 text-sm font-medium rounded-full">
                {keys?.voice_llm_provider === 'groq' ? 'Groq' : 'OpenAI'}
              </span>
            </div>
            <div>
              <p className="text-xs text-gray-500 mb-1">Model</p>
              <span className="inline-block px-3 py-1 bg-blue-100 text-blue-800 text-sm font-medium rounded-full truncate max-w-full">
                {keys?.voice_groq_model ?? 'gpt-4o-mini'}
              </span>
            </div>
            <div>
              <p className="text-xs text-gray-500 mb-1">TTS</p>
              <span className="inline-block px-3 py-1 bg-purple-100 text-purple-800 text-sm font-medium rounded-full">
                {keys?.tts_provider === 'smallest' ? 'Smallest.ai' : keys?.tts_provider === 'elevenlabs' ? 'ElevenLabs' : 'OpenAI TTS'}
              </span>
            </div>
            <div>
              <p className="text-xs text-gray-500 mb-1">TTS Voice</p>
              <span className="inline-block px-3 py-1 bg-purple-100 text-purple-800 text-sm font-medium rounded-full">
                {keys?.smallest_ai_voice_id ?? keys?.elevenlabs_voice_id ?? 'nova'}
              </span>
            </div>
          </div>
          <p className="text-xs text-gray-400 mt-2">To change provider or model, update .env and restart the backend.</p>
        </div>

        {/* Outbound Calling */}
        <div className="bg-white rounded-xl shadow p-6">
          <h3 className="text-lg font-semibold text-gray-900 mb-4">Outbound Calling</h3>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Business Hours Start (UTC)</label>
              <input
                type="number"
                name="business_hours_start"
                min="0"
                max="23"
                defaultValue={keys?.business_hours_start ?? 9}
                className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Business Hours End (UTC)</label>
              <input
                type="number"
                name="business_hours_end"
                min="0"
                max="23"
                defaultValue={keys?.business_hours_end ?? 18}
                className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Call Delay (seconds)</label>
              <input
                type="number"
                name="outbound_call_delay_seconds"
                min="0"
                defaultValue={keys?.outbound_call_delay_seconds ?? 60}
                className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Max Retry Attempts</label>
              <input
                type="number"
                name="outbound_max_retries"
                min="1"
                defaultValue={keys?.outbound_max_retries ?? 3}
                className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Retry Interval (minutes)</label>
              <input
                type="number"
                name="outbound_retry_interval_minutes"
                min="1"
                defaultValue={keys?.outbound_retry_interval_minutes ?? 30}
                className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
              />
            </div>
          </div>
        </div>

      </form>

        {/* Google Calendar — booking integration */}
        <div
          id="google-calendar"
          className="rounded-2xl border border-slate-200/90 bg-white shadow-sm overflow-hidden ring-1 ring-slate-900/5 scroll-mt-24"
        >
          <div className="relative overflow-hidden bg-gradient-to-br from-emerald-100 via-green-50 to-teal-100 px-6 py-5 text-emerald-950">
            <div className="absolute -right-8 -top-8 h-32 w-32 rounded-full bg-emerald-200/40 blur-2xl" aria-hidden />
            <div className="relative flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
              <div className="flex items-start gap-3">
                <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-emerald-200/70 backdrop-blur">
                  <Calendar className="h-6 w-6 text-emerald-800" aria-hidden />
                </div>
                <div>
                  <h3 className="text-lg font-semibold tracking-tight text-emerald-950">Google Calendar</h3>
                  <p className="mt-1 max-w-xl text-sm text-emerald-900/85 leading-relaxed">
                    Connect a <strong className="font-medium text-emerald-950">service account</strong> so voice and chat can
                    create bookings. Database values override{' '}
                    <code className="rounded bg-emerald-200/80 px-1.5 py-0.5 text-xs font-mono text-emerald-900">
                      GOOGLE_CALENDAR_CREDENTIALS_FILE
                    </code>{' '}
                    and{' '}
                    <code className="rounded bg-emerald-200/80 px-1.5 py-0.5 text-xs font-mono text-emerald-900">
                      GOOGLE_CALENDAR_ID
                    </code>{' '}
                    on this server.
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() =>
                  openGoogleCalendarSetupGuide(() => setGcGuideModalOpen(true))
                }
                className="inline-flex shrink-0 items-center justify-center gap-2 rounded-xl bg-emerald-700 px-4 py-2.5 text-sm font-semibold text-white shadow-md transition hover:bg-emerald-800 focus:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500 focus-visible:ring-offset-2 focus-visible:ring-offset-emerald-100"
              >
                <BookOpen className="h-4 w-4" aria-hidden />
                {gcPipAvailable ? 'Open setup guide' : 'Open setup guide'}
                {gcPipAvailable ? (
                  <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide text-emerald-800">
                    PiP
                  </span>
                ) : null}
              </button>
            </div>
          </div>

          <div className="grid gap-5 p-6 sm:grid-cols-2 sm:gap-6">
            <div className="rounded-xl border border-slate-100 bg-slate-50/80 p-5">
              <div className="mb-3 flex items-center justify-between gap-2">
                <span className="text-sm font-semibold text-slate-800">Credentials JSON</span>
                {keys?.google_calendar_credentials_uploaded ? (
                  <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2.5 py-0.5 text-xs font-medium text-emerald-800">
                    <CheckCircle2 className="h-3.5 w-3.5" aria-hidden />
                    Uploaded
                  </span>
                ) : (
                  <span className="rounded-full bg-slate-200/80 px-2.5 py-0.5 text-xs font-medium text-slate-600">
                    Not uploaded
                  </span>
                )}
              </div>
              <p className="mb-4 text-xs leading-relaxed text-slate-600">
                <strong className="font-medium text-slate-800">One JSON file at a time.</strong> After a file is stored, remove
                it with <strong className="font-medium">Delete</strong> before uploading another. Upload overrides{' '}
                <code className="rounded bg-white px-1 font-mono text-[11px] text-slate-700 shadow-sm">
                  GOOGLE_CALENDAR_CREDENTIALS_FILE
                </code>{' '}
                from <code className="rounded bg-white px-1 font-mono text-[11px] text-slate-700 shadow-sm">.env</code> when
                present. Calendar ID is saved separately (right column).
              </p>
              {keys?.google_calendar_credentials_uploaded && keys?.google_calendar_upload_filename ? (
                <div className="mb-4 flex flex-col gap-2 rounded-lg border border-emerald-200 bg-white px-3 py-3 shadow-sm sm:flex-row sm:items-center sm:justify-between">
                  <div className="flex min-w-0 items-center gap-2">
                    <FileJson className="h-5 w-5 shrink-0 text-emerald-600" aria-hidden />
                    <div className="min-w-0">
                      <p className="text-xs font-medium text-slate-500">Uploaded file</p>
                      <p
                        className="truncate text-sm font-semibold text-slate-900"
                        title={keys.google_calendar_upload_filename}
                      >
                        {keys.google_calendar_upload_filename}
                      </p>
                    </div>
                  </div>
                  <div className="flex shrink-0 flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={handleOpenGoogleCredentials}
                      disabled={gcOpening}
                      className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-800 shadow-sm transition hover:bg-slate-50 disabled:opacity-50"
                    >
                      <ExternalLink className="h-3.5 w-3.5" aria-hidden />
                      {gcOpening ? 'Opening…' : 'Open / view'}
                    </button>
                    <button
                      type="button"
                      onClick={handleDeleteGoogleCredentials}
                      disabled={gcDeleting}
                      className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs font-semibold text-red-800 transition hover:bg-red-100 disabled:opacity-50"
                    >
                      <Trash2 className="h-3.5 w-3.5" aria-hidden />
                      {gcDeleting ? 'Removing…' : 'Delete'}
                    </button>
                  </div>
                </div>
              ) : null}
              {keys?.google_calendar_credentials_uploaded ? (
                <div className="rounded-lg border border-amber-200 bg-amber-50/80 px-3 py-3 text-xs text-amber-950">
                  Upload is disabled while a file is stored. Use <strong>Delete</strong> above to remove it, then you can
                  choose a new <code className="font-mono text-[11px]">.json</code> file.
                </div>
              ) : (
                <div className="flex flex-col gap-3 sm:flex-row sm:items-stretch">
                  <label
                    className={`flex min-h-[3.25rem] w-full min-w-0 cursor-pointer flex-col justify-center gap-1 rounded-lg border-2 border-dashed px-3 py-3 text-sm transition ${
                      gcSelectedFileName
                        ? 'border-emerald-400 bg-emerald-50/50 text-emerald-900'
                        : 'border-slate-300 bg-white text-slate-600 hover:border-emerald-400 hover:bg-emerald-50/30'
                    }`}
                  >
                    <div className="flex w-full min-w-0 items-center gap-2">
                      <Upload
                        className={`h-4 w-4 shrink-0 ${gcSelectedFileName ? 'text-emerald-600' : 'text-slate-400'}`}
                        aria-hidden
                      />
                      <span
                        className={`min-w-0 flex-1 truncate ${gcSelectedFileName ? 'font-medium' : ''}`}
                        title={gcSelectedFileName || undefined}
                      >
                        {gcSelectedFileName || 'Choose .json file'}
                      </span>
                    </div>
                    {gcSelectedFileName ? (
                      <span className="pl-6 text-xs text-emerald-800/80">Selected — click to change</span>
                    ) : null}
                    <input
                      ref={gcFileInputRef}
                      type="file"
                      accept=".json,application/json"
                      className="sr-only"
                      onChange={(e) => {
                        const f = e.target.files?.[0]
                        setGcSelectedFileName(f?.name ?? null)
                      }}
                    />
                  </label>
                  <button
                    type="button"
                    onClick={handleUploadGoogleCredentials}
                    disabled={gcUploading}
                    className="inline-flex items-center justify-center rounded-lg bg-emerald-600 px-4 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-emerald-700 disabled:opacity-50"
                  >
                    {gcUploading ? 'Uploading…' : 'Upload credentials'}
                  </button>
                </div>
              )}
              <p className="mt-3 text-xs text-slate-500">
                {!keys?.google_calendar_credentials_uploaded ? (
                  <>
                    No file uploaded — booking uses{' '}
                    <span className="font-mono text-[11px]">GOOGLE_CALENDAR_CREDENTIALS_FILE</span> from{' '}
                    <span className="font-mono text-[11px]">.env</span> (if set).
                  </>
                ) : (
                  <>Credentials file is stored on the server. Delete it to use .env again.</>
                )}
                {keys?.google_calendar_env_credentials_file ? (
                  <span className="mt-1 block break-all text-[11px] text-slate-400">
                    Env: {keys.google_calendar_env_credentials_file}
                  </span>
                ) : null}
              </p>
            </div>

            <div className="rounded-xl border border-slate-100 bg-slate-50/80 p-5">
              <div className="mb-3">
                <span className="text-sm font-semibold text-slate-800">Calendar ID</span>
                <p className="mt-1 text-xs font-medium text-slate-700">Saved separately — does not upload a file.</p>
                <p className="mt-1 text-xs leading-relaxed text-slate-600">
                  Usually the Google account email that owns the calendar, or{' '}
                  <code className="rounded bg-white px-1 font-mono text-[11px]">primary</code>. Click the button below to
                  persist it in the database.
                </p>
              </div>
              <input
                type="text"
                value={googleCalendarId}
                onChange={(e) => setGoogleCalendarId(e.target.value)}
                placeholder={place(keys?.google_calendar_env_calendar_id, 'team@company.com')}
                className="mb-3 w-full rounded-lg border border-slate-200 bg-white px-3 py-2.5 text-sm text-slate-900 shadow-sm placeholder:text-slate-400 focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
              />
              <button
                type="button"
                onClick={handleSaveGoogleCalendarId}
                disabled={gcSavingCalendarId}
                className="w-full rounded-lg bg-slate-900 px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-slate-800 disabled:opacity-50"
              >
                {gcSavingCalendarId ? 'Saving…' : 'Save calendar ID to database'}
              </button>
              <p className="mt-3 text-xs text-slate-500">
                Save empty to use <span className="font-mono text-[11px]">GOOGLE_CALENDAR_ID</span> from .env only.
              </p>
            </div>
          </div>

          {gcMessage ? (
            <div
              className={`mx-6 mb-6 rounded-lg border px-4 py-3 text-sm ${
                /fail|unauthorized|error|invalid/i.test(gcMessage)
                  ? 'border-red-200 bg-red-50 text-red-900'
                  : 'border-amber-200 bg-amber-50 text-amber-950'
              }`}
            >
              {gcMessage}
            </div>
          ) : null}
        </div>

        {/* Fallback modal when Document PiP is unavailable or user preference */}
        {gcGuideModalOpen ? (
          <div
            className="fixed inset-0 z-[100] flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-sm"
            role="dialog"
            aria-modal="true"
            aria-labelledby="gc-guide-title"
            onClick={(e) => e.target === e.currentTarget && setGcGuideModalOpen(false)}
          >
            <div
              className="relative max-h-[min(85vh,720px)] w-full max-w-lg overflow-hidden rounded-2xl bg-white shadow-2xl ring-1 ring-slate-900/10"
              onClick={(e) => e.stopPropagation()}
            >
              <div className="flex items-center justify-between border-b border-slate-100 bg-gradient-to-r from-emerald-600 to-teal-600 px-5 py-4 text-white">
                <h2 id="gc-guide-title" className="text-base font-semibold">
                  Google Calendar setup
                </h2>
                <button
                  type="button"
                  onClick={() => setGcGuideModalOpen(false)}
                  className="rounded-lg p-1.5 text-white/90 transition hover:bg-white/15"
                  aria-label="Close"
                >
                  <X className="h-5 w-5" />
                </button>
              </div>
              <div className="max-h-[calc(85vh-5rem)] overflow-y-auto px-5 py-4">
                <ol className="list-decimal space-y-3 pl-4 text-sm text-slate-700 marker:font-semibold marker:text-emerald-700">
                  <li>
                    <a
                      href="https://console.cloud.google.com/"
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 font-medium text-emerald-700 hover:underline"
                    >
                      Google Cloud Console
                      <ExternalLink className="h-3.5 w-3.5 opacity-70" />
                    </a>{' '}
                    — select or create a project.
                  </li>
                  <li>
                    Enable <strong>Google Calendar API</strong> (APIs &amp; Services → Library → search &quot;Google
                    Calendar API&quot; → Enable).
                  </li>
                  <li>
                    Create a <strong>service account</strong> (IAM &amp; Admin → Service Accounts). Access is via calendar
                    sharing.
                  </li>
                  <li>
                    Service account → <strong>Keys</strong> → Add key → <strong>JSON</strong>. Download and upload in
                    Settings.
                  </li>
                  <li>
                    <a
                      href="https://calendar.google.com/"
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 font-medium text-emerald-700 hover:underline"
                    >
                      Google Calendar
                      <ExternalLink className="h-3.5 w-3.5 opacity-70" />
                    </a>{' '}
                    — share the calendar with the JSON <code className="rounded bg-slate-100 px-1 text-xs">client_email</code>{' '}
                    as <strong>Make changes to events</strong>.
                  </li>
                  <li>
                    Enter <strong>Calendar ID</strong> (often owner email). Use <code className="rounded bg-slate-100 px-1 text-xs">primary</code> only for the service account calendar.
                  </li>
                  <li>
                    Or set <code className="rounded bg-slate-100 px-1 text-xs">GOOGLE_CALENDAR_CREDENTIALS_FILE</code> and{' '}
                    <code className="rounded bg-slate-100 px-1 text-xs">GOOGLE_CALENDAR_ID</code> in backend{' '}
                    <code className="rounded bg-slate-100 px-1 text-xs">.env</code>.
                  </li>
                </ol>
                <p className="mt-4 rounded-lg border border-emerald-100 bg-emerald-50/80 px-3 py-2 text-xs text-emerald-900">
                  In <strong>Chrome</strong> or <strong>Edge</strong>, use &quot;Open setup guide (floating)&quot; for a
                  Document Picture-in-Picture window you can keep on screen while working in Google tabs.
                </p>
              </div>
              <div className="border-t border-slate-100 bg-slate-50 px-5 py-3">
                <button
                  type="button"
                  onClick={() => setGcGuideModalOpen(false)}
                  className="w-full rounded-lg bg-slate-900 py-2.5 text-sm font-semibold text-white hover:bg-slate-800"
                >
                  Done
                </button>
              </div>
            </div>
          </div>
        ) : null}
    </div>
  )
}
