'use client'

import { useState, useEffect, useRef, useCallback, type MouseEvent } from 'react'
import Link from 'next/link'
import { getLeads, getLead, getLeadDetails, Lead, initiateOutboundCall, qualifyLead, deleteLead, QualifyResult } from '@/lib/api'
import { formatDate } from '@/lib/formatDate'
import { Phone, PhoneCall, Mail, Building2, Calendar, RefreshCw, ListChecks, FileAudio, Check, X, Trash2, ChevronDown, Filter, Plus } from 'lucide-react'

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'
const WS_URL = process.env.NEXT_PUBLIC_WS_URL || (API_URL.replace(/^http/, 'ws'))

function hasCallablePhone(phone: string | null | undefined): boolean {
  if (phone == null || typeof phone !== 'string') return false
  const p = phone.trim()
  if (!p || p === '-' || p === '—') return false
  const digits = p.replace(/\D/g, '')
  return digits.length >= 7
}

export default function StudentsPage() {
  const [leads, setLeads] = useState<Lead[]>([])
  const [loading, setLoading] = useState(true)
  const [filter, setFilter] = useState<'all' | 'production' | 'test' | 'booked'>('all')
  const [selectedLead, setSelectedLead] = useState<Lead | null>(null)
  const [modalLoading, setModalLoading] = useState(false)
  const [qualifying, setQualifying] = useState(false)
  const [validateResult, setValidateResult] = useState<QualifyResult | null>(null)
  const [callingLeadId, setCallingLeadId] = useState<string | null>(null)
  const [qualifiedFilter, setQualifiedFilter] = useState<string>('all')
  const [dateFrom, setDateFrom] = useState<string>('')
  const [dateTo, setDateTo] = useState<string>('')
  const [filterDropdownOpen, setFilterDropdownOpen] = useState(false)
  const filterDropdownRef = useRef<HTMLDivElement>(null)

  const loadLeads = useCallback(async (opts?: { silent?: boolean }) => {
    const silent = opts?.silent === true
    try {
      if (!silent) setLoading(true)
      const params: { status?: string; is_test?: boolean; is_qualified_lead?: string; date_from?: string; date_to?: string } =
        filter === 'test'
          ? { is_test: true }
          : filter === 'production'
            ? { is_test: false }
            : filter === 'booked'
              ? { status: 'booked' }
              : {}
      if (qualifiedFilter !== 'all') params.is_qualified_lead = qualifiedFilter
      if (dateFrom) params.date_from = dateFrom
      if (dateTo) params.date_to = dateTo
      const data = await getLeads(params)
      setLeads(data)
      setSelectedLead((prev) => {
        if (!prev) return null
        const row = data.find((l) => l.id === prev.id)
        return row ?? prev
      })
    } catch (err) {
      console.error('Failed to load leads:', err)
    } finally {
      if (!silent) setLoading(false)
    }
  }, [filter, qualifiedFilter, dateFrom, dateTo])

  useEffect(() => {
    loadLeads()
  }, [loadLeads])

  useEffect(() => {
    const handleClickOutside = (e: Event) => {
      if (filterDropdownRef.current && !filterDropdownRef.current.contains(e.target as Node)) {
        setFilterDropdownOpen(false)
      }
    }
    if (filterDropdownOpen) {
      document.addEventListener('mousedown', handleClickOutside)
      return () => document.removeEventListener('mousedown', handleClickOutside)
    }
  }, [filterDropdownOpen])

  // Real-time list: backend pushes leads_updated over WebSocket (no polling)
  const loadLeadsRef = useRef(loadLeads)
  loadLeadsRef.current = loadLeads
  useEffect(() => {
    let adminId: string | null = null
    try {
      const raw = localStorage.getItem('agent_info')
      const j = raw ? JSON.parse(raw) : null
      if (j?.role === 'admin' && j.admin_id) adminId = String(j.admin_id)
    } catch {
      return
    }
    if (!adminId) return

    const wsBase = WS_URL.startsWith('ws') ? WS_URL : WS_URL.replace(/^http/, 'ws')
    const wsUrl = `${wsBase.replace(/\/$/, '')}/ws/admin/students/${adminId}`
    const ws = new WebSocket(wsUrl)
    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data)
        if (data?.type === 'leads_updated') loadLeadsRef.current({ silent: true })
      } catch {
        // ignore
      }
    }
    const ping = setInterval(() => {
      if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: 'ping' }))
    }, 25000)
    return () => {
      clearInterval(ping)
      ws.close()
    }
  }, [])

  const handleValidate = async (leadId: string) => {
    try {
      setQualifying(true)
      setValidateResult(null)
      const result = await qualifyLead(leadId, true)
      setValidateResult(result)
      try {
        const updated = await getLeadDetails(leadId)
        setSelectedLead(updated)
        setLeads((prev) => prev.map((l) => (l.id === leadId ? { ...l, ...updated } : l)))
      } catch (refreshErr) {
        console.error('Failed to refresh lead after qualification:', refreshErr)
      }
    } catch (err: any) {
      alert(err?.message || 'Failed to run qualification')
    } finally {
      setQualifying(false)
    }
  }

  const handleCall = async (leadId: string) => {
    try {
      setCallingLeadId(leadId)
      const res = await initiateOutboundCall(leadId, { force: true })
      alert('Outbound call initiated!')
      const updated = res?.lead
      if (updated && typeof updated === 'object' && updated.id === leadId) {
        setLeads((prev) => prev.map((l) => (l.id === leadId ? updated : l)))
        if (selectedLead?.id === leadId) setSelectedLead(updated)
      } else {
        await loadLeads()
        if (selectedLead?.id === leadId) {
          try {
            const refreshed = await getLead(leadId)
            setSelectedLead(refreshed)
          } catch {
            // ignore
          }
        }
      }
      setTimeout(() => setCallingLeadId(null), 5 * 60 * 1000)
    } catch (err: any) {
      setCallingLeadId(null)
      const message = err?.message || 'Failed to initiate call'
      alert(message)
    }
  }

  const handleDelete = async (e: MouseEvent<HTMLButtonElement> | undefined, leadId: string) => {
    e?.stopPropagation?.()
    if (!confirm('Delete this student record? This cannot be undone.')) return
    try {
      await deleteLead(leadId)
      setSelectedLead((prev) => (prev?.id === leadId ? null : prev))
      await loadLeads()
    } catch (err: any) {
      alert(err?.message || 'Failed to delete student')
    }
  }

  const MAX_OUTBOUND_RETRIES = 3

  const getStatusColor = (status: string) => {
    const s = (status || '').toLowerCase()
    switch (s) {
      case 'new': return 'bg-blue-100 text-blue-800'
      case 'queued': return 'bg-amber-100 text-amber-800'
      case 'calling': return 'bg-sky-100 text-sky-800'
      case 'waiting': return 'bg-orange-100 text-orange-800'
      case 'contacted': return 'bg-yellow-100 text-yellow-800'
      case 'qualified': return 'bg-blue-100 text-blue-800' // legacy DB value; show like new (Qualified column has Yes/No)
      case 'booked': return 'bg-purple-100 text-purple-800'
      case 'converted': return 'bg-emerald-100 text-emerald-800'
      case 'lost': return 'bg-gray-100 text-gray-800'
      default: return 'bg-gray-100 text-gray-800'
    }
  }

  const getStatusLabel = (lead: Lead) => {
    const s = (lead.status || '').toLowerCase()
    if (s === 'waiting') return 'Not Answered'
    if (s === 'qualified') return 'New'
    return lead.status || '—'
  }

  const getStatusTitle = (lead: Lead) => {
    const s = (lead.status || '').toLowerCase()
    if (s !== 'waiting') return undefined
    const attempt = lead.call_attempts ?? 0
    const retryNum = Math.min(attempt, MAX_OUTBOUND_RETRIES)
    const ordinals = ['1st', '2nd', '3rd']
    const ordinal = ordinals[retryNum - 1] || `${retryNum}th`
    return `Retry ${ordinal} of ${MAX_OUTBOUND_RETRIES}`
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h2 className="text-2xl font-bold text-gray-900">Students</h2>
        
        <div className="flex flex-wrap items-center gap-3">
          <Link
          href="/admin/students/webhook-integration"
          className="inline-flex items-center gap-2 px-4 py-2 border border-gray-300 rounded-lg text-gray-700 hover:bg-gray-50 focus:ring-2 focus:ring-primary-500">
          <Plus size={18} />
          Create Webhook
        </Link>
          <Link
            href="/admin/students/qualifying-criteria"
            className="inline-flex items-center gap-2 px-4 py-2 border border-gray-300 rounded-lg text-gray-700 hover:bg-gray-50 focus:ring-2 focus:ring-primary-500"
          >
            <ListChecks size={18} />
            Qualifying criteria
          </Link>
          <div className="relative" ref={filterDropdownRef}>
            <button
              type="button"
              onClick={() => setFilterDropdownOpen((o) => !o)}
              className="inline-flex items-center gap-2 px-4 py-2 border border-gray-300 rounded-lg bg-white text-gray-700 hover:bg-gray-50 focus:ring-2 focus:ring-primary-500"
            >
              <Filter size={18} />
              Filters
              <ChevronDown size={16} className={filterDropdownOpen ? 'rotate-180' : ''} />
            </button>
            {filterDropdownOpen && (
              <div className="absolute right-0 top-full z-20 mt-1 w-72 rounded-lg border border-gray-200 bg-white py-2 shadow-lg">
                {/* Section 1: Record type */}
                <div className="px-3 py-1.5">
                  <div className="text-xs font-medium uppercase tracking-wide text-gray-400 mb-1.5">Record type</div>
                  {[
                    { value: 'all' as const, label: 'All students' },
                    { value: 'booked' as const, label: 'Bookings' },
                    { value: 'production' as const, label: 'Production only' },
                    { value: 'test' as const, label: 'Test only' },
                  ].map((opt) => (
                    <button
                      key={opt.value}
                      type="button"
                      onClick={() => setFilter(opt.value)}
                      className={`flex w-full items-center gap-2 text-left px-2 py-1.5 rounded text-sm ${filter === opt.value ? 'bg-primary-50 text-primary-700 font-medium' : 'text-gray-700 hover:bg-gray-100'}`}
                    >
                      {filter === opt.value ? <Check size={14} className="shrink-0" /> : <span className="w-3.5 shrink-0" />}
                      {opt.label}
                    </button>
                  ))}
                </div>
                <div className="my-2 border-t border-gray-200" />
                {/* Section 2: Qualified */}
                <div className="px-3 py-1.5">
                  <div className="text-xs font-medium uppercase tracking-wide text-gray-400 mb-1.5">Qualified</div>
                  {[
                    { value: 'all', label: 'Any' },
                    { value: 'Yes', label: 'Qualified' },
                    { value: 'No', label: 'Not qualified' },
                    { value: 'blank', label: 'Not yet evaluated' },
                  ].map((opt) => (
                    <button
                      key={opt.value}
                      type="button"
                      onClick={() => setQualifiedFilter(opt.value)}
                      className={`flex w-full items-center gap-2 text-left px-2 py-1.5 rounded text-sm ${qualifiedFilter === opt.value ? 'bg-primary-50 text-primary-700 font-medium' : 'text-gray-700 hover:bg-gray-100'}`}
                    >
                      {qualifiedFilter === opt.value ? <Check size={14} className="shrink-0" /> : <span className="w-3.5 shrink-0" />}
                      {opt.label}
                    </button>
                  ))}
                </div>
                <div className="my-2 border-t border-gray-200" />
                {/* Section 3: Date range */}
                <div className="px-3 py-1.5">
                  <div className="text-xs font-medium uppercase tracking-wide text-gray-400 mb-1.5">Date range</div>
                  <div className="space-y-2">
                    <div>
                      <label className="block text-xs text-gray-500 mb-0.5">From</label>
                      <input
                        type="date"
                        value={dateFrom}
                        onChange={(e) => setDateFrom(e.target.value)}
                        className="w-full px-2 py-1.5 border border-gray-300 rounded text-sm focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
                      />
                    </div>
                    <div>
                      <label className="block text-xs text-gray-500 mb-0.5">To</label>
                      <input
                        type="date"
                        value={dateTo}
                        onChange={(e) => setDateTo(e.target.value)}
                        className="w-full px-2 py-1.5 border border-gray-300 rounded text-sm focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
                      />
                    </div>
                  </div>
                </div>
              </div>
            )}
          </div>
          <button
            onClick={() => void loadLeads()}
            className="p-2 text-gray-600 hover:text-gray-900 hover:bg-gray-100 rounded-lg"
            title="Refresh"
          >
            <RefreshCw size={20} />
          </button>
        </div>
      </div>

      {loading ? (
        <div className="flex items-center justify-center h-64">
          <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary-600" />
        </div>
      ) : leads.length === 0 ? (
        <div className="bg-white rounded-xl shadow p-12 text-center">
          <div className="text-gray-400 mb-4">
            {filter === 'booked' ? (
              <Calendar size={48} className="mx-auto" />
            ) : (
              <Building2 size={48} className="mx-auto" />
            )}
          </div>
          <h3 className="text-lg font-medium text-gray-900 mb-2">
            {filter === 'booked' ? 'No bookings yet' : 'No students yet'}
          </h3>
          <p className="text-gray-500 mb-4">
            {filter === 'booked'
              ? 'Bookings from chat or voice will appear here. Try "Bookings" after someone books an appointment.'
              : 'Submit a test inquiry to see it appear here.'}
          </p>
          {filter !== 'booked' && (
            <a
              href="/test-form"
              className="inline-flex px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700"
            >
              Create test inquiry
            </a>
          )}
        </div>
      ) : (
        <div className="bg-white rounded-xl shadow overflow-hidden">
          <table className="min-w-full divide-y divide-gray-200">
            <thead className="bg-gray-50">
              <tr>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                  Student
                </th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                  Status
                </th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                  Qualified
                </th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                  Contact
                </th>
                {/* <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                  Score
                </th> */}
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                  Created
                </th>
                <th className="px-6 py-3 text-right text-xs font-medium text-gray-500 uppercase tracking-wider">
                  Actions
                </th>
              </tr>
            </thead>
            <tbody className="bg-white divide-y divide-gray-200">
              {leads.map((lead) => (
                <tr
                  key={lead.id}
                  className="hover:bg-gray-50 cursor-pointer"
                  onClick={async (e) => {
                    e.stopPropagation()
                    if (selectedLead?.id === lead.id) {
                      setSelectedLead(null)
                      return
                    }
                    setModalLoading(true)
                    try {
                      const details = await getLeadDetails(lead.id)
                      setSelectedLead(details)
                    } catch (err) {
                      console.error('Failed to load lead details:', err)
                      setSelectedLead(lead)
                    } finally {
                      setModalLoading(false)
                    }
                  }}
                >
                  <td className="px-6 py-4 whitespace-nowrap">
                    <div className="flex items-center">
                      <div className="flex-shrink-0 h-10 w-10 bg-primary-100 rounded-full flex items-center justify-center">
                        <span className="text-primary-600 font-medium">
                          {lead.name.charAt(0).toUpperCase()}
                        </span>
                      </div>
                      <div className="ml-4">
                        <div className="text-sm font-medium text-gray-900 flex items-center gap-2">
                          {lead.name}
                          {lead.is_test === 'true' && (
                            <span className="text-xs bg-yellow-100 text-yellow-800 px-2 py-0.5 rounded-full">
                              TEST
                            </span>
                          )}
                          {lead.source === 'webhook' && (
                            <span className="text-xs bg-purple-100 text-purple-800 px-2 py-0.5 rounded-full">
                              Webhook
                            </span>
                          )}
                        </div>
                        <div className="text-sm text-gray-500">{lead.company || '-'}</div>
                      </div>
                    </div>
                  </td>
                  <td className="px-6 py-4 whitespace-nowrap">
                    <span
                      className={`px-2 py-1 text-xs font-medium rounded-full ${getStatusColor(lead.status)} ${(lead.status || '').toLowerCase() === 'waiting' ? 'cursor-help' : ''}`}
                      title={getStatusTitle(lead)}
                    >
                      {getStatusLabel(lead)}
                    </span>
                  </td>
                  <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-700">
                    {lead.is_qualified_lead == null || lead.is_qualified_lead === '' ? '—' : lead.is_qualified_lead}
                  </td>
                  <td className="px-6 py-4 whitespace-nowrap">
                    <div className="text-sm text-gray-900">{lead.email}</div>
                    <div className="text-sm text-gray-500">{lead.phone}</div>
                  </td>
                  {/* <td className="px-6 py-4 whitespace-nowrap">
                    <div className="flex items-center">
                      <div className="text-sm font-medium text-gray-900">{lead.score}</div>
                      <div className="ml-2 w-16 bg-gray-200 rounded-full h-2">
                        <div
                          className="bg-primary-600 h-2 rounded-full"
                          style={{ width: `${Math.min(lead.score, 100)}%` }}
                        />
                      </div>
                    </div>
                  </td> */}
                  <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                    {formatDate(lead.created_at)}
                  </td>
                  <td className="px-6 py-4 whitespace-nowrap text-right text-sm font-medium">
                    <div className="flex items-center justify-end gap-2">
                      {hasCallablePhone(lead.phone) ? (
                        callingLeadId === lead.id ? (
                          <span className="inline-flex items-center gap-1 text-green-600 p-1" title="Call in progress">
                            <PhoneCall size={18} />
                          </span>
                        ) : (
                          <button
                            onClick={(e: MouseEvent<HTMLButtonElement>) => {
                              e.stopPropagation()
                              handleCall(lead.id)
                            }}
                            className="text-primary-600 hover:text-primary-900 p-1"
                            title="Call student"
                          >
                            <Phone size={18} />
                          </button>
                        )
                      ) : null}
                      <a
                        href={`mailto:${lead.email}`}
                        onClick={(e: MouseEvent<HTMLAnchorElement>) => e.stopPropagation()}
                        className="text-gray-600 hover:text-gray-900 p-1"
                        title="Email student"
                      >
                        <Mail size={18} />
                      </a>
                      <Link
                        href={`/admin/recordings?lead_id=${lead.id}`}
                        onClick={(e: MouseEvent<HTMLAnchorElement>) => e.stopPropagation()}
                        className="text-gray-600 hover:text-gray-900 p-1"
                        title="View recordings for this student"
                      >
                        <FileAudio size={18} />
                      </Link>
                      <button
                        onClick={(e) => handleDelete(e, lead.id)}
                        className="text-red-600 hover:text-red-800 p-1"
                        title="Delete student"
                      >
                        <Trash2 size={18} />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Student detail modal */}
      {selectedLead && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50 p-4">
          <div className="bg-white rounded-xl shadow-xl max-w-2xl w-full max-h-[90vh] overflow-y-auto">
            <div className="p-6 border-b">
              <div className="flex items-center justify-between">
                <h3 className="text-xl font-bold text-gray-900">{selectedLead.name}</h3>
                <button
                  onClick={() => setSelectedLead(null)}
                  className="text-gray-400 hover:text-gray-600"
                >
                  ✕
                </button>
              </div>
            </div>
            <div className="p-6 space-y-6">
              {/* Contact Info */}
              <div>
                <h4 className="font-medium text-gray-900 mb-3">Contact Information</h4>
                <div className="grid grid-cols-2 gap-4 text-sm">
                  <div>
                    <span className="text-gray-500">Email:</span>
                    <span className="ml-2">{selectedLead.email}</span>
                  </div>
                  {hasCallablePhone(selectedLead.phone) ? (
                    <div>
                      <span className="text-gray-500">Phone:</span>
                      <span className="ml-2">{selectedLead.phone}</span>
                    </div>
                  ) : null}
                  <div>
                    <span className="text-gray-500">Company:</span>
                    <span className="ml-2">{selectedLead.company || '-'}</span>
                  </div>
                  <div>
                    <span className="text-gray-500">Country:</span>
                    <span className="ml-2">{selectedLead.country || '-'}</span>
                  </div>
                </div>
              </div>

              {/* Webhook Data */}
              {(selectedLead.source === 'webhook' || selectedLead.custom_fields) && (
                <div>
                  <h4 className="font-medium text-gray-900 mb-3">Webhook Data</h4>
                  <div className="bg-indigo-50 rounded-lg p-4">
                    {/* {selectedLead.source === 'webhook' && (
                      <div className="flex items-center gap-1 mb-2 p-2 bg-indigo-100 rounded-lg">
                        <div className="w-2 h-2 bg-indigo-600 rounded-full" />
                         <span className="font-medium text-indigo-800">From webhook integration</span> 
                      </div>
                    )} */}
                    {selectedLead.custom_fields && Object.keys(selectedLead.custom_fields).length > 0 ? (
                      <div className="space-y-2">
                        {Object.entries(selectedLead.custom_fields).map(([key, value]) => (
                          <div key={key} className="flex justify-between items-start py-1 border-b border-indigo-100 last:border-b-0">
                            <span className="text-sm font-mono text-indigo-900 bg-indigo-200 px-2 py-0.5 rounded text-xs">{key}</span>
                            <span className="text-sm text-indigo-900 ml-4 flex-1 text-right break-all">{typeof value === 'object' ? JSON.stringify(value) : String(value)}</span>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <p className="text-sm text-indigo-600 italic">No custom fields</p>
                    )}
                  </div>
                </div>
              )}

    {/* Qualification Data */}
    {Object.keys(selectedLead.qualification_answers || {}).length > 0 && (
      <div>
        <h4 className="font-medium text-gray-900 mb-3">Qualification Answers</h4>
        <div className="bg-gray-50 rounded-lg p-4 space-y-2 text-sm">
          {Object.entries(selectedLead.qualification_answers).map(([key, value]) => (
            <div key={key}>
              <span className="text-gray-500">{key.replace(/_/g, ' ')}:</span>
              <span className="ml-2">
                {Array.isArray(value) ? value.join(', ') : String(value)}
              </span>
            </div>
          ))}
        </div>
      </div>
    )}

    {/* Status & Booking */}
    <div className="grid grid-cols-2 gap-4">
      <div>
        <span className="text-gray-500 text-sm">Status:</span>
        <span
          className={`ml-2 px-2 py-1 text-xs font-medium rounded-full ${getStatusColor(selectedLead.status)} ${(selectedLead.status || '').toLowerCase() === 'waiting' ? 'cursor-help' : ''}`}
          title={getStatusTitle(selectedLead)}
        >
          {getStatusLabel(selectedLead)}
        </span>
      </div>
      <div>
        <span className="text-gray-500 text-sm">Admission fit (qualified):</span>
        <span className="ml-2 text-sm">
          {selectedLead.is_qualified_lead == null || selectedLead.is_qualified_lead === ''
            ? '—'
            : selectedLead.is_qualified_lead}
        </span>
      </div>
      <div>
        <span className="text-gray-500 text-sm">Call Attempts:</span>
        <span className="ml-2 text-sm">{selectedLead.call_attempts}</span>
      </div>
      {selectedLead.booking_link && (
        <div className="col-span-2">
          <span className="text-gray-500 text-sm">Booking:</span>
          <Link
            href={`/admin/calendar?leadId=${selectedLead.id}`}
            className="ml-2 text-sm text-primary-600 hover:underline"
          >
            View in calendar
          </Link>
        </div>
      )}
    </div>

    {/* Validation checklist modal */}
    {validateResult && (
      <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4" onClick={() => setValidateResult(null)}>
        <div className="bg-white rounded-xl shadow-xl max-w-md w-full max-h-[85vh] overflow-hidden flex flex-col" onClick={(e) => e.stopPropagation()}>
          <div className="p-4 border-b flex items-center justify-between">
            <h3 className="text-lg font-bold text-gray-900">Validation checklist</h3>
            <button type="button" onClick={() => setValidateResult(null)} className="p-1.9 rounded-lg hover:bg-gray-100 text-gray-500 transition-colors" aria-label="Close">
              <X size={22} strokeWidth={1.75} />
            </button>
          </div>
          <div className="p-4 overflow-y-auto flex-1">
            <ul className="space-y-2">
              {(validateResult.criteria_results || []).map((r: { criterion_label?: string; passed?: boolean }, i: number) => (
                <li key={i} className="flex items-center gap-3 text-sm">
                  {r.passed ? (
                    <Check className="shrink-0 text-green-600" size={22} />
                  ) : (
                    <span className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-red-100 text-red-600" aria-label="Failed">
                      <X size={28} strokeWidth={3} />
                    </span>
                  )}
                  <span className={r.passed ? 'text-gray-800' : 'text-red-700 font-medium'}>{r.criterion_label ?? 'Criterion'}</span>
                </li>
              ))}
            </ul>
            <div className="mt-4 pt-4 border-t">
              <p className="text-sm font-medium text-gray-700">
                Result: {validateResult.qualified ? <span className="text-green-700">Qualified</span> : <span className="text-red-700">Not qualified</span>}
              </p>
              {validateResult.reason && <p className="text-sm text-gray-600 mt-1">{validateResult.reason}</p>}
            </div>
          </div>
        </div>
      </div>
    )}
  </div>
  <div className="p-6 border-t bg-gray-50 flex items-center justify-between gap-3 flex-wrap">
      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={() => selectedLead && handleDelete(undefined, selectedLead.id)}
          className="px-4 py-2 border border-red-200 text-red-700 rounded-lg hover:bg-red-50 flex items-center gap-2 text-sm font-medium"
        >
          <Trash2 size={18} />
          Delete student
        </button>
        <button
          type="button"
          onClick={() => handleValidate(selectedLead!.id)}
          disabled={qualifying}
          className="px-4 py-2 border border-gray-300 rounded-lg hover:bg-gray-50 flex items-center gap-2 disabled:opacity-50 text-sm font-medium text-gray-700"
        >
          <ListChecks size={18} />
          {qualifying ? 'Validating…' : 'Validate'}
        </button>
      </div>
      {hasCallablePhone(selectedLead.phone) ? (
        callingLeadId === selectedLead.id ? (
          <span className="inline-flex items-center gap-2 px-4 py-2 bg-green-100 text-green-700 rounded-lg text-sm font-medium">
            <PhoneCall size={18} />
            Calling…
          </span>
        ) : (
          <button
            onClick={() => handleCall(selectedLead.id)}
            className="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 flex items-center gap-2"
          >
            <Phone size={18} />
            Call Now
          </button>
        )
      ) : null}
    </div>
          </div >
        </div >
      )
}
    </div >
  )
}
