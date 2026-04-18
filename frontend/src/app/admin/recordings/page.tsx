'use client'

import { useState, useEffect, useRef } from 'react'
import { useRouter, useSearchParams } from 'next/navigation'
import Link from 'next/link'
import {
  FileAudio,
  Play,
  Pause,
  RefreshCw,
  Download,
  FileText,
  Loader2,
  Clock,
  Phone,
  Check,
  X,
  AlertCircle,
  Sparkles,
  User,
} from 'lucide-react'
import { formatDate } from '@/lib/formatDate'
import { getAdminHeaders } from '@/lib/api'

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

interface Recording {
  id: string
  conversation_id: string
  twilio_recording_sid: string | null
  recording_url: string | null
  duration_seconds: number | null
  transcript: string | null
  transcription_status: string
  created_at: string
  transcribed_at: string | null
  conversation: {
    id: string
    session_id: string
    channel: string
    started_at: string
    ended_at: string | null
  }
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
        <div className="relative bg-white rounded-xl shadow-xl max-w-2xl w-full max-h-[90vh] overflow-y-auto">
          <div className="sticky top-0 bg-white border-b px-6 py-4 flex items-center justify-between">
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

export default function RecordingsPage() {
  const router = useRouter()
  const searchParams = useSearchParams()
  const leadIdFilter = searchParams.get('lead_id') ?? undefined
  const [recordings, setRecordings] = useState<Recording[]>([])
  const [loading, setLoading] = useState(true)
  const [statusFilter, setStatusFilter] = useState('all')
  const [leadNameFilter, setLeadNameFilter] = useState<string | null>(null)
  const [showTranscriptModal, setShowTranscriptModal] = useState(false)
  const [selectedRecording, setSelectedRecording] = useState<Recording | null>(null)
  const [transcribing, setTranscribing] = useState<Set<string>>(new Set())
  const [playingId, setPlayingId] = useState<string | null>(null)
  const [creatingFineTune, setCreatingFineTune] = useState(false)
  const [fineTuneError, setFineTuneError] = useState<string | null>(null)
  const [showLeadSummaryModal, setShowLeadSummaryModal] = useState(false)
  const [leadSummaryRecording, setLeadSummaryRecording] = useState<Recording | null>(null)
  const [leadSummaryData, setLeadSummaryData] = useState<{ lead: { name: string; email: string; phone: string } | null; summary: string } | null>(null)
  const [loadingLeadSummary, setLoadingLeadSummary] = useState(false)
  const audioRef = useRef<HTMLAudioElement | null>(null)

  useEffect(() => {
    loadRecordings()
  }, [statusFilter, leadIdFilter])

  const loadRecordings = async () => {
    try {
      setLoading(true)
      let url = `${API_URL}/api/logs/recordings?limit=100`
      if (statusFilter !== 'all') {
        url += `&transcription_status=${statusFilter}`
      }
      if (leadIdFilter) {
        url += `&lead_id=${encodeURIComponent(leadIdFilter)}`
      }
      const response = await fetch(url, { headers: getAdminHeaders() })
      if (!response.ok) throw new Error('Failed to load recordings')
      const data = await response.json()
      setRecordings(data.items || [])
      if (leadIdFilter && !leadNameFilter) {
        fetchLeadName(leadIdFilter).then(setLeadNameFilter)
      } else if (!leadIdFilter) {
        setLeadNameFilter(null)
      }
    } catch (err) {
      console.error('Failed to load recordings:', err)
    } finally {
      setLoading(false)
    }
  }

  const fetchLeadName = async (leadId: string): Promise<string | null> => {
    try {
      const res = await fetch(`${API_URL}/api/leads/${leadId}`, { headers: getAdminHeaders() })
      if (!res.ok) return null
      const lead = await res.json()
      return lead.name ?? null
    } catch {
      return null
    }
  }

  const handleTranscribe = async (recordingId: string) => {
    setTranscribing(prev => new Set(prev).add(recordingId))
    try {
      const response = await fetch(`${API_URL}/api/logs/recordings/${recordingId}/transcribe`, {
        method: 'POST',
        headers: getAdminHeaders(),
      })
      if (!response.ok) {
        const error = await response.json()
        alert(error.detail || 'Transcription failed')
      } else {
        await loadRecordings()
      }
    } catch (err) {
      console.error('Failed to transcribe:', err)
      alert('Failed to start transcription')
    } finally {
      setTranscribing(prev => {
        const newSet = new Set(prev)
        newSet.delete(recordingId)
        return newSet
      })
    }
  }

  const blobUrlRef = useRef<string | null>(null)

  const getRecordingAudioUrl = (recording: Recording) =>
    recording.recording_url
      ? `${API_URL}/api/logs/recordings/${recording.id}/audio`
      : null

  const handlePlay = async (recording: Recording) => {
    const apiUrl = getRecordingAudioUrl(recording)
    if (!apiUrl) return

    if (playingId === recording.id) {
      audioRef.current?.pause()
      setPlayingId(null)
      if (blobUrlRef.current) {
        URL.revokeObjectURL(blobUrlRef.current)
        blobUrlRef.current = null
      }
      return
    }

    if (blobUrlRef.current) {
      URL.revokeObjectURL(blobUrlRef.current)
      blobUrlRef.current = null
    }

    try {
      const res = await fetch(apiUrl, { headers: getAdminHeaders() })
      if (!res.ok) throw new Error('Failed to load audio')
      const blob = await res.blob()
      const blobUrl = URL.createObjectURL(blob)
      blobUrlRef.current = blobUrl
      if (audioRef.current) {
        audioRef.current.src = blobUrl
        audioRef.current.play()
        setPlayingId(recording.id)
      }
    } catch (err) {
      console.error('Failed to load recording audio:', err)
    }
  }

  const handleDownload = async (recording: Recording) => {
    const apiUrl = `${API_URL}/api/logs/recordings/${recording.id}/audio?download=1`
    try {
      const res = await fetch(apiUrl, { headers: getAdminHeaders() })
      if (!res.ok) throw new Error('Failed to download')
      const blob = await res.blob()
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `recording-${recording.id}.mp3`
      a.click()
      URL.revokeObjectURL(url)
    } catch (err) {
      console.error('Download failed:', err)
    }
  }

  const viewTranscript = (recording: Recording) => {
    setSelectedRecording(recording)
    setFineTuneError(null)
    setShowTranscriptModal(true)
  }

  const viewLeadSummary = async (recording: Recording) => {
    setLeadSummaryRecording(recording)
    setLeadSummaryData(null)
    setShowLeadSummaryModal(true)
    setLoadingLeadSummary(true)
    try {
      const res = await fetch(`${API_URL}/api/logs/recordings/${recording.id}/lead-summary`, { headers: getAdminHeaders() })
      if (!res.ok) throw new Error('Failed to load')
      const data = await res.json()
      setLeadSummaryData({ lead: data.lead ?? null, summary: data.summary ?? 'Not transcribed' })
    } catch {
      setLeadSummaryData({ lead: null, summary: 'Could not load lead or summary.' })
    } finally {
      setLoadingLeadSummary(false)
    }
  }

  const handleCreateFineTuneEntry = async () => {
    if (!selectedRecording) return
    setCreatingFineTune(true)
    setFineTuneError(null)
    try {
      const res = await fetch(`${API_URL}/api/fine-tuning/from-recording`, {
        method: 'POST',
        headers: { ...getAdminHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify({ recording_id: selectedRecording.id }),
      })
      const data = await res.json().catch(() => ({}))
      if (!res.ok) {
        setFineTuneError(data.detail || 'Failed to create fine-tune entry')
        return
      }
      setShowTranscriptModal(false)
      setSelectedRecording(null)
      router.push('/admin/fine-tuning')
    } catch (err) {
      setFineTuneError('Network error. Please try again.')
    } finally {
      setCreatingFineTune(false)
    }
  }

  const formatDuration = (seconds: number | null) => {
    if (!seconds) return '-'
    const mins = Math.floor(seconds / 60)
    const secs = seconds % 60
    return `${mins}:${secs.toString().padStart(2, '0')}`
  }

  const getStatusIcon = (status: string) => {
    switch (status) {
      case 'completed':
        return <Check size={16} className="text-green-600" />
      case 'processing':
        return <Loader2 size={16} className="text-yellow-600 animate-spin" />
      case 'failed':
        return <AlertCircle size={16} className="text-red-600" />
      default:
        return <Clock size={16} className="text-gray-400" />
    }
  }

  const getStatusLabel = (status: string) => {
    switch (status) {
      case 'completed':
        return 'Transcribed'
      case 'processing':
        return 'Processing'
      case 'failed':
        return 'Failed'
      default:
        return 'Pending'
    }
  }

  return (
    <div className="space-y-6">
      {/* Hidden audio element */}
      <audio
        ref={audioRef}
        onEnded={() => setPlayingId(null)}
        className="hidden"
      />

      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-2xl font-bold text-gray-900">Call Recordings</h2>
          <p className="text-gray-500 mt-1">
            Listen to and transcribe call recordings for analysis and fine-tuning
          </p>
        </div>
        <button
          onClick={loadRecordings}
          className="p-2 text-gray-600 hover:text-gray-900 hover:bg-gray-100 rounded-lg"
          title="Refresh"
        >
          <RefreshCw size={20} />
        </button>
      </div>

      {/* Lead filter banner */}
      {leadIdFilter && (
        <div className="bg-indigo-50 border border-indigo-200 rounded-xl px-4 py-3 flex items-center justify-between">
          <span className="text-sm text-indigo-800">
            Showing recordings for lead: <strong>{leadNameFilter ?? '…'}</strong>
          </span>
          <Link
            href="/admin/recordings"
            className="text-sm font-medium text-indigo-600 hover:text-indigo-800"
          >
            Show all recordings →
          </Link>
        </div>
      )}

      {/* Filters */}
      <div className="bg-white rounded-xl shadow p-4 flex items-center gap-4">
        <span className="text-sm text-gray-500">Filter by transcription status:</span>
        <div className="flex gap-2">
          {['all', 'pending', 'processing', 'completed', 'failed'].map((status) => (
            <button
              key={status}
              onClick={() => setStatusFilter(status)}
              className={`px-3 py-1.5 rounded-lg text-sm font-medium transition-colors ${
                statusFilter === status
                  ? 'bg-primary-600 text-white'
                  : 'bg-gray-100 text-gray-700 hover:bg-gray-200'
              }`}
            >
              {status === 'all' ? 'All' : getStatusLabel(status)}
            </button>
          ))}
        </div>
      </div>

      {/* Recordings List */}
      {loading ? (
        <div className="flex items-center justify-center h-64">
          <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary-600" />
        </div>
      ) : recordings.length === 0 ? (
        <div className="bg-white rounded-xl shadow p-12 text-center">
          <div className="text-gray-400 mb-4">
            <FileAudio size={48} className="mx-auto" />
          </div>
          <h3 className="text-lg font-medium text-gray-900 mb-2">
            {leadIdFilter ? 'No recordings for this lead' : 'No recordings yet'}
          </h3>
          <p className="text-gray-500">
            {leadIdFilter
              ? 'Recordings for this lead appear when you place an outbound call to them from the Leads page (Call button).'
              : 'Call recordings will appear here after phone or web calls are completed.'}
          </p>
        </div>
      ) : (
        <div className="bg-white rounded-xl shadow overflow-hidden">
          <table className="min-w-full divide-y divide-gray-200">
            <thead className="bg-gray-50">
              <tr>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                  Recording
                </th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                  Duration
                </th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                  Date
                </th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                  Transcription
                </th>
                <th className="px-6 py-3 text-right text-xs font-medium text-gray-500 uppercase tracking-wider">
                  Actions
                </th>
              </tr>
            </thead>
            <tbody className="bg-white divide-y divide-gray-200">
              {recordings.map((recording) => (
                <tr key={recording.id} className="hover:bg-gray-50">
                  <td className="px-6 py-4">
                    <div className="flex items-center gap-3">
                      <div className="w-10 h-10 bg-purple-100 rounded-full flex items-center justify-center">
                        <Phone size={18} className="text-purple-600" />
                      </div>
                      <div>
                        <div className="text-sm font-medium text-gray-900">
                          {recording.conversation.session_id.slice(0, 12)}...
                        </div>
                        <div className="text-xs text-gray-500">
                          {recording.conversation.channel === 'voice_phone' ? 'Phone Call' : 'Web Call'}
                        </div>
                      </div>
                    </div>
                  </td>
                  <td className="px-6 py-4 whitespace-nowrap">
                    <span className="text-sm text-gray-900">
                      {formatDuration(recording.duration_seconds)}
                    </span>
                  </td>
                  <td className="px-6 py-4 whitespace-nowrap">
                    <span className="text-sm text-gray-500">
                      {formatDate(recording.created_at)}
                    </span>
                  </td>
                  <td className="px-6 py-4 whitespace-nowrap">
                    <div className="flex items-center gap-2">
                      {getStatusIcon(recording.transcription_status)}
                      <span className="text-sm text-gray-600">
                        {getStatusLabel(recording.transcription_status)}
                      </span>
                    </div>
                  </td>
                  <td className="px-6 py-4 whitespace-nowrap text-right">
                    <div className="flex items-center justify-end gap-2">
                      <button
                        onClick={() => viewLeadSummary(recording)}
                        className="p-2 text-indigo-600 hover:text-indigo-800 hover:bg-indigo-50 rounded-lg"
                        title="Lead & summary"
                      >
                        <User size={18} />
                      </button>
                      {recording.recording_url && (
                        <button
                          onClick={() => handlePlay(recording)}
                          className={`p-2 rounded-lg ${
                            playingId === recording.id
                              ? 'bg-primary-100 text-primary-700'
                              : 'text-gray-500 hover:text-gray-700 hover:bg-gray-100'
                          }`}
                          title={playingId === recording.id ? 'Pause' : 'Play'}
                        >
                          {playingId === recording.id ? (
                            <Pause size={18} />
                          ) : (
                            <Play size={18} />
                          )}
                        </button>
                      )}
                      
                      {recording.transcription_status === 'completed' ? (
                        <button
                          onClick={() => viewTranscript(recording)}
                          className="p-2 text-green-600 hover:text-green-800 hover:bg-green-50 rounded-lg"
                          title="View Transcript"
                        >
                          <FileText size={18} />
                        </button>
                      ) : recording.transcription_status === 'pending' ? (
                        <button
                          onClick={() => handleTranscribe(recording.id)}
                          disabled={transcribing.has(recording.id)}
                          className="p-2 text-blue-600 hover:text-blue-800 hover:bg-blue-50 rounded-lg disabled:opacity-50"
                          title="Transcribe"
                        >
                          {transcribing.has(recording.id) ? (
                            <Loader2 size={18} className="animate-spin" />
                          ) : (
                            <FileText size={18} />
                          )}
                        </button>
                      ) : null}

                      {getRecordingAudioUrl(recording) && (
                        <button
                          type="button"
                          onClick={() => handleDownload(recording)}
                          className="p-2 text-gray-500 hover:text-gray-700 hover:bg-gray-100 rounded-lg"
                          title="Download"
                        >
                          <Download size={18} />
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Lead & summary modal */}
      <Modal
        isOpen={showLeadSummaryModal}
        onClose={() => {
          setShowLeadSummaryModal(false)
          setLeadSummaryRecording(null)
          setLeadSummaryData(null)
        }}
        title="Lead & summary"
      >
        {leadSummaryRecording && (
          <div className="space-y-4">
            {loadingLeadSummary ? (
              <div className="flex items-center justify-center py-8">
                <Loader2 size={24} className="animate-spin text-primary-600" />
              </div>
            ) : leadSummaryData ? (
              <>
                <div>
                  <h4 className="text-xs font-medium text-gray-500 uppercase tracking-wider mb-2">Lead</h4>
                  {leadSummaryData.lead ? (
                    <div className="p-4 bg-gray-50 rounded-lg space-y-1">
                      <p className="font-medium text-gray-900">{leadSummaryData.lead.name || '—'}</p>
                      {leadSummaryData.lead.email && (
                        <p className="text-sm text-gray-600">{leadSummaryData.lead.email}</p>
                      )}
                      {leadSummaryData.lead.phone && (
                        <p className="text-sm text-gray-600">{leadSummaryData.lead.phone}</p>
                      )}
                    </div>
                  ) : (
                    <p className="p-4 bg-gray-50 rounded-lg text-gray-500 text-sm">No lead linked to this conversation</p>
                  )}
                </div>
                <div>
                  <h4 className="text-xs font-medium text-gray-500 uppercase tracking-wider mb-2">Summary</h4>
                  <p className="p-4 bg-gray-50 rounded-lg text-sm text-gray-700 whitespace-pre-wrap">
                    {leadSummaryData.summary}
                  </p>
                </div>
              </>
            ) : null}
          </div>
        )}
      </Modal>

      {/* Transcript Modal */}
      <Modal
        isOpen={showTranscriptModal}
        onClose={() => {
          setShowTranscriptModal(false)
          setSelectedRecording(null)
        }}
        title="Call Transcript"
      >
        {selectedRecording && (
          <div className="space-y-4">
            {/* Recording Info */}
            <div className="grid grid-cols-3 gap-4 p-4 bg-gray-50 rounded-lg">
              <div>
                <div className="text-xs text-gray-500">Duration</div>
                <div className="font-medium">{formatDuration(selectedRecording.duration_seconds)}</div>
              </div>
              <div>
                <div className="text-xs text-gray-500">Date</div>
                <div className="font-medium">{formatDate(selectedRecording.created_at)}</div>
              </div>
              <div>
                <div className="text-xs text-gray-500">Transcribed</div>
                <div className="font-medium">
                  {selectedRecording.transcribed_at
                    ? formatDate(selectedRecording.transcribed_at)
                    : '-'}
                </div>
              </div>
            </div>

            {/* Transcript */}
            <div>
              <h4 className="font-medium text-gray-900 mb-2">Transcript</h4>
              <div className="p-4 bg-gray-50 rounded-lg max-h-64 overflow-y-auto">
                <p className="text-sm text-gray-700 whitespace-pre-wrap">
                  {selectedRecording.transcript || 'No transcript available'}
                </p>
              </div>
            </div>

            {/* Actions */}
            <div className="flex flex-col gap-3 pt-4 border-t">
              {fineTuneError && (
                <p className="text-sm text-red-600">{fineTuneError}</p>
              )}
              <div className="flex justify-between items-center">
                <button
                  onClick={handleCreateFineTuneEntry}
                  disabled={creatingFineTune || !selectedRecording?.transcript?.trim()}
                  className="text-sm text-primary-600 hover:text-primary-700 flex items-center gap-1 disabled:opacity-50 disabled:cursor-not-allowed"
                >
                  {creatingFineTune ? (
                    <Loader2 size={14} className="animate-spin" />
                  ) : (
                    <Sparkles size={14} />
                  )}
                  {creatingFineTune ? 'Creating…' : 'Create Fine-Tune Entry'}
                </button>
                <button
                  onClick={() => setShowTranscriptModal(false)}
                  className="px-4 py-2 bg-gray-100 text-gray-700 rounded-lg hover:bg-gray-200"
                >
                  Close
                </button>
              </div>
              {!selectedRecording?.transcript?.trim() && (
                <p className="text-xs text-gray-500">Transcribe the recording first to create a fine-tune entry.</p>
              )}
            </div>
          </div>
        )}
      </Modal>
    </div>
  )
}
