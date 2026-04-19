'use client'
import Link from 'next/link'
import { useEffect, useState } from 'react'
import { Copy, CheckCircle, AlertCircle, Plus,ListChecks,
  Trash2,RotateCcw,Database, Code2,List, Loader2,
} from 'lucide-react'
import {
  getWebhookIntegrations,
  createWebhookIntegration,
  deleteWebhookIntegration,
  regenerateWebhookIntegrationToken,
  type WebhookIntegration,
} from '@/lib/api'

interface SchemaField {
  name: string
  type: string
}

interface WebhookFormData {
  name: string
  webhookUrl: string
  schema: string
  customFields: Array<{
    sourceField: string
    targetField: string
  }>
}

const REQUIRED_TARGET_FIELDS = ['name', 'email', 'phone', 'country'] as const

const FIELD_ALIASES: Record<string, string[]> = {
  name: [
    'name',
    'full_name',
    'fullname',
    'fullName',
    'first_name',
    'firstname',
    'firstName',
    'last_name',
    'lastname',
    'lastName',
    'contact_name',
    'contactName',
  ],
  email: [
    'email',
    'email_address',
    'emailAddress',
    'mail',
    'contact_email',
    'contactEmail',
  ],
  phone: [
    'phone',
    'phone_number',
    'phoneNumber',
    'mobile',
    'mobile_number',
    'mobileNumber',
    'contact_number',
    'contactNumber',
    'whatsapp',
    'whatsapp_number',
    'whatsappNumber',
  ],
  company: [
    'company',
    'company_name',
    'companyName',
    'organization',
    'organisation',
    'business_name',
    'businessName',
  ],
  country: [
    'country',
    'country_name',
    'countryName',
    'location_country',
    'location.country',
  ],
}

const normalizeFieldKey = (value: string) =>
  value.replace(/[^a-zA-Z0-9]/g, '').toLowerCase()

const getCanonicalTargetField = (sourceField: string) => {
  const normalizedSource = normalizeFieldKey(sourceField)

  for (const [targetField, aliases] of Object.entries(FIELD_ALIASES)) {
    if (aliases.some(alias => normalizeFieldKey(alias) === normalizedSource)) {
      return targetField
    }
  }

  return sourceField
}

