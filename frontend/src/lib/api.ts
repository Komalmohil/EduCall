import { getPublicApiUrl } from '@/lib/publicEnv'

const API_URL = getPublicApiUrl()

/** Headers for admin-scoped API calls (X-Admin-Id). Call from admin panel only. */
export function getAdminHeaders(): Record<string, string> {
  if (typeof window === 'undefined') return {}
  try {
    const raw = localStorage.getItem('agent_info')
    if (!raw) return {}
    const info = JSON.parse(raw)
    const adminId = info?.admin_id || info?.adminId || info?.admin
    if (adminId) return { 'X-Admin-Id': String(adminId) }
  } catch (err) {
    console.error('getAdminHeaders parse error', err)
  }
  return {}
}
function requireAdminHeaders(): Record<string, string> {
  const headers = getAdminHeaders()
  if (!headers['X-Admin-Id']) {
    throw new Error('Admin login required')
  }
  return headers
}
export interface Lead {
  id: string
  name: string
  email: string
  phone: string
  company?: string
  country?: string
  source: string
  status: string
  score: number
  qualification_answers: Record<string, any>
  call_attempts: number
  booking_status?: string
  booking_link?: string
  booked_at?: string | null
  booking_slot_start?: string | null
  notes?: string
  is_test: string
  is_qualified_lead?: string | null  // "Yes" | "No" | null (blank = not yet evaluated)
  custom_fields?: Record<string, any>  // Extra fields from webhook integrations
  created_at: string
  updated_at?: string
}

export interface LeadCreate {
  name: string
  email: string
  phone: string
  company?: string
  country?: string
  preferred_contact_time?: string
  project_type?: string
  budget_range?: string
  timeline?: string
  services_needed?: string[]
  description?: string
  page_url?: string
  is_test?: boolean
}

export interface KnowledgeSource {
  id: string
  name: string
  type: string
  original_filename?: string
  file_size?: number
  url?: string
  status: string
  error_message?: string
  tags: string[]
  version: number
  chunk_count: number
  created_at: string
  processed_at?: string
}

export interface Conversation {
  id: string
  session_id: string
  channel: string
  lead_id?: string
  state: string
  call_duration?: number
  escalated: boolean
  started_at: string
  ended_at?: string
}

export interface DashboardStats {
  total_leads: number
  leads_today: number
  total_conversations: number
  conversations_today: number
  total_kb_sources: number
  total_kb_chunks: number
  escalation_rate: number
  booking_rate: number
}

export interface Bot {
  id: string
  name: string
  description?: string
  nickname?: string
  is_active: boolean
  is_default_for_calls?: boolean
  knowledge_bases?: { id: string; name: string }[]
}

export interface LeadQualifyingCriterion {
  id: string
  key: string
  label: string
  field_type: string
  options: string[] | null
  required: boolean
  sort_order: number
  active: boolean
  rule_type?: string | null
  lead_field?: string | null
  created_at: string | null
  updated_at: string | null
}

export interface LeadQualifyingCriterionCreate {
  key: string
  label: string
  field_type: string
  options?: string[]
  required?: boolean
  sort_order?: number
  active?: boolean
  rule_type?: string
  lead_field?: string | null
}

export interface LeadQualifyingCriterionUpdate {
  key?: string
  label?: string
  field_type?: string
  options?: string[]
  required?: boolean
  sort_order?: number
  active?: boolean
  rule_type?: string
  lead_field?: string | null
}
export interface WebhookIntegration {
  id: string
  name: string
  description: string | null
  token: string
  field_mappings: Record<string, string>
  is_active: boolean
  total_received: number
  last_received_at: string | null
  created_at: string
}

export interface CreateWebhookIntegrationPayload {
  name: string
  description?: string
  field_mappings?: Record<string, string>
}

export interface UpdateWebhookIntegrationPayload {
  name?: string
  description?: string
  field_mappings?: Record<string, string>
}

export async function getWebhookIntegrations(): Promise<WebhookIntegration[]> {
  const response = await fetch(`${API_URL}/api/admin/lead/integrations`, {
    headers: requireAdminHeaders(),
  })

  if (!response.ok) {
    const body = await response.text()
    throw new Error(`Failed to fetch webhook integrations (${response.status}): ${body || response.statusText}`)
  }

  return response.json()
}

