'use client'

import { useState, useEffect, useRef } from 'react'
import { useParams, useRouter } from 'next/navigation'
import Link from 'next/link'
import {
  Upload,
  Trash2,
  RefreshCw,
  Search,
  FileText,
  Globe,
  Check,
  X,
  Loader2,
  Plus,
  Link as LinkIcon,
  MessageSquare,
  Filter,
  Eye,
  Presentation,
  ChevronLeft,
  HelpCircle,
  RotateCcw,
  Edit2,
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
}

interface Source {
  id: string
  name: string
  type: string
  knowledge_base_id?: string
  original_filename?: string
  file_size?: number
  url?: string
  content?: string
  status: string
  error_message?: string
  metadata?: Record<string, unknown> & { faq_entries?: FAQEntry[]; max_depth?: number; max_pages?: number }
  tags?: string[]
  chunk_count: number
  created_at?: string
  updated_at?: string
  processed_at?: string
}

interface FAQEntry {
  question: string
  answer: string
}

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
        <div className="relative bg-white rounded-xl shadow-xl max-w-2xl w-full max-h-[90vh] overflow-y-auto">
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

function Tabs({ tabs, activeTab, onTabChange }: {
  tabs: { id: string; label: string; icon: React.ReactNode }[]
  activeTab: string
  onTabChange: (id: string) => void
}) {
  return (
    <div className="flex border-b border-gray-200 gap-1">
      {tabs.map((tab) => (
        <button
          key={tab.id}
          onClick={() => onTabChange(tab.id)}
          className={`flex items-center gap-2 px-4 py-3 text-sm font-medium border-b-2 -mb-px transition-colors ${activeTab === tab.id
              ? 'border-primary-600 text-primary-600'
              : 'border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300'
            }`}
        >
          {tab.icon}
          {tab.label}
        </button>
      ))}
    </div>
  )
}