export default function WebhookIntegrationPage() {
  const [activeTab, setActiveTab] = useState<'list' | 'create'>('list')
  const [createSubTab, setCreateSubTab] = useState<'schema' | 'fields'>('schema')
  const [webhooks, setWebhooks] = useState<WebhookIntegration[]>([])
  const [loading, setLoading] = useState(true)
  const [creating, setCreating] = useState(false)
  const [copied, setCopied] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [formData, setFormData] = useState<WebhookFormData>({
    name: '',
    webhookUrl: '',
    schema: '',
    customFields: [],
  })
  const [parsedSchema, setParsedSchema] = useState<SchemaField[]>([])
  const [validationError, setValidationError] = useState<string | null>(null)
  const [savedConfig, setSavedConfig] = useState<WebhookIntegration | null>(null)

  useEffect(() => {
    loadWebhooks()
  }, [])

  // Add this new function to initialize default fields
  const initializeDefaultFields = () => {
    setFormData(prev => ({
      ...prev,
      customFields: [
        { sourceField: 'name', targetField: 'name' },
        { sourceField: 'email', targetField: 'email' },
        { sourceField: 'phone', targetField: 'phone' },
        { sourceField: 'country', targetField: 'country' },
      ],
    }))
  }

  const loadWebhooks = async () => {
    try {
      setLoading(true)
      setError(null)
      const data = await getWebhookIntegrations()
      setWebhooks(data)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load webhooks')
    } finally {
      setLoading(false)
    }
  }

  const handleInputChange = (
    e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>
  ) => {
    const { name, value } = e.target
    setFormData(prev => ({ ...prev, [name]: value }))
    setValidationError(null)
  }

  const handleSchemaChange = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
    const schema = e.target.value
    setFormData(prev => ({ ...prev, schema }))

    if (schema.trim()) {
      try {
        const parsed = JSON.parse(schema)
        setParsedSchema(parsed.fields || [])
      } catch {
        setParsedSchema([])
      }
    } else {
      setParsedSchema([])
    }

    setValidationError(null)
  }

  const generateFieldMappings = () => {
    if (createSubTab === 'schema' && parsedSchema.length > 0) {
      return parsedSchema.reduce((acc, field) => {
        acc[field.name] = getCanonicalTargetField(field.name)
        return acc
      }, {} as Record<string, string>)
    }

    return formData.customFields.reduce((acc, field) => {
      if (field.sourceField && field.targetField) {
        acc[field.sourceField] = field.targetField
      }
      return acc
    }, {} as Record<string, string>)
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setValidationError(null)
    setError(null)

    const name = formData.name.trim()
    if (!name) {
      setValidationError('Name is required')
      return
    }

    const fieldMappings = generateFieldMappings()
    if (Object.keys(fieldMappings).length === 0) {
      setValidationError('At least one field mapping is required')
      return
    }

    const missingReq = REQUIRED_TARGET_FIELDS.filter(
      field => !Object.values(fieldMappings).includes(field)
    )
    if (missingReq.length > 0) {
      setValidationError(
        `Missing required target fields: ${missingReq.join(', ')}. Backend needs name, email, phone, country.`
      )
      return
    }

    try {
      setCreating(true)

      const newWebhook = await createWebhookIntegration({
        name,
        description: formData.schema || undefined,
        field_mappings: fieldMappings,
      })

      setWebhooks(prev => [newWebhook, ...prev])
      setSavedConfig(newWebhook)
      setFormData({
        name: '',
        webhookUrl: '',
        schema: '',
        customFields: [],
      })
      setParsedSchema([])
      setActiveTab('list')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create webhook')
    } finally {
      setCreating(false)
    }
  }

  const addCustomField = () => {
    setFormData(prev => ({
      ...prev,
      customFields: [...prev.customFields, { sourceField: '', targetField: '' }],
    }))
  }

  const updateCustomField = (
    index: number,
    field: 'sourceField' | 'targetField',
    value: string
  ) => {
    setFormData(prev => ({
      ...prev,
      customFields: prev.customFields.map((item, i) =>
        i === index ? { ...item, [field]: value } : item
      ),
    }))
  }

  const removeCustomField = (index: number) => {
    setFormData(prev => ({
      ...prev,
      customFields: prev.customFields.filter((_, i) => i !== index),
    }))
  }

  const handleDeleteWebhook = async (id: string) => {
    if (!confirm('Are you sure?')) return

    try {
      setError(null)
      await deleteWebhookIntegration(id)
      setWebhooks(prev => prev.filter(w => w.id !== id))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete')
    }
  }

  const handleRegenerateToken = async (id: string) => {
  try {
    setError(null)
    const updated = await regenerateWebhookIntegrationToken(id)

    setWebhooks(prev =>
      prev.map(w => (w.id === id ? updated : w))
    )

    if (savedConfig?.id === id) {
      setSavedConfig(updated)
    }
  } catch (err) {
    setError(err instanceof Error ? err.message : 'Failed to regenerate token')
  }
}

  const getWebhookUrl = (token: string) =>
    `${process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'}/api/webhooks/lead/${token}`

  const copyToClipboard = (text: string, id: string) => {
    navigator.clipboard.writeText(text)
    setCopied(id)
    setTimeout(() => setCopied(null), 2000)
  }

  const generateWebhookCode = (integration: WebhookIntegration) => {
    const webhookUrl = getWebhookUrl(integration.token)

    return `// Auto-generated Webhook Integration Code
async function sendLeadToWebhook(leadData) {
  try {
    const response = await fetch('${webhookUrl}', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({
        event: 'lead.created',
        timestamp: new Date().toISOString(),
        data: leadData
      })
    })

    console.log('Webhook sent:', response.status)
  } catch (error) {
    console.error('Webhook failed:', error)
  }
}

// Example usage
sendLeadToWebhook({
  ${Object.keys(integration.field_mappings)
    .map(k => `${k}: 'example'`)
    .join(',\n  ')}
})`
  }

  const exampleSchema = `{
  "fields": [
    { "name": "fullName", "type": "string" },
    { "name": "emailAddress", "type": "email" },
    { "name": "contactNumber", "type": "tel" },
    { "name": "location", "type": "string" },
    { "name": "companyName", "type": "string" },
    { "name": "budget", "type": "number" }
  ]
}`

  return (
    <div className="space-y-6 ">
        <nav className="flex gap-2 border-b border-gray-200 pb-2" aria-label="Students section">
                <Link
                  href="/admin/students"
                  className="inline-flex items-center gap-2 px-4 py-2 rounded-t-lg text-sm font-medium text-gray-600 hover:text-gray-900 hover:bg-gray-50"
                >
                  <List size={16} />
                  All students
                </Link>
                <Link href="/admin/students/webhook-integration"
                 className="inline-flex items-center gap-2 px-4 py-2 rounded-t-lg text-sm font-medium bg-white border border-b-0 border-gray-200 text-primary-600 -mb-0.5"
                >
                <Plus size={16} />
                       Webhook integrations
                </Link>
                 <Link  href="/admin/students/qualifying-criteria"
                          className="inline-flex items-center gap-2 px-4 py-2 rounded-t-lg text-sm font-medium text-gray-600 hover:text-gray-900 hover:bg-gray-50"
                 >
                  <ListChecks size={16} />
                    Qualifying criteria
                </Link>       
                              
              </nav>
      <div>
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
            <h1 className="text-2xl font-bold tracking-tight text-gray-900">
          Webhook Integrations
        </h1>
        <p className="text-gray-600 mt-2">
          Create webhook URLs for inquiry forms or your SIS/CRM. Student records auto-save with custom fields.
        </p>
    </div>
        
      </div>

      {error && (
        <div className="bg-red-50 border border-red-200 rounded-lg p-4 flex items-start gap-3">
          <AlertCircle className="w-5 h-5 text-red-600 mt-0.5 flex-shrink-0" />
          <p className="text-sm text-red-800">{error}</p>
        </div>
      )}

      <div className="border-b border-gray-200">
        <div className="flex gap-8 -mb-px">
          <button
            onClick={() => setActiveTab('list')}
            className={`px-1 py-4 font-semibold text-sm border-b-2 transition-colors ${
              activeTab === 'list'
                ? 'border-blue-500 text-blue-600'
                : 'border-transparent hover:text-gray-700 text-gray-500'
            }`}
          >
            My Webhooks ({webhooks.length})
          </button>
          <button
            onClick={() => {
              setActiveTab('create')
              setCreateSubTab('schema')
              setValidationError(null)
            }}
            className={`px-1 py-4 font-semibold text-sm border-b-2 transition-colors flex items-center gap-2 ${
              activeTab === 'create'
                ? 'border-blue-500 text-blue-600'
                : 'border-transparent hover:text-gray-700 text-gray-500'
            }`}
          >
            <Plus className="w-4 h-4" />
            Create New
          </button>
        </div>
      </div>

      {activeTab === 'list' && (
        <div>
          {loading ? (
            <div className="flex items-center justify-center py-20">
              <Loader2 className="w-8 h-8 animate-spin text-blue-500" />
            </div>
          ) : webhooks.length === 0 ? (
            <div className="text-center py-20 border-2 border-dashed border-gray-300 rounded-2xl bg-gradient-to-b from-gray-50">
              <Database className="w-16 h-16 text-gray-400 mx-auto mb-4" />
              <h3 className="text-xl font-semibold text-gray-900 mb-2">No Webhooks Yet</h3>
              <p className="text-gray-600 mb-6 max-w-md mx-auto">
                Create your first webhook to capture inquiries from your website, events CRM, or custom integrations.
              </p>
              <button
                onClick={() => setActiveTab('create')}
                className="px-6 py-2.5 bg-blue-600 text-white rounded-xl hover:bg-blue-700 font-medium transition-colors flex items-center gap-2 mx-auto"
              >
                <Plus className="w-4 h-4" />
                Create Webhook
              </button>
            </div>
          ) : (
            <div className="grid gap-6">
              {webhooks.map(webhook => (
                <div
                  key={webhook.id}
                  className="group border border-gray-200 hover:border-gray-300 rounded-2xl shadow-sm hover:shadow-md p-6 transition-all bg-white"
                >
                  <div className="flex items-start justify-between mb-4">
                    <div className="min-w-0 flex-1">
                      <h3 className="text-xl font-bold text-gray-900 truncate">{webhook.name}</h3>
                      {/* {webhook.description && (
                        <p className="text-sm text-gray-600 mt-1 line-clamp-2">
                          {webhook.description}
                        </p>
                      )} */}
                    </div>

                    <div className="flex gap-1 ml-4 flex-shrink-0">
                      <button
                        onClick={() => handleRegenerateToken(webhook.id)}
                        className="p-2 text-yellow-600 hover:bg-yellow-50 rounded-xl transition-all group-hover:scale-105"
                        title="Regenerate Token"
                      >
                        <RotateCcw className="w-4 h-4" />
                      </button>
                      <button
                        onClick={() => handleDeleteWebhook(webhook.id)}
                        className="p-2 text-red-600 hover:bg-red-50 rounded-xl transition-all group-hover:scale-105"
                        title="Delete"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  </div>

                  <div className="mb-6">
                    <label className="block text-sm font-medium text-gray-700 mb-2">
                      Webhook URL
                    </label>
                    <div className="flex bg-gray-50 rounded-xl p-3 border-2 border-dashed border-gray-200 group-hover:border-gray-300">
                      <input
                        readOnly
                        value={getWebhookUrl(webhook.token)}
                        className="flex-1 bg-transparent border-none p-0 text-sm font-mono focus:outline-none font-medium pr-2"
                        onFocus={e => e.target.select()}
                      />
                      <button
                        onClick={() => copyToClipboard(getWebhookUrl(webhook.token), webhook.id)}
                        className="px-3 py-1.5 bg-blue-600 hover:bg-blue-700 text-white text-xs font-medium rounded-lg flex items-center gap-1.5 transition-colors whitespace-nowrap flex-shrink-0 ml-1"
                      >
                        {copied === webhook.id ? (
                          <>
                            <CheckCircle className="w-3.5 h-3.5" />
                            Copied!
                          </>
                        ) : (
                          <>
                            <Copy className="w-3.5 h-3.5" />
                            Copy URL
                          </>
                        )}
                      </button>
                    </div>
                  </div>

                  <div className="grid grid-cols-2 gap-6 pt-4 border-t border-gray-100">
                    <div className="text-center">
                      <p className="text-2xl font-bold text-emerald-600">{webhook.total_received}</p>
                      <p className="text-xs text-gray-500 uppercase tracking-wide">Inquiries received</p>
                    </div>
                    <div className="text-center">
                      <p className="text-sm font-medium text-gray-900">
                        {webhook.last_received_at
                          ? new Date(webhook.last_received_at).toLocaleString()
                          : 'Never'}
                      </p>
                      <p className="text-xs text-gray-500 uppercase tracking-wide">Last Received</p>
                    </div>
                  </div>

                  {Object.keys(webhook.field_mappings || {}).length > 0 && (
                    <div className="mt-6 pt-4 border-t border-gray-100">
                      <div className="flex items-center gap-2 mb-2">
                        <Code2 className="w-4 h-4 text-gray-500" />
                        <span className="text-sm font-medium text-gray-700">
                          Field Mappings ({Object.keys(webhook.field_mappings).length})
                        </span>
                      </div>

                      <div className="grid grid-cols-2 gap-2 text-xs">
                        {Object.entries(webhook.field_mappings).map(([source, target]) => (
                          <div
                            key={source}
                            className="bg-gradient-to-r from-blue-50 to-indigo-50 px-2 py-1.5 rounded text-gray-800"
                          >
                            <span className="font-mono">{source}</span>
                            <span className="text-gray-500 mx-1">→</span>
                            <span className="font-semibold">{target}</span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {activeTab === 'create' && (
        <div className="space-y-8">
          <div className="border-b border-gray-200">
            <div className="flex gap-1 -mb-px">
              <button
                onClick={() => setCreateSubTab('schema')}
                className={`px-4 py-3 rounded-t-lg font-medium text-sm border-b-2 transition-colors flex items-center gap-2 ${
                  createSubTab === 'schema'
                    ? 'border-blue-500 text-blue-700 bg-blue-50 shadow-sm'
                    : 'border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-200'
                }`}
              >
                <Database className="w-4 h-4" />
                Schema Based
              </button>

              <button
                // Updated onClick to initialize default fields
                onClick={() => {
                  setCreateSubTab('fields')
                  initializeDefaultFields()
                  setValidationError(null)
                }}
                className={`px-4 py-3 rounded-t-lg font-medium text-sm border-b-2 transition-colors flex items-center gap-2 ${
                  createSubTab === 'fields'
                    ? 'border-blue-500 text-blue-700 bg-blue-50 shadow-sm'
                    : 'border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-200'
                }`}
              >
                <Code2 className="w-4 h-4" />
                Field Mapping
              </button>
            </div>
          </div>

          <form onSubmit={handleSubmit} className="space-y-6">
            <div>
              <label className="block text-sm font-semibold text-gray-900 mb-2">
                Integration Name <span className="text-red-500">*</span>
              </label>
              <input
                name="name"
                value={formData.name}
                onChange={handleInputChange}
                className="w-full px-4 py-3 border border-gray-300 rounded-xl focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
                placeholder="e.g., Open House RSVP, Slate inquiry form"
                required
              />
            </div>

            {createSubTab === 'schema' ? (
              <div>
                <label className="block text-sm font-semibold text-gray-900 mb-2">
                  Data Schema JSON <span className="text-red-500">*</span>
                </label>
                <textarea
                  name="schema"
                  rows={8}
                  value={formData.schema}
                  onChange={handleSchemaChange}
                  placeholder={exampleSchema}
                  className="w-full px-4 py-3 border border-gray-300 rounded-xl focus:ring-2 focus:ring-blue-500 focus:border-blue-500 font-mono text-sm resize-vertical"
                />

                {parsedSchema.length > 0 && (
                  <div className="mt-4 p-4 bg-emerald-50 border border-emerald-200 rounded-xl">
                    <div className="flex items-center gap-2 mb-3">
                      <CheckCircle className="w-5 h-5 text-emerald-600" />
                      <p className="font-medium text-emerald-800">
                        Parsed {parsedSchema.length} field{parsedSchema.length !== 1 ? 's' : ''}
                      </p>
                    </div>

                    <div className="flex flex-wrap gap-2">
                      {parsedSchema.map(field => (
                        <span
                          key={field.name}
                          className="px-3 py-1 bg-emerald-100 text-emerald-800 text-xs font-mono rounded-full"
                        >
                          {field.name}
                        </span>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            ) : (
              <div>
                <div className="flex items-center justify-between mb-4">
                  <label className="block text-sm font-semibold text-gray-900">
                    Custom Field Mappings
                  </label>
                  <button
                    type="button"
                    onClick={addCustomField}
                    className="flex items-center gap-2 px-4 py-2 bg-emerald-600 hover:bg-emerald-700 text-white text-sm font-medium rounded-xl transition-colors"
                  >
                    <Plus className="w-4 h-4" />
                    Add Mapping
                  </button>
                </div>

                <div className="space-y-3">
                  {formData.customFields.map((field, index) => (
                    <div
                      key={index}
                      className="flex items-end gap-3 p-4 bg-gray-50 rounded-xl border hover:border-gray-200 transition-colors"
                    >
                      <div className="flex-1">
                        <label className="block text-xs font-medium text-gray-700 mb-1.5">
                          Source Field
                        </label>
                        <input
                          type="text"
                          value={field.sourceField}
                          onChange={e =>
                            updateCustomField(index, 'sourceField', e.target.value)
                          }
                          placeholder="yourFieldName"
                          className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 text-sm"
                        />
                      </div>

                      <span className="text-gray-400 font-mono text-sm self-center px-2">→</span>

                      <div className="flex-1">
                        <label className="block text-xs font-medium text-gray-700 mb-1.5">
                          Target Field
                        </label>
                        <input
                          type="text"
                          value={field.targetField}
                          onChange={e =>
                            updateCustomField(index, 'targetField', e.target.value)
                          }
                          placeholder="targetFieldName"
                          className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 text-sm"
                        />
                      </div>

                      <button
                        type="button"
                        onClick={() => removeCustomField(index)}
                        className="p-2.5 text-red-500 hover:bg-red-50 rounded-xl transition-colors self-start -m-1"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  ))}

                  {formData.customFields.length === 0 && (
                    <div className="text-center py-12 border-2 border-dashed border-gray-200 rounded-xl bg-gray-50">
                      <Code2 className="w-12 h-12 text-gray-400 mx-auto mb-4" />
                      <p className="text-gray-600 font-medium mb-1">No mappings added</p>
                      <p className="text-sm text-gray-500">
                        Click Add Mapping to create source → target field pairs
                      </p>
                    </div>
                  )}
                </div>
              </div>
            )}

            {validationError && (
              <div className="bg-red-50 border border-red-200 rounded-xl p-4 flex items-start gap-3">
                <AlertCircle className="w-5 h-5 text-red-600 mt-0.5 flex-shrink-0" />
                <p className="text-sm text-red-800">{validationError}</p>
              </div>
            )}

            <div className="flex gap-3 pt-2">
              <button
                type="submit"
                disabled={creating}
                className="flex-1 px-6 py-3 bg-blue-600 hover:bg-blue-700 disabled:bg-blue-400 text-white font-semibold rounded-xl transition-all flex items-center justify-center gap-2"
              >
                {creating ? (
                  <>
                    <Loader2 className="w-5 h-5 animate-spin" />
                    Creating...
                  </>
                ) : (
                  'Create Webhook'
                )}
              </button>

              <button
                type="button"
                onClick={() => setActiveTab('list')}
                className="px-6 py-3 border border-gray-300 hover:bg-gray-50 text-gray-700 font-semibold rounded-xl transition-colors"
              >
                Cancel
              </button>
            </div>
          </form>
        </div>
      )}

      {savedConfig && (
        <div className="border border-gray-200 bg-gradient-to-r from-emerald-50 rounded-2xl shadow-sm overflow-hidden">
          <div className="bg-emerald-600 px-6 py-4">
            <div className="flex items-center gap-3">
              <CheckCircle className="w-6 h-6 text-white" />
              <div>
                <h3 className="text-lg font-bold text-white">Webhook Created Successfully!</h3>
                <p className="text-emerald-100">Copy the code below to your form platform</p>
              </div>
            </div>
          </div>

          <div className="p-6 bg-gray-900 relative">
            <pre className="text-sm text-gray-100 font-mono whitespace-pre-wrap overflow-x-auto max-h-96">
              {generateWebhookCode(savedConfig)}
            </pre>

            <button
              onClick={() =>
                copyToClipboard(generateWebhookCode(savedConfig), savedConfig.id)
              }
              className="absolute top-4 right-4 bg-gray-800/80 hover:bg-gray-700 text-gray-200 px-4 py-2 rounded-lg text-sm font-medium flex items-center gap-2 backdrop-blur-sm transition-all hover:scale-105"
            >
              {copied === savedConfig.id ? (
                <>
                  <CheckCircle className="w-4 h-4" />
                  Copied!
                </>
              ) : (
                <>
                  <Copy className="w-4 h-4" />
                  Copy Code
                </>
              )}
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