export async function createWebhookIntegration(
  data: CreateWebhookIntegrationPayload
): Promise<WebhookIntegration> {
  const response = await fetch(`${API_URL}/api/admin/lead/integrations`, {
    method: 'POST',
    headers: {
      ...requireAdminHeaders(),
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(data),
  })

  if (!response.ok) {
    const body = await response.text()
    throw new Error(`Create webhook integration failed (${response.status}): ${body || response.statusText}`)
  }

  return response.json()
}

export async function updateWebhookIntegration(
  integrationId: string,
  data: UpdateWebhookIntegrationPayload
): Promise<WebhookIntegration> {
  const response = await fetch(`${API_URL}/api/admin/lead/integrations/${integrationId}`, {
    method: 'PATCH',
    headers: {
      ...requireAdminHeaders(),
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(data),
  })

  if (!response.ok) {
    const body = await response.text()
    throw new Error(`Update webhook integration failed (${response.status}): ${body || response.statusText}`)
  }

  return response.json()
}
export async function regenerateWebhookIntegrationToken(
  integrationId: string
): Promise<WebhookIntegration> {
  const response = await fetch(
    `${API_URL}/api/admin/lead/integrations/${integrationId}/regenerate-token`,
    {
      method: 'POST',
      headers: requireAdminHeaders(),
    }
  )

  if (!response.ok) {
    const body = await response.text()
    throw new Error(
      `Regenerate token failed (${response.status}): ${body || response.statusText}`
    )
  }

  return response.json()
}
export async function deleteWebhookIntegration(integrationId: string): Promise<void> {
  const response = await fetch(`${API_URL}/api/admin/lead/integrations/${integrationId}`, {
    method: 'DELETE',
    headers: requireAdminHeaders(),
  })

  if (!response.ok) {
    const body = await response.text()
    throw new Error(`Delete webhook integration failed (${response.status}): ${body || response.statusText}`)
  }
}
// API functions
export async function createLead(data: LeadCreate): Promise<Lead> {
  const response = await fetch(`${API_URL}/api/leads`, {
    method: 'POST',
    headers: { ...getAdminHeaders(), 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  })
  if (!response.ok) {
    const body = await response.text()
    throw new Error(`Create student failed (${response.status}): ${body || response.statusText}`)
  }
  return response.json()
}

export async function getLeads(params?: {
  status?: string
  is_test?: boolean
  is_qualified_lead?: string
  date_from?: string
  date_to?: string
}): Promise<Lead[]> {
  const searchParams = new URLSearchParams()
  if (params?.status) searchParams.set('status', params.status)
  if (params?.is_qualified_lead) searchParams.set('is_qualified_lead', params.is_qualified_lead)
  if (params?.is_test !== undefined) searchParams.set('is_test', String(params.is_test))
  if (params?.date_from) searchParams.set('date_from', params.date_from)
  if (params?.date_to) searchParams.set('date_to', params.date_to)

  const response = await fetch(`${API_URL}/api/leads?${searchParams}`, { headers: getAdminHeaders() })
  if (!response.ok) throw new Error('Failed to fetch students')
  return response.json()
}

export async function getLead(id: string): Promise<Lead> {
  const response = await fetch(`${API_URL}/api/leads/${id}`, { headers: getAdminHeaders() })
  if (!response.ok) throw new Error('Failed to fetch student')
  return response.json()
}

export async function getLeadDetails(id: string): Promise<Lead> {
  const response = await fetch(`${API_URL}/api/leads/${id}/details`, { headers: getAdminHeaders() })
  if (!response.ok) throw new Error('Failed to fetch student details')
  return response.json()
}

export interface QualifyResult {
  qualified: boolean
  reason: string
  criteria_results: any[]
  openai_decision: { qualified?: boolean; reason?: string } | null
}

export async function qualifyLead(leadId: string, updateLead: boolean = true): Promise<QualifyResult> {
  const response = await fetch(`${API_URL}/api/leads/${leadId}/qualify?update_lead=${updateLead}`, {
    method: 'POST',
    headers: getAdminHeaders(),
  })
  if (!response.ok) throw new Error('Failed to run qualification')
  return response.json()
}

export async function getLeadStats(): Promise<any> {
  const response = await fetch(`${API_URL}/api/leads/stats/overview`, { headers: getAdminHeaders() })
  if (!response.ok) throw new Error('Failed to fetch student stats')
  return response.json()
}

export async function deleteLead(id: string): Promise<void> {
  let response: Response
  try {
    response = await fetch(`${API_URL}/api/leads/${id}`, { method: 'DELETE', headers: getAdminHeaders() })
  } catch (err: any) {
    const msg = err?.message?.toLowerCase?.().includes('fetch')
      ? 'Cannot reach the server. Is the backend running at ' + API_URL + '?'
      : err?.message || 'Request failed'
    throw new Error(msg)
  }
  if (!response.ok) {
    let detail = 'Failed to delete student'
    try {
      const body = await response.json()
      if (body?.detail) detail = typeof body.detail === 'string' ? body.detail : body.detail?.message || detail
    } catch {
      // ignore
    }
    throw new Error(detail)
  }
}

export async function getKnowledgeSources(): Promise<KnowledgeSource[]> {
  const response = await fetch(`${API_URL}/api/kb/sources`)
  if (!response.ok) throw new Error('Failed to fetch knowledge sources')
  return response.json()
}

export async function uploadKnowledgeSource(file: File, name?: string, tags?: string): Promise<KnowledgeSource> {
  const formData = new FormData()
  formData.append('file', file)
  if (name) formData.append('name', name)
  if (tags) formData.append('tags', tags)

  const response = await fetch(`${API_URL}/api/kb/sources`, {
    method: 'POST',
    body: formData,
  })
  if (!response.ok) throw new Error('Failed to upload knowledge source')
  return response.json()
}

export async function deleteKnowledgeSource(id: string): Promise<void> {
  const response = await fetch(`${API_URL}/api/kb/sources/${id}`, {
    method: 'DELETE',
  })
  if (!response.ok) throw new Error('Failed to delete knowledge source')
}

export async function searchKnowledge(query: string, topK: number = 5): Promise<any[]> {
  const response = await fetch(`${API_URL}/api/kb/search`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ query, top_k: topK }),
  })
  if (!response.ok) throw new Error('Failed to search knowledge')
  return response.json()
}

