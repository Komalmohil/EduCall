'use client'

import { useState, useEffect } from 'react'
import {
  Star,
  TrendingUp,
  User,
  MessageSquare,
  RefreshCw,
  Loader2,
  Plus,
} from 'lucide-react'
import { formatDate } from '@/lib/formatDate'

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

interface QualityRating {
  id: string
  conversation_id: string
  agent_id: string
  score: number
  professionalism_score: number | null
  resolution_score: number | null
  response_quality_score: number | null
  feedback: string | null
  tags: string[]
  rated_by_customer: boolean
  created_at: string
}

interface AgentPerformance {
  agent_id: string
  agent_name: string
  conversations: number
  messages: number
  avg_rating: number | null
  sla_breaches: number
}

export default function SupervisorQualityPage() {
  const [ratings, setRatings] = useState<QualityRating[]>([])
  const [performance, setPerformance] = useState<AgentPerformance[]>([])
  const [loading, setLoading] = useState(true)
  const [showRatingModal, setShowRatingModal] = useState(false)
  const [ratingForm, setRatingForm] = useState({
    conversation_id: '',
    agent_id: '',
    score: 5,
    professionalism_score: 5,
    resolution_score: 5,
    response_quality_score: 5,
    feedback: '',
  })
  const [agents, setAgents] = useState<{ id: string; name: string }[]>([])
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    fetchData()
  }, [])

  const fetchData = async () => {
    await Promise.all([fetchRatings(), fetchPerformance(), fetchAgents()])
    setLoading(false)
  }

  const fetchRatings = async () => {
    try {
      const res = await fetch(`${API_URL}/api/agent-features/quality-ratings?limit=20`)
      if (res.ok) {
        const data = await res.json()
        setRatings(data.items || [])
      }
    } catch (err) {
      console.error('Failed to fetch ratings:', err)
    }
  }

  const fetchPerformance = async () => {
    try {
      const res = await fetch(`${API_URL}/api/supervisor/performance/summary?days=7`)
      if (res.ok) {
        const data = await res.json()
        setPerformance(data.agents || [])
      }
    } catch (err) {
      console.error('Failed to fetch performance:', err)
    }
  }

  const fetchAgents = async () => {
    try {
      const res = await fetch(`${API_URL}/api/agents?is_active=true`)
      if (res.ok) {
        const data = await res.json()
        setAgents(data.items?.map((a: any) => ({ id: a.id, name: a.name })) || [])
      }
    } catch (err) {
      console.error('Failed to fetch agents:', err)
    }
  }

  const submitRating = async () => {
    const storedAgent = localStorage.getItem('agent_info')
    if (!storedAgent) return

    setSaving(true)
    try {
      const supervisor = JSON.parse(storedAgent)
      await fetch(`${API_URL}/api/agent-features/quality-ratings?rated_by_id=${supervisor.agent_id}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(ratingForm),
      })
      await fetchRatings()
      setShowRatingModal(false)
      setRatingForm({
        conversation_id: '',
        agent_id: '',
        score: 5,
        professionalism_score: 5,
        resolution_score: 5,
        response_quality_score: 5,
        feedback: '',
      })
    } catch (err) {
      console.error('Failed to submit rating:', err)
    } finally {
      setSaving(false)
    }
  }

  const renderStars = (score: number | null, size: number = 16) => {
    if (score === null) return <span className="text-gray-400">-</span>
    return (
      <div className="flex items-center gap-0.5">
        {[1, 2, 3, 4, 5].map(i => (
          <Star
            key={i}
            size={size}
            className={i <= score ? 'text-yellow-500 fill-yellow-500' : 'text-gray-300'}
          />
        ))}
      </div>
    )
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <Loader2 className="w-8 h-8 animate-spin text-indigo-600" />
      </div>
    )
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Quality Scores</h1>
          <p className="text-gray-500 mt-1">Counselor performance and quality ratings</p>
        </div>
        <div className="flex items-center gap-3">
          <button
            onClick={() => setShowRatingModal(true)}
            className="flex items-center gap-2 px-4 py-2 bg-indigo-600 text-white rounded-lg hover:bg-indigo-700"
          >
            <Plus size={18} />
            Add Rating
          </button>
          <button
            onClick={fetchData}
            className="flex items-center gap-2 px-4 py-2 text-gray-600 hover:bg-gray-100 rounded-lg"
          >
            <RefreshCw size={18} />
            Refresh
          </button>
        </div>
      </div>

      {/* Counselor leaderboard */}
      <div className="bg-white rounded-xl shadow-sm border overflow-hidden">
        <div className="p-4 border-b">
          <h2 className="font-semibold text-gray-900 flex items-center gap-2">
            <TrendingUp size={18} />
            7-Day Performance Leaderboard
          </h2>
        </div>
        <table className="w-full">
          <thead className="bg-gray-50">
            <tr>
              <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Rank</th>
              <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Counselor</th>
              <th className="px-6 py-3 text-center text-xs font-medium text-gray-500 uppercase">Conversations</th>
              <th className="px-6 py-3 text-center text-xs font-medium text-gray-500 uppercase">Messages</th>
              <th className="px-6 py-3 text-center text-xs font-medium text-gray-500 uppercase">Avg Rating</th>
              <th className="px-6 py-3 text-center text-xs font-medium text-gray-500 uppercase">SLA Breaches</th>
            </tr>
          </thead>
          <tbody className="divide-y">
            {performance.map((agent, index) => (
              <tr key={agent.agent_id} className="hover:bg-gray-50">
                <td className="px-6 py-4">
                  <span className={`w-8 h-8 rounded-full flex items-center justify-center text-sm font-bold ${
                    index === 0 ? 'bg-yellow-100 text-yellow-700' :
                    index === 1 ? 'bg-gray-100 text-gray-700' :
                    index === 2 ? 'bg-orange-100 text-orange-700' :
                    'bg-gray-50 text-gray-600'
                  }`}>
                    {index + 1}
                  </span>
                </td>
                <td className="px-6 py-4">
                  <div className="flex items-center gap-3">
                    <div className="w-10 h-10 bg-indigo-100 rounded-full flex items-center justify-center">
                      <span className="text-indigo-600 font-semibold">
                        {agent.agent_name.charAt(0).toUpperCase()}
                      </span>
                    </div>
                    <span className="font-medium text-gray-900">{agent.agent_name}</span>
                  </div>
                </td>
                <td className="px-6 py-4 text-center font-semibold text-gray-900">
                  {agent.conversations}
                </td>
                <td className="px-6 py-4 text-center text-gray-600">
                  {agent.messages}
                </td>
                <td className="px-6 py-4">
                  <div className="flex justify-center">
                    {agent.avg_rating ? (
                      <div className="flex items-center gap-1">
                        <span className="font-semibold text-gray-900">{agent.avg_rating}</span>
                        <Star size={16} className="text-yellow-500 fill-yellow-500" />
                      </div>
                    ) : (
                      <span className="text-gray-400">-</span>
                    )}
                  </div>
                </td>
                <td className="px-6 py-4 text-center">
                  {agent.sla_breaches > 0 ? (
                    <span className="px-2 py-1 bg-red-100 text-red-700 rounded-full text-sm">
                      {agent.sla_breaches}
                    </span>
                  ) : (
                    <span className="text-green-600">0</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Recent Ratings */}
      <div className="bg-white rounded-xl shadow-sm border overflow-hidden">
        <div className="p-4 border-b">
          <h2 className="font-semibold text-gray-900 flex items-center gap-2">
            <Star size={18} />
            Recent Ratings
          </h2>
        </div>
        {ratings.length === 0 ? (
          <div className="p-8 text-center text-gray-500">
            <Star size={32} className="mx-auto mb-2 text-gray-400" />
            <p>No ratings yet</p>
          </div>
        ) : (
          <div className="divide-y">
            {ratings.map(rating => (
              <div key={rating.id} className="p-4 hover:bg-gray-50">
                <div className="flex items-start justify-between">
                  <div>
                    <div className="flex items-center gap-3 mb-2">
                      {renderStars(rating.score, 18)}
                      <span className={`px-2 py-0.5 rounded text-xs ${
                        rating.rated_by_customer 
                          ? 'bg-blue-100 text-blue-700' 
                          : 'bg-purple-100 text-purple-700'
                      }`}>
                        {rating.rated_by_customer ? 'Customer' : 'Supervisor'}
                      </span>
                    </div>
                    <div className="flex items-center gap-4 text-sm text-gray-500">
                      <span className="flex items-center gap-1">
                        <User size={14} />
                        Counselor: {agents.find(a => a.id === rating.agent_id)?.name || 'Unknown'}
                      </span>
                      <span className="flex items-center gap-1">
                        <MessageSquare size={14} />
                        {rating.conversation_id.slice(0, 8)}...
                      </span>
                      <span>
                        {formatDate(rating.created_at)}
                      </span>
                    </div>
                    {rating.feedback && (
                      <p className="mt-2 text-gray-700 text-sm italic">"{rating.feedback}"</p>
                    )}
                  </div>
                  <div className="text-right text-sm">
                    {rating.professionalism_score && (
                      <div className="flex items-center justify-end gap-2 text-gray-500">
                        <span>Professionalism:</span>
                        {renderStars(rating.professionalism_score, 12)}
                      </div>
                    )}
                    {rating.resolution_score && (
                      <div className="flex items-center justify-end gap-2 text-gray-500">
                        <span>Resolution:</span>
                        {renderStars(rating.resolution_score, 12)}
                      </div>
                    )}
                    {rating.response_quality_score && (
                      <div className="flex items-center justify-end gap-2 text-gray-500">
                        <span>Response Quality:</span>
                        {renderStars(rating.response_quality_score, 12)}
                      </div>
                    )}
                  </div>
                </div>
                {rating.tags.length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-1">
                    {rating.tags.map((tag, i) => (
                      <span key={i} className="px-2 py-0.5 bg-gray-100 text-gray-600 rounded text-xs">
                        {tag}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Add Rating Modal */}
      {showRatingModal && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50 p-4">
          <div className="bg-white rounded-xl shadow-xl max-w-lg w-full p-6 max-h-[90vh] overflow-y-auto">
            <h2 className="text-xl font-semibold text-gray-900 mb-4">Add Quality Rating</h2>
            
            <div className="space-y-4">
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Counselor</label>
                <select
                  value={ratingForm.agent_id}
                  onChange={(e) => setRatingForm({ ...ratingForm, agent_id: e.target.value })}
                  className="w-full px-3 py-2 border rounded-lg"
                >
                  <option value="">Select counselor...</option>
                  {agents.map(agent => (
                    <option key={agent.id} value={agent.id}>{agent.name}</option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Conversation ID</label>
                <input
                  type="text"
                  value={ratingForm.conversation_id}
                  onChange={(e) => setRatingForm({ ...ratingForm, conversation_id: e.target.value })}
                  placeholder="Enter conversation ID"
                  className="w-full px-3 py-2 border rounded-lg"
                />
              </div>

              <div>
                <label className="block text-sm font-medium text-gray-700 mb-2">Overall Score</label>
                <div className="flex items-center gap-2">
                  {[1, 2, 3, 4, 5].map(score => (
                    <button
                      key={score}
                      onClick={() => setRatingForm({ ...ratingForm, score })}
                      className="p-1"
                    >
                      <Star
                        size={32}
                        className={score <= ratingForm.score 
                          ? 'text-yellow-500 fill-yellow-500' 
                          : 'text-gray-300 hover:text-yellow-300'}
                      />
                    </button>
                  ))}
                </div>
              </div>

              <div className="grid grid-cols-3 gap-4">
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">Professionalism</label>
                  <select
                    value={ratingForm.professionalism_score}
                    onChange={(e) => setRatingForm({ ...ratingForm, professionalism_score: parseInt(e.target.value) })}
                    className="w-full px-3 py-2 border rounded-lg"
                  >
                    {[1, 2, 3, 4, 5].map(s => <option key={s} value={s}>{s}</option>)}
                  </select>
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">Resolution</label>
                  <select
                    value={ratingForm.resolution_score}
                    onChange={(e) => setRatingForm({ ...ratingForm, resolution_score: parseInt(e.target.value) })}
                    className="w-full px-3 py-2 border rounded-lg"
                  >
                    {[1, 2, 3, 4, 5].map(s => <option key={s} value={s}>{s}</option>)}
                  </select>
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">Response Quality</label>
                  <select
                    value={ratingForm.response_quality_score}
                    onChange={(e) => setRatingForm({ ...ratingForm, response_quality_score: parseInt(e.target.value) })}
                    className="w-full px-3 py-2 border rounded-lg"
                  >
                    {[1, 2, 3, 4, 5].map(s => <option key={s} value={s}>{s}</option>)}
                  </select>
                </div>
              </div>

              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Feedback</label>
                <textarea
                  value={ratingForm.feedback}
                  onChange={(e) => setRatingForm({ ...ratingForm, feedback: e.target.value })}
                  placeholder="Optional feedback..."
                  rows={3}
                  className="w-full px-3 py-2 border rounded-lg"
                />
              </div>
            </div>

            <div className="flex justify-end gap-3 mt-6">
              <button
                onClick={() => setShowRatingModal(false)}
                className="px-4 py-2 text-gray-700 hover:bg-gray-100 rounded-lg"
              >
                Cancel
              </button>
              <button
                onClick={submitRating}
                disabled={!ratingForm.agent_id || !ratingForm.conversation_id || saving}
                className="px-4 py-2 bg-indigo-600 text-white rounded-lg hover:bg-indigo-700 disabled:opacity-50 flex items-center gap-2"
              >
                {saving && <Loader2 size={16} className="animate-spin" />}
                Submit Rating
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
