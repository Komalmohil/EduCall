'use client'

import { useState, useEffect } from 'react'
import Link from 'next/link'
import {
  Database,
  Plus,
  Edit2,
  Trash2,
  Search,
  RefreshCw,
  FileText,
  Globe,
  MessageSquare,
  ChevronRight,
  X,
  Loader2,
  CheckSquare,
  Square,
} from 'lucide-react'
import { formatDate } from '@/lib/formatDate'
import { getAdminHeaders } from '@/lib/api'

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

interface KnowledgeBase {
  id: string
  name: string
  description: string | null
  source_count: number
  total_chunks: number
  created_at: string | null
  updated_at: string | null
}

interface Source {
  id: string
  name: string
  type: string
  status: string
  chunk_count: number
}

// Modal Component
function Modal({ isOpen, onClose, title, children }: {
  isOpen: boolean
  onClose: () => void
  title: string
  children: React.ReactNode
}) {
  if (!isOpen) return null

  return (
    <div className="fixed inset-0 z-50 overflow-y-auto">
      <div className="flex min-h-full items-center justify-center p-4">
        <div className="fixed inset-0 bg-black/50" onClick={onClose} />
        <div className="relative bg-white rounded-xl shadow-xl max-w-lg w-full">
          <div className="border-b px-6 py-4 flex items-center justify-between">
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

export default function KnowledgeBasesPage() {
  const [knowledgeBases, setKnowledgeBases] = useState<KnowledgeBase[]>([])
  const [loading, setLoading] = useState(true)
  const [searchQuery, setSearchQuery] = useState('')
  const [showCreateModal, setShowCreateModal] = useState(false)
  const [showEditModal, setShowEditModal] = useState(false)
  const [showSourcesModal, setShowSourcesModal] = useState(false)
  const [editingKb, setEditingKb] = useState<KnowledgeBase | null>(null)
  const [viewingKb, setViewingKb] = useState<KnowledgeBase | null>(null)
  const [kbSources, setKbSources] = useState<Source[]>([])
  const [submitting, setSubmitting] = useState(false)

  // Form states
  const [formName, setFormName] = useState('')
  const [formDescription, setFormDescription] = useState('')

  useEffect(() => {
    loadKnowledgeBases()
  }, [])

  const loadKnowledgeBases = async () => {
    try {
      setLoading(true)
      const response = await fetch(`${API_URL}/api/knowledge/bases`, { headers: getAdminHeaders() })
      if (!response.ok) throw new Error('Failed to load knowledge bases')
      const data = await response.json()
      setKnowledgeBases(data.items || [])
    } catch (err) {
      console.error('Failed to load knowledge bases:', err)
    } finally {
      setLoading(false)
    }
  }

  const handleCreate = async () => {
    if (!formName.trim()) {
      alert('Please provide a name')
      return
    }
    const nameExists = knowledgeBases.some(
      kb => kb.name.trim().toLowerCase() === formName.trim().toLowerCase()
    )
    if (nameExists) {
      alert('A knowledge base with this name already exists. Please use a different name.')
      return
    }

    setSubmitting(true)
    try {
      const response = await fetch(`${API_URL}/api/knowledge/bases`, {
        method: 'POST',
        headers: { ...getAdminHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: formName.trim(),
          description: formDescription || null,
        }),
      })
      if (!response.ok) {
        const data = await response.json().catch(() => ({}))
        throw new Error(data.detail || 'Failed to create knowledge base')
      }
      const newKb = await response.json()
      setKnowledgeBases(prev => [newKb, ...prev])
      setShowCreateModal(false)
      setFormName('')
      setFormDescription('')
      await loadKnowledgeBases()
    } catch (err) {
      console.error('Failed to create knowledge base:', err)
      alert(err instanceof Error ? err.message : 'Failed to create knowledge base')
    } finally {
      setSubmitting(false)
    }
  }

  const handleUpdate = async () => {
    if (!editingKb || !formName.trim()) {
      alert('Please provide a name')
      return
    }

    setSubmitting(true)
    try {
      const response = await fetch(`${API_URL}/api/knowledge/bases/${editingKb.id}`, {
        method: 'PUT',
        headers: { ...getAdminHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: formName,
          description: formDescription || null,
        }),
      })
      if (!response.ok) {
        const data = await response.json().catch(() => ({}))
        throw new Error(data.detail || 'Failed to update knowledge base')
      }
      await loadKnowledgeBases()
      setShowEditModal(false)
      setEditingKb(null)
      setFormName('')
      setFormDescription('')
    } catch (err) {
      console.error('Failed to update knowledge base:', err)
      alert(err instanceof Error ? err.message : 'Failed to update knowledge base')
    } finally {
      setSubmitting(false)
    }
  }

  const handleDelete = async (kb: KnowledgeBase) => {
    if (!confirm(`Delete "${kb.name}" and all its sources? This cannot be undone.`)) return

    try {
      const response = await fetch(`${API_URL}/api/knowledge/bases/${kb.id}`, {
        method: 'DELETE',
        headers: getAdminHeaders(),
      })
      if (!response.ok) {
        const data = await response.json().catch(() => ({}))
        throw new Error(data.detail || 'Failed to delete knowledge base')
      }
      await loadKnowledgeBases()
    } catch (err) {
      console.error('Failed to delete knowledge base:', err)
      alert(err instanceof Error ? err.message : 'Failed to delete knowledge base')
    }
  }

  const handleViewSources = async (kb: KnowledgeBase) => {
    setViewingKb(kb)
    setShowSourcesModal(true)
    try {
      const response = await fetch(`${API_URL}/api/knowledge/bases/${kb.id}/sources`, { headers: getAdminHeaders() })
      if (response.ok) {
        const data = await response.json()
        setKbSources(data.items || [])
      }
    } catch (err) {
      console.error('Failed to load sources:', err)
    }
  }

  const openEditModal = (kb: KnowledgeBase) => {
    setEditingKb(kb)
    setFormName(kb.name)
    setFormDescription(kb.description || '')
    setShowEditModal(true)
  }

  const getTypeIcon = (type: string) => {
    switch (type) {
      case 'web_crawl':
        return <Globe size={16} className="text-blue-600" />
      case 'manual':
      case 'faq':
        return <MessageSquare size={16} className="text-purple-600" />
      default:
        return <FileText size={16} className="text-gray-600" />
    }
  }

  const filteredKbs = searchQuery
    ? knowledgeBases.filter(kb =>
        kb.name.toLowerCase().includes(searchQuery.toLowerCase()) ||
        kb.description?.toLowerCase().includes(searchQuery.toLowerCase())
      )
    : knowledgeBases

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-2xl font-bold text-gray-900">Knowledge Bases</h2>
          <p className="text-gray-500 mt-1">
            Organize your knowledge into separate bases that can be assigned to bots
          </p>
        </div>
        <div className="flex items-center gap-3">
          <button
            onClick={() => setShowCreateModal(true)}
            className="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 flex items-center gap-2"
          >
            <Plus size={18} />
            New Knowledge Base
          </button>
          <button
            onClick={loadKnowledgeBases}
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
            placeholder="Search knowledge bases..."
            className="w-full pl-10 pr-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
          />
        </div>
      </div>

      {/* Knowledge Bases Grid */}
      {loading ? (
        <div className="flex items-center justify-center h-64">
          <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary-600" />
        </div>
      ) : filteredKbs.length === 0 ? (
        <div className="bg-white rounded-xl shadow p-12 text-center">
          <div className="text-gray-400 mb-4">
            <Database size={48} className="mx-auto" />
          </div>
          <h3 className="text-lg font-medium text-gray-900 mb-2">No knowledge bases yet</h3>
          <p className="text-gray-500 mb-4">
            Create a knowledge base to start organizing your content for AI bots.
          </p>
          <button
            onClick={() => setShowCreateModal(true)}
            className="inline-flex px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700"
          >
            Create Your First Knowledge Base
          </button>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
          {filteredKbs.map((kb) => (
            <div
              key={kb.id}
              className="bg-white rounded-xl shadow hover:shadow-md transition-shadow"
            >
              <div className="p-6">
                <div className="flex items-start justify-between mb-3">
                  <div className="flex items-center gap-3">
                    <div className="w-10 h-10 bg-primary-100 rounded-lg flex items-center justify-center">
                      <Database size={20} className="text-primary-600" />
                    </div>
                    <div>
                      <h3 className="font-semibold text-gray-900">{kb.name}</h3>
                      <p className="text-sm text-gray-500">{kb.source_count} sources</p>
                    </div>
                  </div>
                </div>

                {kb.description && (
                  <p className="text-sm text-gray-600 mb-4 line-clamp-2">{kb.description}</p>
                )}

                <div className="flex items-center gap-4 text-sm text-gray-500 mb-4">
                  <span>{kb.total_chunks} chunks</span>
                  <span>Created {formatDate(kb.created_at)}</span>
                </div>

                <div className="flex items-center justify-between pt-4 border-t">
                  <Link
                    href={`/admin/knowledge-bases/${kb.id}/sources`}
                    className="text-sm text-primary-600 hover:text-primary-700 flex items-center gap-1"
                  >
                    Manage sources
                    <ChevronRight size={16} />
                  </Link>
                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => openEditModal(kb)}
                      className="p-1.5 text-gray-500 hover:text-gray-700 hover:bg-gray-100 rounded"
                      title="Edit"
                    >
                      <Edit2 size={16} />
                    </button>
                    <button
                      onClick={() => handleDelete(kb)}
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

      {/* Create Modal */}
      <Modal
        isOpen={showCreateModal}
        onClose={() => {
          setShowCreateModal(false)
          setFormName('')
          setFormDescription('')
        }}
        title="Create Knowledge Base"
      >
        <div className="space-y-4">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Name</label>
            <input
              type="text"
              value={formName}
              onChange={(e) => setFormName(e.target.value)}
              placeholder="e.g., Product Documentation"
              className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Description (optional)</label>
            <textarea
              value={formDescription}
              onChange={(e) => setFormDescription(e.target.value)}
              placeholder="What kind of content will this knowledge base contain?"
              rows={3}
              className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
            />
          </div>
          <div className="flex justify-end gap-3 pt-4">
            <button
              onClick={() => setShowCreateModal(false)}
              className="px-4 py-2 text-gray-700 hover:bg-gray-100 rounded-lg"
            >
              Cancel
            </button>
            <button
              onClick={handleCreate}
              disabled={submitting || !formName.trim()}
              className="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50 flex items-center gap-2"
            >
              {submitting && <Loader2 size={18} className="animate-spin" />}
              Create
            </button>
          </div>
        </div>
      </Modal>

      {/* Edit Modal */}
      <Modal
        isOpen={showEditModal}
        onClose={() => {
          setShowEditModal(false)
          setEditingKb(null)
          setFormName('')
          setFormDescription('')
        }}
        title="Edit Knowledge Base"
      >
        <div className="space-y-4">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Name</label>
            <input
              type="text"
              value={formName}
              onChange={(e) => setFormName(e.target.value)}
              className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Description</label>
            <textarea
              value={formDescription}
              onChange={(e) => setFormDescription(e.target.value)}
              rows={3}
              className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
            />
          </div>
          <div className="flex justify-end gap-3 pt-4">
            <button
              onClick={() => setShowEditModal(false)}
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

      {/* Sources Modal */}
      <Modal
        isOpen={showSourcesModal}
        onClose={() => {
          setShowSourcesModal(false)
          setViewingKb(null)
          setKbSources([])
        }}
        title={`Sources in "${viewingKb?.name || ''}"`}
      >
        <div className="space-y-4">
          {kbSources.length === 0 ? (
            <div className="text-center py-8">
              <FileText size={32} className="mx-auto text-gray-400 mb-2" />
              <p className="text-gray-500">No sources in this knowledge base yet.</p>
              <Link
                href="/admin/knowledge"
                className="inline-block mt-4 text-primary-600 hover:text-primary-700"
              >
                Go to Sources to add content
              </Link>
            </div>
          ) : (
            <div className="space-y-2 max-h-96 overflow-y-auto">
              {kbSources.map((source) => (
                <div
                  key={source.id}
                  className="flex items-center justify-between p-3 bg-gray-50 rounded-lg"
                >
                  <div className="flex items-center gap-3">
                    {getTypeIcon(source.type)}
                    <div>
                      <p className="font-medium text-gray-900">{source.name}</p>
                      <p className="text-xs text-gray-500">
                        {source.type.toUpperCase()} - {source.chunk_count} chunks
                      </p>
                    </div>
                  </div>
                  <span
                    className={`px-2 py-0.5 rounded text-xs font-medium ${
                      source.status === 'completed'
                        ? 'bg-green-100 text-green-700'
                        : source.status === 'failed'
                        ? 'bg-red-100 text-red-700'
                        : 'bg-yellow-100 text-yellow-700'
                    }`}
                  >
                    {source.status}
                  </span>
                </div>
              ))}
            </div>
          )}
          <div className="flex justify-end pt-4 border-t">
            <Link
              href="/admin/knowledge"
              className="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700"
            >
              Manage Sources
            </Link>
          </div>
        </div>
      </Modal>
    </div>
  )
}
