'use client'

import { useState, useEffect } from 'react'
import Link from 'next/link'
import {
  getLeadQualifyingCriteria,
  createLeadQualifyingCriterion,
  updateLeadQualifyingCriterion,
  deleteLeadQualifyingCriterion,
  LeadQualifyingCriterion,
  LeadQualifyingCriterionCreate,
} from '@/lib/api'
import { Plus, Pencil, Trash2, ChevronUp, ChevronDown, List, ListChecks } from 'lucide-react'

const FIELD_TYPES = ['text', 'email', 'select', 'multiselect'] as const
const RULE_TYPES = ['exclude', 'include', 'required'] as const

export default function AdmissionCriteriaPage() {
  const [criteria, setCriteria] = useState<LeadQualifyingCriterion[]>([])
  const [loading, setLoading] = useState(true)
  const [modalOpen, setModalOpen] = useState(false)
  const [editingId, setEditingId] = useState<string | null>(null)
  const [optionsInput, setOptionsInput] = useState('')
  const [form, setForm] = useState<LeadQualifyingCriterionCreate & { id?: string }>({
    key: '',
    label: '',
    field_type: 'text',
    options: undefined,
    required: false,
    sort_order: 0,
    active: true,
    rule_type: 'include',
    lead_field: undefined,
  })

  const loadCriteria = async () => {
    try {
      setLoading(true)
      const data = await getLeadQualifyingCriteria()
      setCriteria(data)
    } catch (err) {
      console.error('Failed to load criteria:', err)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadCriteria()
  }, [])

  const openCreate = () => {
    setEditingId(null)
    setOptionsInput('')
    setForm({
      key: '',
      label: '',
      field_type: 'text',
      options: undefined,
      required: false,
      sort_order: criteria.length,
      active: true,
      rule_type: 'include',
      lead_field: undefined,
    })
    setModalOpen(true)
  }

  const openEdit = (c: LeadQualifyingCriterion) => {
    setEditingId(c.id)
    setOptionsInput(c.options && c.options.length ? c.options.join('\n') : '')
    setForm({
      id: c.id,
      key: c.key,
      label: c.label,
      field_type: c.field_type,
      options: c.options ?? undefined,
      required: c.required,
      sort_order: c.sort_order,
      active: c.active,
      rule_type: c.rule_type ?? 'include',
      lead_field: c.lead_field ?? undefined,
    })
    setModalOpen(true)
  }

  const closeModal = () => {
    setModalOpen(false)
    setEditingId(null)
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    try {
      if (editingId) {
        await updateLeadQualifyingCriterion(editingId, {
          key: form.key,
          label: form.label,
          field_type: form.field_type,
          options: form.options,
          required: form.required,
          sort_order: form.sort_order,
          active: form.active,
          rule_type: form.rule_type,
          lead_field: form.lead_field ?? undefined,
        })
      } else {
        await createLeadQualifyingCriterion({
          key: form.key,
          label: form.label,
          field_type: form.field_type,
          options: form.options,
          required: form.required,
          sort_order: form.sort_order,
          active: form.active,
          rule_type: form.rule_type,
          lead_field: form.lead_field ?? undefined,
        })
      }
      closeModal()
      loadCriteria()
    } catch (err: any) {
      alert(err?.message || 'Failed to save')
    }
  }

  const handleDelete = async (id: string) => {
    if (!confirm('Delete this criterion?')) return
    try {
      await deleteLeadQualifyingCriterion(id)
      loadCriteria()
    } catch (err: any) {
      alert(err?.message || 'Failed to delete')
    }
  }

  const moveOrder = async (index: number, direction: 'up' | 'down') => {
    const newIndex = direction === 'up' ? index - 1 : index + 1
    if (newIndex < 0 || newIndex >= criteria.length) return
    const item = criteria[index]
    const swap = criteria[newIndex]
    try {
      await updateLeadQualifyingCriterion(item.id, { sort_order: swap.sort_order })
      await updateLeadQualifyingCriterion(swap.id, { sort_order: item.sort_order })
      loadCriteria()
    } catch (err: any) {
      alert(err?.message || 'Failed to reorder')
    }
  }

  // Keep raw textarea value in optionsInput so newlines are preserved while typing
  const syncOptionsFromInput = (raw: string) => {
    const options = raw.trim()
      ? Array.from(new Set(raw.split(/[\n,]+/).map((x) => x.trim()).filter(Boolean)))
      : undefined
    setForm((f) => ({ ...f, options }))
  }
  const parsedOptionsPreview = optionsInput.trim()
    ? Array.from(new Set(optionsInput.split(/[\n,]+/).map((x) => x.trim()).filter(Boolean)))
    : []

  return (
    <div className="space-y-6">
      <nav className="flex gap-2 border-b border-gray-200 pb-2" aria-label="Students section">
        <Link
          href="/admin/students"
          className="inline-flex items-center gap-2 px-4 py-2 rounded-t-lg text-sm font-medium text-gray-600 hover:text-gray-900 hover:bg-gray-50"
        >
          <List size={16} />
          All students
        </Link>
        <Link
          href="/admin/students/webhook-integration"
          className="inline-flex items-center gap-2 px-4 py-2 rounded-t-lg text-sm font-medium text-gray-600 hover:text-gray-900 hover:bg-gray-50"
        >
          <Plus size={16} />
          Webhook integrations
        </Link>
        <Link
          href="/admin/students/qualifying-criteria"
          className="inline-flex items-center gap-2 px-4 py-2 rounded-t-lg text-sm font-medium bg-white border border-b-0 border-gray-200 text-primary-600 -mb-0.5"
        >
          <ListChecks size={16} />
          Qualifying criteria
        </Link>
      </nav>

      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <h2 className="text-2xl font-bold text-gray-900">Admission qualifying criteria</h2>
        <button
          onClick={openCreate}
          className="inline-flex items-center gap-2 px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700"
        >
          <Plus size={18} />
          Add criterion
        </button>
      </div>

      <p className="text-gray-600 text-sm">
        Define criteria the AI uses when assessing fit (e.g. program interest, GPA band, location). Separate from the public test inquiry form.
      </p>

      {loading ? (
        <div className="flex justify-center h-48 items-center">
          <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary-600" />
        </div>
      ) : criteria.length === 0 ? (
        <div className="bg-white rounded-xl shadow p-12 text-center">
          <h3 className="text-lg font-medium text-gray-900 mb-2">No criteria yet</h3>
          <p className="text-gray-500 mb-4">Add criteria such as email, message, country, solutions.</p>
          <button
            onClick={openCreate}
            className="inline-flex items-center gap-2 px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700"
          >
            <Plus size={18} />
            Add criterion
          </button>
        </div>
      ) : (
        <div className="bg-white rounded-xl shadow overflow-hidden">
          <table className="min-w-full divide-y divide-gray-200">
            <thead className="bg-gray-50">
              <tr>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Order</th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Key</th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Label</th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Type</th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Rule</th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Student field</th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Required</th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Active</th>
                <th className="px-6 py-3 text-right text-xs font-medium text-gray-500 uppercase tracking-wider">Actions</th>
              </tr>
            </thead>
            <tbody className="bg-white divide-y divide-gray-200">
              {criteria.map((c, index) => (
                <tr key={c.id} className="hover:bg-gray-50">
                  <td className="px-6 py-4 whitespace-nowrap">
                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        onClick={() => moveOrder(index, 'up')}
                        disabled={index === 0}
                        className="p-1 rounded hover:bg-gray-200 disabled:opacity-40 disabled:cursor-not-allowed"
                      >
                        <ChevronUp size={16} />
                      </button>
                      <button
                        type="button"
                        onClick={() => moveOrder(index, 'down')}
                        disabled={index === criteria.length - 1}
                        className="p-1 rounded hover:bg-gray-200 disabled:opacity-40 disabled:cursor-not-allowed"
                      >
                        <ChevronDown size={16} />
                      </button>
                      <span className="text-sm text-gray-500 w-6">{c.sort_order}</span>
                    </div>
                  </td>
                  <td className="px-6 py-4 whitespace-nowrap text-sm font-medium text-gray-900">{c.key}</td>
                  <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-900">{c.label}</td>
                  <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">{c.field_type}</td>
                  <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-600">{c.rule_type ?? 'include'}</td>
                  <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">{c.lead_field ?? '—'}</td>
                  <td className="px-6 py-4 whitespace-nowrap text-sm">{c.required ? 'Yes' : 'No'}</td>
                  <td className="px-6 py-4 whitespace-nowrap text-sm">{c.active ? 'Yes' : 'No'}</td>
                  <td className="px-6 py-4 whitespace-nowrap text-right text-sm font-medium">
                    <button
                      onClick={() => openEdit(c)}
                      className="text-primary-600 hover:text-primary-900 mr-3"
                      title="Edit"
                    >
                      <Pencil size={16} />
                    </button>
                    <button
                      onClick={() => handleDelete(c.id)}
                      className="text-red-600 hover:text-red-900"
                      title="Delete"
                    >
                      <Trash2 size={16} />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Add/Edit Modal */}
      {modalOpen && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50 p-4">
          <div className="bg-white rounded-xl shadow-xl max-w-4xl w-full max-h-[90vh] overflow-y-auto">
            <div className="p-6 border-b">
              <h3 className="text-lg font-bold text-gray-900">{editingId ? 'Edit criterion' : 'Add criterion'}</h3>
            </div>
            <form onSubmit={handleSubmit} className="p-6 space-y-4">
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Key (slug)</label>
                <input
                  type="text"
                  value={form.key}
                  onChange={(e) => setForm((f) => ({ ...f, key: e.target.value }))}
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
                  placeholder="e.g. email, country, solutions"
                  required
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Label</label>
                <input
                  type="text"
                  value={form.label}
                  onChange={(e) => setForm((f) => ({ ...f, label: e.target.value }))}
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
                  placeholder="e.g. Email, Country"
                  required
                />
                {(form.label.toLowerCase().includes('countries') || (form.key || '').toLowerCase().replace(/\s/g, '_').includes('countries')) && !form.label.toLowerCase().includes('excluded') && (
                  <p className="text-xs text-amber-600 mt-1">To treat these as excluded countries, add &quot;excluded&quot; to the label (e.g. &quot;Excluded countries&quot;) or set Rule type to exclude.</p>
                )}
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Field type</label>
                <select
                  value={form.field_type}
                  onChange={(e) => setForm((f) => ({ ...f, field_type: e.target.value }))}
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
                >
                  {FIELD_TYPES.map((t) => (
                    <option key={t} value={t}>
                      {t}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Rule type (qualification)</label>
                <select
                  value={form.rule_type ?? 'include'}
                  onChange={(e) => setForm((f) => ({ ...f, rule_type: e.target.value }))}
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
                >
                  {RULE_TYPES.map((t) => (
                    <option key={t} value={t}>
                      {t}
                    </option>
                  ))}
                </select>
                <p className="text-xs text-gray-500 mt-1">exclude: disqualify if value in options; include: disqualify if not in options; required: value must be present</p>
                <p className="text-xs text-gray-500 mt-1">For &quot;excluded countries&quot; behavior without setting rule type, use a label containing &quot;excluded&quot; (e.g. &quot;Excluded countries&quot;) and set options to the countries to exclude.</p>
              </div>
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">Student field (optional)</label>
                  <input
                    type="text"
                    value={form.lead_field ?? ''}
                    onChange={(e) => setForm((f) => ({ ...f, lead_field: e.target.value.trim() || undefined }))}
                    className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
                    placeholder="e.g. country, qa:email_type"
                  />
                  <p className="text-xs text-gray-500 mt-1">e.g. country, qa:email_type (from qualification_answers)</p>
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">Sort order</label>
                  <input
                    type="number"
                    min={0}
                    value={form.sort_order}
                    onChange={(e) => setForm((f) => ({ ...f, sort_order: parseInt(e.target.value, 10) || 0 }))}
                    className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
                  />
                </div>
              </div>
              {(form.field_type === 'select' || form.field_type === 'multiselect') && (
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">Options (comma or newline separated)</label>
                  <div className="grid grid-cols-2 gap-4 items-stretch">
                    <textarea
                      value={optionsInput}
                      onChange={(e) => {
                        setOptionsInput(e.target.value)
                        syncOptionsFromInput(e.target.value)
                      }}
                      className="w-full min-w-0 px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 min-h-[120px] resize-y whitespace-pre-wrap box-border"
                      rows={4}
                      placeholder="Option 1, Option 2&#10;Or one per line"
                    />
                    <div className="w-full min-w-0 rounded-lg bg-gray-50 border border-gray-200 p-3 min-h-[120px] box-border">
                      <span className="text-sm font-medium text-gray-700">Preview</span>
                      {parsedOptionsPreview.length > 0 ? (
                        <ul className="list-disc list-inside mt-1 space-y-0.5 text-sm text-gray-600">
                          {parsedOptionsPreview.map((opt, i) => (
                            <li key={i}>{opt}</li>
                          ))}
                        </ul>
                      ) : (
                        <p className="text-sm text-gray-400 mt-1 italic">Options will appear here</p>
                      )}
                    </div>
                  </div>
                </div>
              )}
              <div className="flex items-center gap-4">
                <label className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={form.required}
                    onChange={(e) => setForm((f) => ({ ...f, required: e.target.checked }))}
                    className="rounded border-gray-300"
                  />
                  <span className="text-sm text-gray-700">Required</span>
                </label>
                <label className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={form.active}
                    onChange={(e) => setForm((f) => ({ ...f, active: e.target.checked }))}
                    className="rounded border-gray-300"
                  />
                  <span className="text-sm text-gray-700">Active</span>
                </label>
              </div>
              <div className="flex justify-end gap-3 pt-4">
                <button type="button" onClick={closeModal} className="px-4 py-2 border border-gray-300 rounded-lg hover:bg-gray-50">
                  Cancel
                </button>
                <button type="submit" className="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700">
                  {editingId ? 'Update' : 'Create'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  )
}
