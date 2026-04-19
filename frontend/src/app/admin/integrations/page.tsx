'use client'

import { useState, useEffect, useCallback } from 'react'
import {
  Plus, Trash2, Copy, RefreshCw, Webhook, ToggleLeft, ToggleRight,
  ChevronDown, ChevronUp, FlaskConical, CheckCircle, XCircle, Loader2,
  Info,
} from 'lucide-react'
import { getAdminHeaders } from '@/lib/api'

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

// ── Types ─────────────────────────────────────────────────────────────────────

interface Integration {
  id: string
  name: string
  description: string | null
  token: string
  field_mappings: Record<string, string>
  is_active: boolean
  last_received_at: string | null
  total_received: number
  created_at: string
}

interface ParseResult {
  parsed_fields: Record<string, string | null>
  missing_required: string[]
  would_succeed: boolean
}

// Canonical target fields the user can map to
const OUR_FIELDS = [
  'first_name', 'last_name', 'name', 'email', 'phone',
  'company', 'country', 'notes', 'page_url',
  'utm_source', 'utm_medium', 'utm_campaign',
]

// ── Helper: build the webhook URL ─────────────────────────────────────────────
function webhookUrl(token: string) {
  return `${API_URL}/api/webhooks/lead/${token}`
}

// ── Main component ────────────────────────────────────────────────────────────
export default function IntegrationsPage() {
  const [integrations, setIntegrations] = useState<Integration[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  // Create modal
  const [showCreate, setShowCreate] = useState(false)
  const [createName, setCreateName] = useState('')
  const [createDesc, setCreateDesc] = useState('')
  const [creating, setCreating] = useState(false)

  // Expanded cards (map id → true)
  const [expanded, setExpanded] = useState<Record<string, boolean>>({})

  // Copied token hint
  const [copiedId, setCopiedId] = useState<string | null>(null)

  const fetchIntegrations = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await fetch(`${API_URL}/api/admin/integrations`, {
        headers: getAdminHeaders(),
      })
      if (!res.ok) throw new Error(await res.text())
      setIntegrations(await res.json())
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Failed to load integrations')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { fetchIntegrations() }, [fetchIntegrations])

  // ── Create ──────────────────────────────────────────────────────────────────
  async function handleCreate(e: React.FormEvent) {
    e.preventDefault()
    if (!createName.trim()) return
    setCreating(true)
    try {
      const res = await fetch(`${API_URL}/api/admin/integrations`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...getAdminHeaders() },
        body: JSON.stringify({ name: createName.trim(), description: createDesc.trim() || null }),
      })
      if (!res.ok) throw new Error(await res.text())
      const created: Integration = await res.json()
      setIntegrations(prev => [created, ...prev])
      setExpanded(prev => ({ ...prev, [created.id]: true }))
      setShowCreate(false)
      setCreateName('')
      setCreateDesc('')
    } catch (e: unknown) {
      alert(e instanceof Error ? e.message : 'Create failed')
    } finally {
      setCreating(false)
    }
  }

  // ── Delete ──────────────────────────────────────────────────────────────────
  async function handleDelete(id: string, name: string) {
    if (!confirm(`Delete integration "${name}"? This cannot be undone.`)) return
    await fetch(`${API_URL}/api/admin/integrations/${id}`, {
      method: 'DELETE',
      headers: getAdminHeaders(),
    })
    setIntegrations(prev => prev.filter(i => i.id !== id))
  }

  // ── Toggle active ────────────────────────────────────────────────────────────
  async function handleToggle(integration: Integration) {
    const res = await fetch(`${API_URL}/api/admin/integrations/${integration.id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json', ...getAdminHeaders() },
      body: JSON.stringify({ is_active: !integration.is_active }),
    })
    if (res.ok) {
      const updated: Integration = await res.json()
      setIntegrations(prev => prev.map(i => i.id === updated.id ? updated : i))
    }
  }

  // ── Copy URL ─────────────────────────────────────────────────────────────────
  function copyUrl(integration: Integration) {
    navigator.clipboard.writeText(webhookUrl(integration.token))
    setCopiedId(integration.id)
    setTimeout(() => setCopiedId(null), 2000)
  }

  return (
    <div className="p-6 max-w-4xl mx-auto">
      {/* Header */}
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Integrations</h1>
          <p className="text-sm text-gray-500 mt-1">
            Create webhook URLs so external platforms (HubSpot, Typeform, Webflow, …) can send student inquiries directly into EduCall.
          </p>
        </div>
        <button
          onClick={() => setShowCreate(true)}
          className="flex items-center gap-2 px-4 py-2 bg-blue-600 text-white rounded-lg text-sm font-medium hover:bg-blue-700 transition"
        >
          <Plus className="w-4 h-4" /> New Webhook
        </button>
      </div>

      {/* How it works banner */}
      <div className="mb-6 p-4 bg-blue-50 border border-blue-200 rounded-lg flex gap-3 text-sm text-blue-800">
        <Info className="w-4 h-4 mt-0.5 flex-shrink-0" />
        <div>
          <strong>How it works:</strong> Each integration gives you a unique POST URL. Paste it into your form / CRM webhook settings.
          Required fields: <strong>name</strong> (or first + last name), <strong>email</strong>, <strong>phone</strong>.
          If your platform uses different field names, add custom mappings below — everything else is auto-detected.
        </div>
      </div>

      {/* Create modal */}
      {showCreate && (
        <div className="fixed inset-0 bg-black/40 flex items-center justify-center z-50">
          <div className="bg-white rounded-xl shadow-xl w-full max-w-md p-6">
            <h2 className="text-lg font-semibold mb-4">New Webhook Integration</h2>
            <form onSubmit={handleCreate} className="space-y-4">
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Name <span className="text-red-500">*</span></label>
                <input
                  value={createName}
                  onChange={e => setCreateName(e.target.value)}
                  placeholder="e.g. HubSpot Contact Form"
                  required
                  className="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Description (optional)</label>
                <input
                  value={createDesc}
                  onChange={e => setCreateDesc(e.target.value)}
                  placeholder="e.g. Website inquiry form"
                  className="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
              </div>
              <div className="flex gap-3 justify-end pt-2">
                <button type="button" onClick={() => setShowCreate(false)} className="px-4 py-2 text-sm text-gray-600 hover:text-gray-900">Cancel</button>
                <button
                  type="submit"
                  disabled={creating}
                  className="flex items-center gap-2 px-4 py-2 bg-blue-600 text-white rounded-lg text-sm font-medium hover:bg-blue-700 disabled:opacity-50"
                >
                  {creating && <Loader2 className="w-4 h-4 animate-spin" />}
                  Create
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* List */}
      {loading ? (
        <div className="flex items-center gap-2 text-gray-500 py-12 justify-center">
          <Loader2 className="w-5 h-5 animate-spin" /> Loading…
        </div>
      ) : error ? (
        <div className="text-red-600 py-8 text-center">{error}</div>
      ) : integrations.length === 0 ? (
        <div className="text-center py-16 text-gray-400">
          <Webhook className="w-10 h-10 mx-auto mb-3 opacity-40" />
          <p className="text-sm">No integrations yet. Click <strong>New Webhook</strong> to get started.</p>
        </div>
      ) : (
        <div className="space-y-4">
          {integrations.map(integration => (
            <IntegrationCard
              key={integration.id}
              integration={integration}
              isExpanded={!!expanded[integration.id]}
              onToggleExpand={() => setExpanded(prev => ({ ...prev, [integration.id]: !prev[integration.id] }))}
              onDelete={handleDelete}
              onToggleActive={handleToggle}
              onCopyUrl={copyUrl}
              copied={copiedId === integration.id}
              onUpdate={(updated) => setIntegrations(prev => prev.map(i => i.id === updated.id ? updated : i))}
            />
          ))}
        </div>
      )}
    </div>
  )
}

// ── Integration card ──────────────────────────────────────────────────────────

interface CardProps {
  integration: Integration
  isExpanded: boolean
  onToggleExpand: () => void
  onDelete: (id: string, name: string) => void
  onToggleActive: (i: Integration) => void
  onCopyUrl: (i: Integration) => void
  copied: boolean
  onUpdate: (updated: Integration) => void
}

function IntegrationCard({
  integration, isExpanded, onToggleExpand,
  onDelete, onToggleActive, onCopyUrl, copied, onUpdate,
}: CardProps) {
  const [saving, setSaving] = useState(false)
  const [mappings, setMappings] = useState<Record<string, string>>(integration.field_mappings || {})
  const [newTheirKey, setNewTheirKey] = useState('')
  const [newOurField, setNewOurField] = useState('email')

  // Test payload
  const [testPayload, setTestPayload] = useState('')
  const [testResult, setTestResult] = useState<ParseResult | null>(null)
  const [testing, setTesting] = useState(false)
  const [testError, setTestError] = useState<string | null>(null)

  // Regenerate token
  const [regen, setRegen] = useState(false)

  async function saveMappings() {
    setSaving(true)
    try {
      const res = await fetch(`${API_URL}/api/admin/integrations/${integration.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json', ...getAdminHeaders() },
        body: JSON.stringify({ field_mappings: mappings }),
      })
      if (!res.ok) throw new Error(await res.text())
      const updated: Integration = await res.json()
      onUpdate(updated)
    } catch (e: unknown) {
      alert(e instanceof Error ? e.message : 'Save failed')
    } finally {
      setSaving(false)
    }
  }

  function addMapping() {
    if (!newTheirKey.trim()) return
    setMappings(prev => ({ ...prev, [newTheirKey.trim()]: newOurField }))
    setNewTheirKey('')
  }

  function removeMapping(key: string) {
    setMappings(prev => {
      const copy = { ...prev }
      delete copy[key]
      return copy
    })
  }

  async function runTest() {
    setTesting(true)
    setTestResult(null)
    setTestError(null)
    try {
      const body = JSON.parse(testPayload)
      const res = await fetch(`${API_URL}/api/admin/integrations/${integration.id}/test-parse`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...getAdminHeaders() },
        body: JSON.stringify({ payload: body }),
      })
      if (!res.ok) throw new Error(await res.text())
      setTestResult(await res.json())
    } catch (e: unknown) {
      setTestError(e instanceof Error ? e.message : 'Test failed')
    } finally {
      setTesting(false)
    }
  }

  async function regenerateToken() {
    if (!confirm('Regenerate the webhook token? The old URL will stop working immediately.')) return
    setRegen(true)
    try {
      const res = await fetch(`${API_URL}/api/admin/integrations/${integration.id}/regenerate-token`, {
        method: 'POST',
        headers: getAdminHeaders(),
      })
      if (!res.ok) throw new Error(await res.text())
      const data = await res.json()
      onUpdate({ ...integration, token: data.token })
    } catch (e: unknown) {
      alert(e instanceof Error ? e.message : 'Regenerate failed')
    } finally {
      setRegen(false)
    }
  }

  const url = webhookUrl(integration.token)

  return (
    <div className="border border-gray-200 rounded-xl bg-white overflow-hidden shadow-sm">
      {/* Card header */}
      <div className="flex items-center gap-3 px-5 py-4">
        <Webhook className={`w-5 h-5 flex-shrink-0 ${integration.is_active ? 'text-blue-500' : 'text-gray-400'}`} />
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="font-semibold text-gray-900">{integration.name}</span>
            <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${integration.is_active ? 'bg-green-100 text-green-700' : 'bg-gray-100 text-gray-500'}`}>
              {integration.is_active ? 'Active' : 'Disabled'}
            </span>
          </div>
          {integration.description && (
            <p className="text-xs text-gray-500 mt-0.5 truncate">{integration.description}</p>
          )}
          <p className="text-xs text-gray-400 mt-0.5">
            {integration.total_received}{' '}
            {integration.total_received === 1 ? 'inquiry' : 'inquiries'} received
            {integration.last_received_at && ` · last ${new Date(integration.last_received_at).toLocaleDateString()}`}
          </p>
        </div>
        <div className="flex items-center gap-2 flex-shrink-0">
          <button
            onClick={() => onToggleActive(integration)}
            title={integration.is_active ? 'Disable' : 'Enable'}
            className="text-gray-400 hover:text-blue-500 transition"
          >
            {integration.is_active
              ? <ToggleRight className="w-6 h-6 text-blue-500" />
              : <ToggleLeft className="w-6 h-6" />}
          </button>
          <button onClick={() => onDelete(integration.id, integration.name)} className="text-gray-300 hover:text-red-500 transition">
            <Trash2 className="w-4 h-4" />
          </button>
          <button onClick={onToggleExpand} className="text-gray-400 hover:text-gray-700 transition">
            {isExpanded ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
          </button>
        </div>
      </div>

      {/* Expanded body */}
      {isExpanded && (
        <div className="border-t border-gray-100 px-5 py-5 space-y-6 bg-gray-50">

          {/* Webhook URL */}
          <div>
            <label className="block text-xs font-semibold text-gray-600 uppercase tracking-wide mb-2">Webhook URL</label>
            <div className="flex items-center gap-2">
              <code className="flex-1 bg-white border border-gray-200 rounded-lg px-3 py-2 text-xs text-gray-700 overflow-x-auto whitespace-nowrap block">
                {url}
              </code>
              <button
                onClick={() => onCopyUrl(integration)}
                className="flex items-center gap-1.5 px-3 py-2 bg-white border border-gray-200 rounded-lg text-xs font-medium text-gray-600 hover:bg-gray-100 transition flex-shrink-0"
              >
                {copied ? <CheckCircle className="w-3.5 h-3.5 text-green-500" /> : <Copy className="w-3.5 h-3.5" />}
                {copied ? 'Copied!' : 'Copy'}
              </button>
              <button
                onClick={regenerateToken}
                disabled={regen}
                title="Regenerate token (old URL stops working)"
                className="flex items-center gap-1.5 px-3 py-2 bg-white border border-gray-200 rounded-lg text-xs font-medium text-gray-600 hover:bg-gray-100 transition flex-shrink-0 disabled:opacity-50"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${regen ? 'animate-spin' : ''}`} />
                Rotate
              </button>
            </div>
            <p className="text-xs text-gray-400 mt-1">
              Method: <strong>POST</strong> · Accepts JSON or form-encoded · No authentication header needed
            </p>
          </div>

          {/* Field Mappings */}
          <div>
            <label className="block text-xs font-semibold text-gray-600 uppercase tracking-wide mb-1">Custom Field Mappings</label>
            <p className="text-xs text-gray-500 mb-3">
              Only needed when auto-detection fails. Map <em>their</em> field name → our field.
              Common names (fname, firstName, email_address, mobile, etc.) are detected automatically.
            </p>

            {/* Existing mappings */}
            {Object.entries(mappings).length > 0 && (
              <div className="mb-3 space-y-1.5">
                {Object.entries(mappings).map(([theirKey, ourField]) => (
                  <div key={theirKey} className="flex items-center gap-2 bg-white border border-gray-200 rounded-lg px-3 py-2">
                    <code className="flex-1 text-xs text-gray-700">{theirKey}</code>
                    <span className="text-gray-400 text-xs">→</span>
                    <code className="flex-1 text-xs text-blue-600">{ourField}</code>
                    <button onClick={() => removeMapping(theirKey)} className="text-gray-300 hover:text-red-500">
                      <XCircle className="w-3.5 h-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            )}

            {/* Add mapping row */}
            <div className="flex items-center gap-2">
              <input
                value={newTheirKey}
                onChange={e => setNewTheirKey(e.target.value)}
                placeholder="Their field name (e.g. Email Address)"
                className="flex-1 border border-gray-300 rounded-lg px-3 py-1.5 text-xs focus:outline-none focus:ring-2 focus:ring-blue-400"
              />
              <span className="text-gray-400 text-xs flex-shrink-0">→</span>
              <select
                value={newOurField}
                onChange={e => setNewOurField(e.target.value)}
                className="border border-gray-300 rounded-lg px-2 py-1.5 text-xs focus:outline-none focus:ring-2 focus:ring-blue-400"
              >
                {OUR_FIELDS.map(f => <option key={f} value={f}>{f}</option>)}
              </select>
              <button
                onClick={addMapping}
                disabled={!newTheirKey.trim()}
                className="px-3 py-1.5 bg-gray-100 hover:bg-gray-200 rounded-lg text-xs font-medium disabled:opacity-40 transition"
              >
                Add
              </button>
            </div>

            <button
              onClick={saveMappings}
              disabled={saving}
              className="mt-3 flex items-center gap-2 px-4 py-2 bg-blue-600 text-white rounded-lg text-xs font-medium hover:bg-blue-700 disabled:opacity-50 transition"
            >
              {saving && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
              Save Mappings
            </button>
          </div>

          {/* Test Payload */}
          <div>
            <label className="block text-xs font-semibold text-gray-600 uppercase tracking-wide mb-1">
              <FlaskConical className="w-3.5 h-3.5 inline mr-1" />
              Test Payload (dry-run)
            </label>
            <p className="text-xs text-gray-500 mb-2">
              Paste a sample JSON payload from your platform to preview how fields will be mapped — nothing is saved.
            </p>
            <textarea
              value={testPayload}
              onChange={e => setTestPayload(e.target.value)}
              rows={5}
              placeholder={'{\n  "fname": "Jane",\n  "lname": "Smith",\n  "email": "jane@example.com",\n  "mobile": "+1 555 0100"\n}'}
              className="w-full border border-gray-300 rounded-lg px-3 py-2 text-xs font-mono focus:outline-none focus:ring-2 focus:ring-blue-400 bg-white"
            />
            <button
              onClick={runTest}
              disabled={testing || !testPayload.trim()}
              className="mt-2 flex items-center gap-2 px-4 py-2 bg-gray-800 text-white rounded-lg text-xs font-medium hover:bg-gray-900 disabled:opacity-50 transition"
            >
              {testing && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
              Run Test
            </button>

            {testError && (
              <div className="mt-3 p-3 bg-red-50 border border-red-200 rounded-lg text-xs text-red-700">{testError}</div>
            )}

            {testResult && (
              <div className={`mt-3 p-3 rounded-lg border text-xs ${testResult.would_succeed ? 'bg-green-50 border-green-200' : 'bg-yellow-50 border-yellow-200'}`}>
                <div className="flex items-center gap-2 font-semibold mb-2">
                  {testResult.would_succeed
                    ? <><CheckCircle className="w-4 h-4 text-green-600" /> <span className="text-green-700">Would create student record successfully</span></>
                    : <><XCircle className="w-4 h-4 text-yellow-600" /> <span className="text-yellow-700">Missing required fields: {testResult.missing_required.join(', ')}</span></>
                  }
                </div>
                <table className="w-full">
                  <tbody>
                    {Object.entries(testResult.parsed_fields).map(([field, value]) => (
                      <tr key={field}>
                        <td className="pr-4 py-0.5 text-gray-500 font-mono">{field}</td>
                        <td className={`py-0.5 font-mono ${value ? 'text-gray-800' : 'text-gray-300 italic'}`}>
                          {value ?? '—'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

        </div>
      )}
    </div>
  )
}