export async function getConversations(): Promise<Conversation[]> {
  const response = await fetch(`${API_URL}/api/calls`, {
    headers: getAdminHeaders(),
  })
  if (!response.ok) throw new Error('Failed to fetch conversations')
  return response.json()
}

export async function getCallStats(): Promise<any> {
  const response = await fetch(`${API_URL}/api/calls/stats/overview`, {
    headers: getAdminHeaders(),
  })
  if (!response.ok) throw new Error('Failed to fetch call stats')
  return response.json()
}

export async function getBots(): Promise<Bot[]> {
  const response = await fetch(`${API_URL}/api/bots`, { headers: getAdminHeaders() })
  if (!response.ok) throw new Error('Failed to fetch bots')
  const data = await response.json()
  return data.items ?? data ?? []
}

export async function getDashboardStats(): Promise<DashboardStats> {
  const response = await fetch(`${API_URL}/api/admin/dashboard`, { headers: getAdminHeaders() })
  if (!response.ok) throw new Error('Failed to fetch dashboard stats')
  return response.json()
}

/** Admin system config (includes business timezone from backend env or IP detection). */
export async function getAdminConfig(): Promise<{
  business_hours_start: number
  business_hours_end: number
  business_hours_timezone: string
  [key: string]: unknown
}> {
  const response = await fetch(`${API_URL}/api/admin/config`, { headers: getAdminHeaders() })
  if (!response.ok) throw new Error('Failed to fetch config')
  return response.json()
}

/** Bookings for calendar: leads with status=booked in the given date range. */
export async function getBookings(start: string, end: string): Promise<Lead[]> {
  const params = new URLSearchParams({ start, end })
  const response = await fetch(`${API_URL}/api/admin/bookings?${params}`, { headers: getAdminHeaders() })
  if (!response.ok) throw new Error('Failed to fetch bookings')
  return response.json()
}

export async function getAvailability(): Promise<any> {
  const response = await fetch(`${API_URL}/api/schedule/availability`)
  if (!response.ok) throw new Error('Failed to fetch availability')
  return response.json()
}

export interface Bot {
  id: string
  name: string
  description?: string
  nickname?: string
  is_active: boolean
  is_default_for_calls?: boolean
  knowledge_bases?: { id: string; name: string }[]
}

export async function getLeadQualifyingCriteria(): Promise<LeadQualifyingCriterion[]> {
  const response = await fetch(`${API_URL}/api/admin/lead-qualifying-criteria`, { headers: getAdminHeaders() })
  if (!response.ok) throw new Error('Failed to fetch admission criteria')
  return response.json()
}

export async function createLeadQualifyingCriterion(data: LeadQualifyingCriterionCreate): Promise<LeadQualifyingCriterion> {
  const response = await fetch(`${API_URL}/api/admin/lead-qualifying-criteria`, {
    method: 'POST',
    headers: { ...getAdminHeaders(), 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  })
  if (!response.ok) {
    const body = await response.text()
    throw new Error(`Create criterion failed (${response.status}): ${body || response.statusText}`)
  }
  return response.json()
}

export async function updateLeadQualifyingCriterion(id: string, data: LeadQualifyingCriterionUpdate): Promise<LeadQualifyingCriterion> {
  const response = await fetch(`${API_URL}/api/admin/lead-qualifying-criteria/${id}`, {
    method: 'PUT',
    headers: { ...getAdminHeaders(), 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  })
  if (!response.ok) {
    const body = await response.text()
    throw new Error(`Update criterion failed (${response.status}): ${body || response.statusText}`)
  }
  return response.json()
}

export async function deleteLeadQualifyingCriterion(id: string): Promise<void> {
  const response = await fetch(`${API_URL}/api/admin/lead-qualifying-criteria/${id}`, {
    method: 'DELETE',
    headers: getAdminHeaders(),
  })
  if (!response.ok) throw new Error('Failed to delete criterion')
}

export async function initiateOutboundCall(leadId: string, options?: { force?: boolean; bot_id?: string }): Promise<any> {
  const body: { lead_id: string; force: boolean; bot_id?: string } = { lead_id: leadId, force: options?.force ?? false }
  if (options?.bot_id) body.bot_id = options.bot_id
  const response = await fetch(`${API_URL}/api/calls/outbound`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!response.ok) {
    const data = await response.json().catch(() => ({}))
    const detail = data.detail
    const message = Array.isArray(detail)
      ? detail.map((d: any) => d.msg || d.message || String(d)).join('; ')
      : detail || 'Failed to initiate call'
    throw new Error(message)
  }
  return response.json()
}