export default function KnowledgeBaseSourcesPage() {
  const params = useParams()
  const router = useRouter()
  const kbId = params.id as string
  const [kb, setKb] = useState<KnowledgeBase | null>(null)
  const [sources, setSources] = useState<Source[]>([])
  const [loading, setLoading] = useState(true)
  const [searchQuery, setSearchQuery] = useState('')
  const [filterType, setFilterType] = useState<string>('all')
  const [filterStatus, setFilterStatus] = useState<string>('all')
  const [showAddModal, setShowAddModal] = useState(false)
  const [addModalTab, setAddModalTab] = useState('upload')
  const [showViewModal, setShowViewModal] = useState(false)
  const [viewingSource, setViewingSource] = useState<Source | null>(null)
  const [viewChunks, setViewChunks] = useState<{ id: string; content: string }[]>([])
  const [submitting, setSubmitting] = useState(false)
  const [uploading, setUploading] = useState(false)
  const fileInputRef = useRef<HTMLInputElement>(null)

  const [editingSource, setEditingSource] = useState<Source | null>(null)
  const [editLoading, setEditLoading] = useState(false)
  const [editSaving, setEditSaving] = useState(false)
  const [syncingSourceId, setSyncingSourceId] = useState<string | null>(null)
  const [editFaqName, setEditFaqName] = useState('')
  const [editFaqEntries, setEditFaqEntries] = useState<FAQEntry[]>([])
  const [editManualName, setEditManualName] = useState('')
  const [editManualContent, setEditManualContent] = useState('')
  const [editManualTags, setEditManualTags] = useState('')
  const [editWebName, setEditWebName] = useState('')
  const [editWebUrl, setEditWebUrl] = useState('')
  const [editWebMaxDepth, setEditWebMaxDepth] = useState(1)
  const [editWebMaxPages, setEditWebMaxPages] = useState(20)
  const [editDocName, setEditDocName] = useState('')

  const [webUrl, setWebUrl] = useState('')
  const [webName, setWebName] = useState('')
  const [webMaxDepth, setWebMaxDepth] = useState(1)
  const [webMaxPages, setWebMaxPages] = useState(20)
  const [manualName, setManualName] = useState('')
  const [manualContent, setManualContent] = useState('')
  const [manualTags, setManualTags] = useState('')
  const [faqName, setFaqName] = useState('')
  const [faqEntries, setFaqEntries] = useState<FAQEntry[]>([{ question: '', answer: '' }])

  useEffect(() => {
    loadData()
  }, [kbId])

  const loadData = async () => {
    try {
      setLoading(true)
      const [kbRes, sourcesRes] = await Promise.all([
        fetch(`${API_URL}/api/knowledge/bases/${kbId}`, { headers: getAdminHeaders() }),
        fetch(`${API_URL}/api/knowledge/bases/${kbId}/sources`, { headers: getAdminHeaders() }),
      ])
      if (!kbRes.ok) {
        if (kbRes.status === 404) router.push('/admin/knowledge-bases')
        return
      }
      if (!sourcesRes.ok) return
      const kbData = await kbRes.json()
      const sourcesData = await sourcesRes.json()
      setKb(kbData)
      setSources(sourcesData.items || [])
    } catch (err) {
      console.error('Failed to load:', err)
    } finally {
      setLoading(false)
    }
  }

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = e.target.files
    if (!files?.length) return
    setUploading(true)
    try {
      for (const file of Array.from(files)) {
        const formData = new FormData()
        formData.append('file', file)
        const response = await fetch(`${API_URL}/api/knowledge/bases/${kbId}/sources/upload`, {
          headers: getAdminHeaders(),
          method: 'POST',
          body: formData,
        })
        if (!response.ok) {
          let errorMessage = 'Upload failed'

          try {
            const errorData = await response.json()
            if (errorData?.detail) {
              errorMessage = errorData.detail
            }
          } catch {
            errorMessage = "Please try again Later"
          }
          throw new Error(errorMessage)
        }
      }

      await loadData()
      setShowAddModal(false)
    } catch (err: any) {
      console.error(err)
      alert(err.message || 'Failed to upload file')
    } finally {
      setUploading(false)
      if (fileInputRef.current) fileInputRef.current.value = ''
    }
  }

  const handleAddWebCrawl = async () => {
    if (!webUrl.trim() || !webName.trim()) {
      alert('Please provide both a name and URL')
      return
    }
    setSubmitting(true)
    try {
      const response = await fetch(`${API_URL}/api/knowledge/bases/${kbId}/sources/crawl`, {
        method: 'POST',
        headers: { ...getAdminHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: webName,
          url: webUrl,
          max_depth: webMaxDepth,
          max_pages: webMaxPages,
        }),
      })
      if (!response.ok) throw new Error('Failed to add web source')
      await loadData()
      setShowAddModal(false)
      setWebUrl('')
      setWebName('')
      setWebMaxDepth(1)
      setWebMaxPages(20)
    } catch (err) {
      console.error(err)
      alert('Failed to add web source')
    } finally {
      setSubmitting(false)
    }
  }

  const handleAddManualText = async () => {
    if (!manualName.trim() || !manualContent.trim()) {
      alert('Please provide both a name and content')
      return
    }
    setSubmitting(true)
    try {
      const tags = manualTags.split(',').map(t => t.trim()).filter(Boolean)
      const response = await fetch(`${API_URL}/api/knowledge/bases/${kbId}/sources/manual`, {
        method: 'POST',
        headers: { ...getAdminHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: manualName, content: manualContent, tags }),
      })
      if (!response.ok) throw new Error('Failed to add manual text')
      await loadData()
      setShowAddModal(false)
      setManualName('')
      setManualContent('')
      setManualTags('')
    } catch (err) {
      console.error(err)
      alert('Failed to add manual text')
    } finally {
      setSubmitting(false)
    }
  }

  const handleAddFaq = async () => {
    const entries = faqEntries.filter(e => e.question.trim() || e.answer.trim())
    if (!faqName.trim() || entries.length === 0) {
      alert('Please provide a name and at least one question & answer')
      return
    }
    setSubmitting(true)
    try {
      const response = await fetch(`${API_URL}/api/knowledge/bases/${kbId}/sources/faq`, {
        method: 'POST',
        headers: { ...getAdminHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: faqName,
          entries: entries.map(e => ({ question: e.question.trim(), answer: e.answer.trim() })),
        }),
      })
      if (!response.ok) throw new Error('Failed to add FAQ')
      await loadData()
      setShowAddModal(false)
      setFaqName('')
      setFaqEntries([{ question: '', answer: '' }])
    } catch (err) {
      console.error(err)
      alert('Failed to add FAQ')
    } finally {
      setSubmitting(false)
    }
  }

  const addFaqRow = () => setFaqEntries(prev => [...prev, { question: '', answer: '' }])
  const removeFaqRow = (i: number) => setFaqEntries(prev => prev.filter((_, idx) => idx !== i))
  const updateFaqEntry = (i: number, field: 'question' | 'answer', value: string) => {
    setFaqEntries(prev => prev.map((e, idx) => idx === i ? { ...e, [field]: value } : e))
  }

  const handleDelete = async (sourceId: string) => {
    if (!confirm('Delete this source? This cannot be undone.')) return
    try {
      const response = await fetch(`${API_URL}/api/knowledge/bases/${kbId}/sources/${sourceId}`, { method: 'DELETE', headers: getAdminHeaders() })
      if (!response.ok) throw new Error('Delete failed')
      await loadData()
    } catch (err) {
      console.error(err)
      alert('Failed to delete source')
    }
  }

  const handleSync = async (sourceId: string) => {
    try {
      const response = await fetch(`${API_URL}/api/knowledge/bases/${kbId}/sources/${sourceId}/sync`, { method: 'POST', headers: getAdminHeaders() })
      if (!response.ok) throw new Error('Sync failed')
      await loadData()
    } catch (err) {
      console.error(err)
      alert('Failed to sync source')
    }
  }

  const handleViewSource = async (source: Source) => {
    setViewingSource(source)
    setShowViewModal(true)
    try {
      const response = await fetch(`${API_URL}/api/kb/sources/${source.id}/chunks`, { headers: getAdminHeaders() })
      if (response.ok) {
        const chunks = await response.json()
        setViewChunks(chunks)
      }
    } catch {
      setViewChunks([])
    }
  }

  const openEditModal = async (source: Source) => {
    setEditingSource(source)
    setEditLoading(true)
    try {
      const response = await fetch(`${API_URL}/api/knowledge/bases/${kbId}/sources/${source.id}`, { headers: getAdminHeaders() })
      if (!response.ok) throw new Error('Failed to load source')
      const full: Source = await response.json()
      setEditingSource(full)
      if (full.type === 'faq') {
        const entries = (full.metadata?.faq_entries as FAQEntry[] | undefined) || []
        setEditFaqName(full.name)
        setEditFaqEntries(entries.length ? entries.map(e => ({ question: e.question || '', answer: e.answer || '' })) : [{ question: '', answer: '' }])
      } else if (full.type === 'manual') {
        setEditManualName(full.name)
        setEditManualContent(full.content || '')
        setEditManualTags(Array.isArray(full.tags) ? full.tags.join(', ') : '')
      } else if (full.type === 'web_crawl') {
        setEditWebName(full.name)
        setEditWebUrl(full.url || '')
        setEditWebMaxDepth(typeof full.metadata?.max_depth === 'number' ? full.metadata.max_depth : 1)
        setEditWebMaxPages(typeof full.metadata?.max_pages === 'number' ? full.metadata.max_pages : 20)
      } else {
        setEditDocName(full.name)
      }
    } catch (err) {
      console.error(err)
      alert('Failed to load source for editing')
      setEditingSource(null)
    } finally {
      setEditLoading(false)
    }
  }

  const closeEditModal = () => {
    setEditingSource(null)
    setEditFaqName('')
    setEditFaqEntries([])
    setEditManualName('')
    setEditManualContent('')
    setEditManualTags('')
    setEditWebName('')
    setEditWebUrl('')
    setEditWebMaxDepth(1)
    setEditWebMaxPages(20)
    setEditDocName('')
  }

  const handleSaveFaq = async () => {
    if (!editingSource) return
    const entries = editFaqEntries.filter(e => e.question.trim() || e.answer.trim())
    if (!editFaqName.trim() || entries.length === 0) {
      alert('Please provide a name and at least one question & answer')
      return
    }
    setEditSaving(true)
    try {
      const response = await fetch(`${API_URL}/api/knowledge/bases/${kbId}/sources/${editingSource.id}/faq`, {
        method: 'PUT',
        headers: { ...getAdminHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: editFaqName.trim(),
          entries: entries.map(e => ({ question: e.question.trim(), answer: e.answer.trim() })),
        }),
      })
      if (!response.ok) throw new Error('Failed to update FAQ')
      await loadData()
      closeEditModal()
    } catch (err) {
      console.error(err)
      alert('Failed to update FAQ')
    } finally {
      setEditSaving(false)
    }
  }

  const handleSaveManual = async () => {
    if (!editingSource) return
    if (!editManualName.trim() || !editManualContent.trim()) {
      alert('Please provide name and content')
      return
    }
    setEditSaving(true)
    try {
      const tags = editManualTags.split(',').map(t => t.trim()).filter(Boolean)
      const response = await fetch(`${API_URL}/api/knowledge/bases/${kbId}/sources/${editingSource.id}/manual`, {
        method: 'PUT',
        headers: { ...getAdminHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: editManualName.trim(), content: editManualContent.trim(), tags }),
      })
      if (!response.ok) throw new Error('Failed to update manual text')
      await loadData()
      closeEditModal()
    } catch (err) {
      console.error(err)
      alert('Failed to update manual text')
    } finally {
      setEditSaving(false)
    }
  }

  const handleSaveWeb = async () => {
    if (!editingSource) return
    if (!editWebName.trim() || !editWebUrl.trim()) {
      alert('Please provide name and URL')
      return
    }
    setEditSaving(true)
    try {
      const response = await fetch(`${API_URL}/api/knowledge/bases/${kbId}/sources/${editingSource.id}/crawl`, {
        method: 'PUT',
        headers: { ...getAdminHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: editWebName.trim(),
          url: editWebUrl.trim(),
          max_depth: editWebMaxDepth,
          max_pages: editWebMaxPages,
        }),
      })
      if (!response.ok) throw new Error('Failed to update web source')
      await loadData()
      closeEditModal()
    } catch (err) {
      console.error(err)
      alert('Failed to update web source')
    } finally {
      setEditSaving(false)
    }
  }

  const handleSaveDocName = async () => {
    if (!editingSource) return
    if (!editDocName.trim()) {
      alert('Please provide a name')
      return
    }
    setEditSaving(true)
    try {
      const response = await fetch(`${API_URL}/api/knowledge/bases/${kbId}/sources/${editingSource.id}`, {
        method: 'PATCH',
        headers: { ...getAdminHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: editDocName.trim() }),
      })
      if (!response.ok) throw new Error('Failed to update source name')
      await loadData()
      closeEditModal()
    } catch (err) {
      console.error(err)
      alert('Failed to update source name')
    } finally {
      setEditSaving(false)
    }
  }

  const handleSyncFromModal = async (sourceId: string) => {
    setSyncingSourceId(sourceId)
    try {
      const response = await fetch(`${API_URL}/api/knowledge/bases/${kbId}/sources/${sourceId}/sync`, { method: 'POST', headers: getAdminHeaders() })
      if (!response.ok) throw new Error('Sync failed')
      await loadData()
    } catch (err) {
      console.error(err)
      alert('Failed to sync source')
    } finally {
      setSyncingSourceId(null)
    }
  }

  const addEditFaqRow = () => setEditFaqEntries(prev => [...prev, { question: '', answer: '' }])
  const removeEditFaqRow = (i: number) => setEditFaqEntries(prev => prev.filter((_, idx) => idx !== i))
  const updateEditFaqEntry = (i: number, field: 'question' | 'answer', value: string) => {
    setEditFaqEntries(prev => prev.map((e, idx) => idx === i ? { ...e, [field]: value } : e))
  }

  const getStatusIcon = (status: string) => {
    switch (status) {
      case 'completed': return <Check size={16} className="text-green-600" />
      case 'processing': return <Loader2 size={16} className="text-yellow-600 animate-spin" />
      case 'failed': return <X size={16} className="text-red-600" />
      default: return <Loader2 size={16} className="text-gray-400" />
    }
  }

  const getTypeIcon = (type: string) => {
    switch (type) {
      case 'web_crawl': return <Globe size={20} className="text-blue-600" />
      case 'manual': return <MessageSquare size={20} className="text-purple-600" />
      case 'faq': return <HelpCircle size={20} className="text-amber-600" />
      case 'pptx': return <Presentation size={20} className="text-orange-600" />
      default: return <FileText size={20} className="text-gray-600" />
    }
  }

  const getTypeLabel = (type: string) => {
    switch (type) {
      case 'web_crawl': return 'Web Page'
      case 'manual': return 'Manual'
      case 'faq': return 'FAQ'
      case 'pptx': return 'PowerPoint'
      default: return type.toUpperCase()
    }
  }

  const filteredSources = sources.filter(s => {
    if (filterType !== 'all' && s.type !== filterType) return false
    if (filterStatus !== 'all' && s.status !== filterStatus) return false
    if (searchQuery) {
      const q = searchQuery.toLowerCase()
      if (!s.name.toLowerCase().includes(q) && !(s.url || '').toLowerCase().includes(q)) return false
    }
    return true
  })

  const typeOptions = ['all', ...Array.from(new Set(sources.map(s => s.type)))]

  if (loading && !kb) {
    return (
      <div className="flex items-center justify-center h-64">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary-600" />
      </div>
    )
  }

  if (!kb) return null

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-4">
        <Link
          href="/admin/knowledge-bases"
          className="p-2 text-gray-600 hover:bg-gray-100 rounded-lg"
          title="Back to Knowledge Bases"
        >
          <ChevronLeft size={20} />
        </Link>
        <div className="flex-1">
          <h2 className="text-2xl font-bold text-gray-900">{kb.name}</h2>
          <p className="text-gray-500 mt-0.5">
            Sources for this knowledge base · {kb.source_count} sources, {kb.total_chunks} chunks
          </p>
        </div>
        <div className="flex items-center gap-3">
          <button
            onClick={() => setShowAddModal(true)}
            className="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 flex items-center gap-2"
          >
            <Plus size={18} />
            Add Source
          </button>
          <button onClick={loadData} className="p-2 text-gray-600 hover:bg-gray-100 rounded-lg" title="Refresh">
            <RefreshCw size={20} />
          </button>
        </div>
      </div>

      <div className="grid grid-cols-4 gap-4">
        <div className="bg-white rounded-xl shadow p-4">
          <div className="text-sm text-gray-500">Total Sources</div>
          <div className="text-2xl font-bold text-gray-900">{sources.length}</div>
        </div>
        <div className="bg-white rounded-xl shadow p-4">
          <div className="text-sm text-gray-500">Documents</div>
          <div className="text-2xl font-bold text-gray-900">
            {sources.filter(s => !['web_crawl', 'manual', 'faq'].includes(s.type)).length}
          </div>
        </div>
        <div className="bg-white rounded-xl shadow p-4">
          <div className="text-sm text-gray-500">Web &amp; Manual</div>
          <div className="text-2xl font-bold text-gray-900">
            {sources.filter(s => ['web_crawl', 'manual'].includes(s.type)).length}
          </div>
        </div>
        <div className="bg-white rounded-xl shadow p-4">
          <div className="text-sm text-gray-500">FAQs</div>
          <div className="text-2xl font-bold text-gray-900">
            {sources.filter(s => s.type === 'faq').length}
          </div>
        </div>
      </div>

      <div className="bg-white rounded-xl shadow p-4 flex flex-wrap items-center gap-4">
        <div className="flex-1 min-w-[200px] relative">
          <Search size={18} className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search sources..."
            className="w-full pl-10 pr-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500"
          />
        </div>
        <div className="flex items-center gap-2">
          <Filter size={18} className="text-gray-400" />
          <select
            value={filterType}
            onChange={(e) => setFilterType(e.target.value)}
            className="border border-gray-300 rounded-lg px-3 py-1.5 text-sm"
          >
            <option value="all">All Types</option>
            {typeOptions.filter(t => t !== 'all').map(t => (
              <option key={t} value={t}>{getTypeLabel(t)}</option>
            ))}
          </select>
          <select
            value={filterStatus}
            onChange={(e) => setFilterStatus(e.target.value)}
            className="border border-gray-300 rounded-lg px-3 py-1.5 text-sm"
          >
            <option value="all">All Status</option>
            <option value="completed">Completed</option>
            <option value="processing">Processing</option>
            <option value="pending">Pending</option>
            <option value="failed">Failed</option>
          </select>
        </div>
      </div>

      {filteredSources.length === 0 ? (
        <div className="bg-white rounded-xl shadow p-12 text-center">
          <FileText size={48} className="mx-auto text-gray-400 mb-4" />
          <h3 className="text-lg font-medium text-gray-900 mb-2">No sources yet</h3>
          <p className="text-gray-500 mb-4">
            Add documents, web pages, manual content, or FAQs to this knowledge base.
          </p>
          <button
            onClick={() => setShowAddModal(true)}
            className="inline-flex px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700"
          >
            Add Your First Source
          </button>
        </div>
      ) : (
        <div className="bg-white rounded-xl shadow overflow-hidden">
          <table className="min-w-full divide-y divide-gray-200">
            <thead className="bg-gray-50">
              <tr>
                <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Source</th>
                <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Type</th>
                <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Status</th>
                <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Chunks</th>
                <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Updated</th>
                <th className="px-4 py-3 text-right text-xs font-medium text-gray-500 uppercase">Actions</th>
              </tr>
            </thead>
            <tbody className="bg-white divide-y divide-gray-200">
              {filteredSources.map((source) => (
                <tr key={source.id} className="hover:bg-gray-50">
                  <td className="px-4 py-4">
                    <div className="flex items-center gap-3">
                      {getTypeIcon(source.type)}
                      <div>
                        <div className="font-medium text-gray-900">{source.name}</div>
                        {source.url && <div className="text-xs text-gray-500 truncate max-w-xs">{source.url}</div>}
                      </div>
                    </div>
                  </td>
                  <td className="px-4 py-4">
                    <span className="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium bg-gray-100 text-gray-700">
                      {getTypeLabel(source.type)}
                    </span>
                  </td>
                  <td className="px-4 py-4">
                    <div className="flex items-center gap-2">
                      {getStatusIcon(source.status)}
                      <span className="text-sm capitalize">{source.status}</span>
                    </div>
                    {source.error_message && (
                      <div className="text-xs text-red-600 truncate max-w-xs" title={source.error_message}>
                        {source.error_message}
                      </div>
                    )}
                  </td>
                  <td className="px-4 py-4 text-sm text-gray-900">{source.chunk_count}</td>
                  <td className="px-4 py-4 text-sm text-gray-500">{formatDate(source.processed_at || source.updated_at || source.created_at)}</td>
                  <td className="px-4 py-4 text-right">
                    <div className="flex items-center justify-end gap-2">
                      <button
                        onClick={() => handleViewSource(source)}
                        className="p-1.5 text-gray-500 hover:bg-gray-100 rounded"
                        title="View chunks"
                      >
                        <Eye size={16} />
                      </button>
                      <button
                        onClick={() => openEditModal(source)}
                        className="p-1.5 text-gray-500 hover:bg-gray-100 rounded"
                        title="Edit"
                      >
                        <Edit2 size={16} />
                      </button>
                      {['web_crawl', 'manual', 'faq'].includes(source.type) && (
                        <button
                          onClick={() => handleSync(source.id)}
                          className="p-1.5 text-blue-600 hover:bg-blue-50 rounded"
                          title="Sync to vector DB"
                        >
                          <RotateCcw size={16} />
                        </button>
                      )}
                      <button
                        onClick={() => handleDelete(source.id)}
                        className="p-1.5 text-red-600 hover:bg-red-50 rounded"
                        title="Delete"
                      >
                        <Trash2 size={16} />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <Modal isOpen={showAddModal} onClose={() => setShowAddModal(false)} title="Add Source">
        <Tabs
          tabs={[
            { id: 'upload', label: 'Upload File', icon: <Upload size={16} /> },
            { id: 'web', label: 'Web URL', icon: <LinkIcon size={16} /> },
            { id: 'manual', label: 'Manual Text', icon: <MessageSquare size={16} /> },
            { id: 'faq', label: 'FAQ', icon: <HelpCircle size={16} /> },
          ]}
          activeTab={addModalTab}
          onTabChange={setAddModalTab}
        />

        <div className="mt-6">
          {addModalTab === 'upload' && (
            <div>
              <p className="text-sm text-gray-600 mb-4">Upload PDF, DOCX, TXT, Markdown or PPTX as file.</p>
              <div
                className="border-2 border-dashed border-gray-300 rounded-lg p-8 text-center hover:border-primary-400 cursor-pointer"
                onClick={() => fileInputRef.current?.click()}
              >
                {uploading ? (
                  <Loader2 size={32} className="mx-auto text-primary-600 animate-spin mb-2" />
                ) : (
                  <Upload size={32} className="mx-auto text-gray-400 mb-2" />
                )}
                <p className="text-gray-600">{uploading ? 'Uploading...' : 'Click to select files'}</p>
              </div>
              <input ref={fileInputRef} type="file" accept=".pdf,.docx,.txt,.md,.markdown,.pptx" multiple onChange={handleUpload} className="hidden" />
            </div>
          )}

          {addModalTab === 'web' && (
            <div className="space-y-4">
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Name</label>
                <input type="text" value={webName} onChange={(e) => setWebName(e.target.value)} placeholder="e.g., Company Website" className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500" />
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">URL</label>
                <input type="url" value={webUrl} onChange={(e) => setWebUrl(e.target.value)} placeholder="https://example.com" className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500" />
              </div>
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">Depth (0–3)</label>
                  <select value={webMaxDepth} onChange={(e) => setWebMaxDepth(Number(e.target.value))} className="w-full px-3 py-2 border border-gray-300 rounded-lg">
                    <option value={0}>0 – Single page</option>
                    <option value={1}>1</option>
                    <option value={2}>2</option>
                    <option value={3}>3</option>
                  </select>
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">Max pages</label>
                  <input type="number" min={1} max={100} value={webMaxPages} onChange={(e) => setWebMaxPages(Math.min(100, Math.max(1, Number(e.target.value))))} className="w-full px-3 py-2 border border-gray-300 rounded-lg" />
                </div>
              </div>
              <button onClick={handleAddWebCrawl} disabled={submitting || !webUrl || !webName} className="w-full px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50 flex items-center justify-center gap-2">
                {submitting ? <Loader2 size={18} className="animate-spin" /> : <Globe size={18} />}
                {submitting ? 'Starting...' : 'Start Crawling'}
              </button>
            </div>
          )}

          {addModalTab === 'manual' && (
            <div className="space-y-4">
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Name</label>
                <input type="text" value={manualName} onChange={(e) => setManualName(e.target.value)} placeholder="e.g., Pricing FAQ" className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500" />
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Content</label>
                <textarea value={manualContent} onChange={(e) => setManualContent(e.target.value)} placeholder="Paste or type content..." rows={6} className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500" />
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Tags (optional)</label>
                <input type="text" value={manualTags} onChange={(e) => setManualTags(e.target.value)} placeholder="comma-separated" className="w-full px-3 py-2 border border-gray-300 rounded-lg" />
              </div>
              <button onClick={handleAddManualText} disabled={submitting || !manualName || !manualContent} className="w-full px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50 flex items-center justify-center gap-2">
                {submitting ? <Loader2 size={18} className="animate-spin" /> : null}
                Add Content
              </button>
            </div>
          )}

          {addModalTab === 'faq' && (
            <div className="space-y-4">
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">FAQ set name</label>
                <input type="text" value={faqName} onChange={(e) => setFaqName(e.target.value)} placeholder="e.g., Product FAQ" className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500" />
              </div>
              <div>
                <div className="flex items-center justify-between mb-2">
                  <label className="block text-sm font-medium text-gray-700">Questions &amp; Answers</label>
                  <button type="button" onClick={addFaqRow} className="text-sm text-primary-600 hover:underline flex items-center gap-1">
                    <Plus size={14} /> Add row
                  </button>
                </div>
                <div className="space-y-3 max-h-64 overflow-y-auto">
                  {faqEntries.map((entry, i) => (
                    <div key={i} className="p-3 border border-gray-200 rounded-lg space-y-2">
                      <div className="flex justify-between">
                        <span className="text-xs text-gray-500">#{i + 1}</span>
                        {faqEntries.length > 1 && (
                          <button type="button" onClick={() => removeFaqRow(i)} className="text-red-600 hover:bg-red-50 rounded p-0.5">
                            <X size={14} />
                          </button>
                        )}
                      </div>
                      <input
                        type="text"
                        value={entry.question}
                        onChange={(e) => updateFaqEntry(i, 'question', e.target.value)}
                        placeholder="Question"
                        className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm"
                      />
                      <textarea
                        value={entry.answer}
                        onChange={(e) => updateFaqEntry(i, 'answer', e.target.value)}
                        placeholder="Answer"
                        rows={2}
                        className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm"
                      />
                    </div>
                  ))}
                </div>
              </div>
              <button onClick={handleAddFaq} disabled={submitting || !faqName.trim() || !faqEntries.some(e => e.question.trim() || e.answer.trim())} className="w-full px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50 flex items-center justify-center gap-2">
                {submitting ? <Loader2 size={18} className="animate-spin" /> : <HelpCircle size={18} />}
                Add FAQ
              </button>
            </div>
          )}
        </div>
      </Modal>

      <Modal
        isOpen={showViewModal}
        onClose={() => { setShowViewModal(false); setViewingSource(null); setViewChunks([]) }}
        title={viewingSource?.name || 'Source'}
      >
        {viewingSource && (
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-4 text-sm">
              <div><span className="text-gray-500">Type</span><p className="font-medium">{getTypeLabel(viewingSource.type)}</p></div>
              <div><span className="text-gray-500">Status</span><p className="font-medium capitalize">{viewingSource.status}</p></div>
              <div><span className="text-gray-500">Chunks</span><p className="font-medium">{viewingSource.chunk_count}</p></div>
            </div>
            {viewChunks.length > 0 && (
              <div>
                <h4 className="text-sm font-medium text-gray-700 mb-2">Chunks ({viewChunks.length})</h4>
                <div className="space-y-2 max-h-64 overflow-y-auto">
                  {viewChunks.map((chunk: { id: string; content: string }, idx: number) => (
                    <div key={chunk.id} className="p-3 bg-gray-50 rounded-lg text-sm">
                      <div className="text-xs text-gray-400 mb-1">Chunk {idx + 1}</div>
                      <p className="text-gray-700 line-clamp-3">{chunk.content}</p>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </Modal>

      <Modal
        isOpen={!!editingSource}
        onClose={closeEditModal}
        title={editLoading ? 'Loading...' : `Edit ${editingSource ? getTypeLabel(editingSource.type) : ''}`}
      >
        {editLoading ? (
          <div className="flex items-center justify-center py-12">
            <Loader2 size={32} className="text-primary-600 animate-spin" />
          </div>
        ) : editingSource && editingSource.type === 'faq' ? (
          <div className="space-y-4">
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">FAQ set name</label>
              <input type="text" value={editFaqName} onChange={(e) => setEditFaqName(e.target.value)} placeholder="e.g., Product FAQ" className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500" />
            </div>
            <div>
              <div className="flex items-center justify-between mb-2">
                <label className="block text-sm font-medium text-gray-700">Questions &amp; Answers</label>
                <button type="button" onClick={addEditFaqRow} className="text-sm text-primary-600 hover:underline flex items-center gap-1">
                  <Plus size={14} /> Add row
                </button>
              </div>
              <div className="space-y-3 max-h-64 overflow-y-auto">
                {editFaqEntries.map((entry, i) => (
                  <div key={i} className="p-3 border border-gray-200 rounded-lg space-y-2">
                    <div className="flex justify-between">
                      <span className="text-xs text-gray-500">#{i + 1}</span>
                      {editFaqEntries.length > 1 && (
                        <button type="button" onClick={() => removeEditFaqRow(i)} className="text-red-600 hover:bg-red-50 rounded p-0.5">
                          <X size={14} />
                        </button>
                      )}
                    </div>
                    <input type="text" value={entry.question} onChange={(e) => updateEditFaqEntry(i, 'question', e.target.value)} placeholder="Question" className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm" />
                    <textarea value={entry.answer} onChange={(e) => updateEditFaqEntry(i, 'answer', e.target.value)} placeholder="Answer" rows={2} className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm" />
                  </div>
                ))}
              </div>
            </div>
            <div className="flex items-center gap-3 pt-2">
              <button onClick={handleSaveFaq} disabled={editSaving || !editFaqName.trim() || !editFaqEntries.some(e => e.question.trim() || e.answer.trim())} className="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50 flex items-center gap-2">
                {editSaving ? <Loader2 size={18} className="animate-spin" /> : <Check size={18} />}
                Save &amp; re-ingest
              </button>
              <button onClick={() => editingSource && handleSyncFromModal(editingSource.id)} disabled={!!syncingSourceId} className="px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:opacity-50 flex items-center gap-2" title="Sync to vector DB">
                {syncingSourceId === editingSource?.id ? <Loader2 size={18} className="animate-spin" /> : <RotateCcw size={18} />}
                Sync
              </button>
            </div>
          </div>
        ) : editingSource && editingSource.type === 'manual' ? (
          <div className="space-y-4">
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Name</label>
              <input type="text" value={editManualName} onChange={(e) => setEditManualName(e.target.value)} className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500" />
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Content</label>
              <textarea value={editManualContent} onChange={(e) => setEditManualContent(e.target.value)} rows={6} className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500" />
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Tags (comma-separated)</label>
              <input type="text" value={editManualTags} onChange={(e) => setEditManualTags(e.target.value)} className="w-full px-3 py-2 border border-gray-300 rounded-lg" />
            </div>
            <div className="flex items-center gap-3 pt-2">
              <button onClick={handleSaveManual} disabled={editSaving || !editManualName.trim() || !editManualContent.trim()} className="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50 flex items-center gap-2">
                {editSaving ? <Loader2 size={18} className="animate-spin" /> : <Check size={18} />}
                Save &amp; re-ingest
              </button>
              <button onClick={() => editingSource && handleSyncFromModal(editingSource.id)} disabled={!!syncingSourceId} className="px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:opacity-50 flex items-center gap-2" title="Sync to vector DB">
                {syncingSourceId === editingSource?.id ? <Loader2 size={18} className="animate-spin" /> : <RotateCcw size={18} />}
                Sync
              </button>
            </div>
          </div>
        ) : editingSource && editingSource.type === 'web_crawl' ? (
          <div className="space-y-4">
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Name</label>
              <input type="text" value={editWebName} onChange={(e) => setEditWebName(e.target.value)} className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500" />
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">URL</label>
              <input type="url" value={editWebUrl} onChange={(e) => setEditWebUrl(e.target.value)} className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500" />
            </div>
            <div className="grid grid-cols-2 gap-4">
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Depth (0–3)</label>
                <select value={editWebMaxDepth} onChange={(e) => setEditWebMaxDepth(Number(e.target.value))} className="w-full px-3 py-2 border border-gray-300 rounded-lg">
                  <option value={0}>0 – Single page</option>
                  <option value={1}>1</option>
                  <option value={2}>2</option>
                  <option value={3}>3</option>
                </select>
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Max pages</label>
                <input type="number" min={1} max={100} value={editWebMaxPages} onChange={(e) => setEditWebMaxPages(Math.min(100, Math.max(1, Number(e.target.value))))} className="w-full px-3 py-2 border border-gray-300 rounded-lg" />
              </div>
            </div>
            <div className="flex items-center gap-3 pt-2">
              <button onClick={handleSaveWeb} disabled={editSaving || !editWebName.trim() || !editWebUrl.trim()} className="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50 flex items-center gap-2">
                {editSaving ? <Loader2 size={18} className="animate-spin" /> : <Check size={18} />}
                Save settings
              </button>
              <button onClick={() => editingSource && handleSyncFromModal(editingSource.id)} disabled={!!syncingSourceId} className="px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:opacity-50 flex items-center gap-2" title="Re-crawl and sync to vector DB">
                {syncingSourceId === editingSource?.id ? <Loader2 size={18} className="animate-spin" /> : <RotateCcw size={18} />}
                Sync (re-crawl)
              </button>
            </div>
          </div>
        ) : editingSource ? (
          <div className="space-y-4">
            <p className="text-sm text-gray-600">Document sources can only have their display name updated. Re-upload the file to change content.</p>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Display name</label>
              <input type="text" value={editDocName} onChange={(e) => setEditDocName(e.target.value)} className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500" />
            </div>
            <div className="flex justify-end pt-2">
              <button onClick={handleSaveDocName} disabled={editSaving || !editDocName.trim()} className="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50 flex items-center gap-2">
                {editSaving ? <Loader2 size={18} className="animate-spin" /> : <Check size={18} />}
                Save name
              </button>
            </div>
          </div>
        ) : null}
      </Modal>
    </div>
  )
}
