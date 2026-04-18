'use client'

import { useState, useEffect } from 'react'
import Link from 'next/link'
import { Database, ChevronRight, BookOpen } from 'lucide-react'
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

export default function KnowledgePage() {
  const [knowledgeBases, setKnowledgeBases] = useState<KnowledgeBase[]>([])
  const [loading, setLoading] = useState(true)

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

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-gray-900">Sources</h2>
        <p className="text-gray-500 mt-1">
          Sources (documents, web pages, FAQs) are linked to a knowledge base. Select a knowledge base below to add and manage its sources.
        </p>
      </div>

      {loading ? (
        <div className="flex items-center justify-center h-64">
          <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary-600" />
        </div>
      ) : knowledgeBases.length === 0 ? (
        <div className="bg-white rounded-xl shadow p-12 text-center">
          <BookOpen size={48} className="mx-auto text-gray-400 mb-4" />
          <h3 className="text-lg font-medium text-gray-900 mb-2">No knowledge bases yet</h3>
          <p className="text-gray-500 mb-4">
            Create a knowledge base first, then add sources (documents, web URLs, manual text, or FAQs) to it.
          </p>
          <Link
            href="/admin/knowledge-bases"
            className="inline-flex px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700"
          >
            Go to Knowledge Bases
          </Link>
        </div>
      ) : (
        <div className="bg-white rounded-xl shadow overflow-hidden">
          <div className="px-6 py-4 border-b border-gray-200">
            <h3 className="text-lg font-semibold text-gray-900">Select a knowledge base to manage sources</h3>
            <p className="text-sm text-gray-500 mt-0.5">
              Each knowledge base has its own sources. You can add documents, web pages, manual content, and FAQs.
            </p>
          </div>
          <ul className="divide-y divide-gray-200">
            {knowledgeBases.map((kb) => (
              <li key={kb.id}>
                <Link
                  href={`/admin/knowledge-bases/${kb.id}/sources`}
                  className="flex items-center justify-between px-6 py-4 hover:bg-gray-50 transition-colors"
                >
                  <div className="flex items-center gap-4">
                    <div className="w-10 h-10 bg-primary-100 rounded-lg flex items-center justify-center">
                      <Database size={20} className="text-primary-600" />
                    </div>
                    <div>
                      <div className="font-medium text-gray-900">{kb.name}</div>
                      <div className="text-sm text-gray-500">
                        {kb.source_count} sources · {kb.total_chunks} chunks
                      </div>
                    </div>
                  </div>
                  <ChevronRight size={20} className="text-gray-400" />
                </Link>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}
