'use client'

import { useState, useEffect, useRef, useCallback } from 'react'
import { useRouter, useParams } from 'next/navigation'
import {
  Send,
  ArrowLeft,
  Bot,
  User,
  Headphones,
  Loader2,
  Sparkles,
  ArrowRightLeft,
  Clock,
  Info,
  // MessageSquare,
  FileText,
  Eye,
  // Plus,
} from 'lucide-react'
import { formatDate, formatTimeOnly } from '@/lib/formatDate'

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'
const WS_URL = process.env.NEXT_PUBLIC_WS_URL || 'ws://localhost:8000'

interface Message {
  id: string
  role: string
  content: string
  sender_name?: string
  sender_agent_id?: string
  created_at: string
}

interface ConversationData {
  id: string
  session_id: string
  channel: string
  control_mode: string
  bot_id?: string | null
  bot_name?: string
  agent_name?: string
  agent_joined_at?: string
  started_at: string
  messages: Message[]
}

interface WhisperMessage {
  id: string
  content: string
  from_agent_name: string
  created_at: string
  is_read: boolean
}

interface CannedResponse {
  id: string
  title: string
  content: string
  shortcut: string | null
  category: string | null
}

export default function ChatPage() {
  const params = useParams()
  const conversationId = params.id as string
  const router = useRouter()

  const [conversation, setConversation] = useState<ConversationData | null>(null)
  const [messages, setMessages] = useState<Message[]>([])
  const [newMessage, setNewMessage] = useState('')
  const [loading, setLoading] = useState(true)
  const [sending, setSending] = useState(false)
  const [passing, setPassing] = useState(false)
  const [suggestion, setSuggestion] = useState<string | null>(null)
  const [loadingSuggestion, setLoadingSuggestion] = useState(false)
  const [showPassModal, setShowPassModal] = useState(false)
  const [passSummary, setPassSummary] = useState('')
  const [takingControl, setTakingControl] = useState(false)
  const [whispers, setWhispers] = useState<WhisperMessage[]>([])
  const [cannedResponses, setCannedResponses] = useState<CannedResponse[]>([])
  const [showCannedModal, setShowCannedModal] = useState(false)
  const [showAddCannedModal, setShowAddCannedModal] = useState(false)
  const [newCannedTitle, setNewCannedTitle] = useState('')
  const [newCannedContent, setNewCannedContent] = useState('')
  const [newCannedShortcut, setNewCannedShortcut] = useState('')
  const [newCannedCategory, setNewCannedCategory] = useState('')
  const [savingCanned, setSavingCanned] = useState(false)
  const [showTransferModal, setShowTransferModal] = useState(false)
  const [agents, setAgents] = useState<{ id: string; name: string }[]>([])
  const [transferAgentId, setTransferAgentId] = useState('')
  const [transferReason, setTransferReason] = useState('')
  const [transferring, setTransferring] = useState(false)

  const messagesEndRef = useRef<HTMLDivElement>(null)
  const wsRef = useRef<WebSocket | null>(null)
  const agentIdRef = useRef<string | null>(null)
  const [agentId, setAgentId] = useState<string | null>(null)

  // Get agent ID from localStorage
  useEffect(() => {
    const storedAgent = localStorage.getItem('agent_info')
    if (storedAgent) {
      try {
        const agent = JSON.parse(storedAgent)
        agentIdRef.current = agent.agent_id
        setAgentId(agent.agent_id)
      } catch {
        router.push('/counselor/login')
      }
    } else {
      router.push('/counselor/login')
    }
  }, [router])

  // Fetch conversation history
  const fetchConversation = useCallback(async () => {
    if (!agentIdRef.current) return

    try {
      const res = await fetch(
        `${API_URL}/api/agent/conversations/${conversationId}/history`
      )
      if (!res.ok) throw new Error('Failed to fetch conversation')
      const data = await res.json()
      setConversation(data)
      setMessages(data.messages || [])
    } catch (err) {
      console.error('Failed to fetch conversation:', err)
    } finally {
      setLoading(false)
    }
  }, [conversationId])

  /** Merge any new messages from the server (no full reload). Used after reconnect / tab focus instead of polling. */
  const mergeHistoryFromServer = useCallback(async () => {
    if (!conversationId) return
    try {
      const res = await fetch(`${API_URL}/api/agent/conversations/${conversationId}/history`)
      if (!res.ok) return
      const data = await res.json()
      const serverMessages: Message[] = data.messages || []
      setMessages((prev) => {
        const prevIds = new Set(prev.map((m) => m.id))
        const newOnes = serverMessages.filter((m) => !prevIds.has(m.id))
        if (newOnes.length === 0) return prev
        const combined = [...prev]
        for (const m of serverMessages) {
          if (!prevIds.has(m.id)) {
            combined.push(m)
            prevIds.add(m.id)
          }
        }
        combined.sort((a, b) => new Date(a.created_at).getTime() - new Date(b.created_at).getTime())
        return combined
      })
    } catch {
      // ignore
    }
  }, [conversationId])

  const fetchWhispers = async () => {
    if (!agentIdRef.current) return
    try {
      const res = await fetch(
        `${API_URL}/api/agent-features/whisper/${conversationId}?agent_id=${agentIdRef.current}`
      )
      if (res.ok) {
        const data = await res.json()
        setWhispers(data.items || [])
      }
    } catch (err) {
      console.error('Failed to fetch whispers:', err)
    }
  }

  const fetchCannedResponses = async () => {
    if (!agentIdRef.current) return
    try {
      const params = new URLSearchParams()
      params.set('agent_id', agentIdRef.current)
      if (conversation?.bot_id) params.set('bot_id', conversation.bot_id)
      const res = await fetch(
        `${API_URL}/api/agent-features/canned-responses?${params.toString()}`
      )
      if (res.ok) {
        const data = await res.json()
        setCannedResponses(data.items || [])
      }
    } catch (err) {
      console.error('Failed to fetch canned responses:', err)
    }
  }

  const fetchAgents = useCallback(async () => {
    try {
      const stored = typeof window !== 'undefined' ? localStorage.getItem('agent_info') : null
      const info = stored ? JSON.parse(stored) : {}
      const adminId = info.admin_id as string | undefined
      const headers: Record<string, string> = {}
      if (adminId) headers['X-Admin-Id'] = adminId
      if (!adminId) {
        setAgents([])
        return
      }

      const selfId = agentIdRef.current
      const load = async (botScoped: boolean) => {
        const params = new URLSearchParams()
        params.set('is_active', 'true')
        if (botScoped && conversation?.bot_id) params.set('bot_id', conversation.bot_id)
        const res = await fetch(`${API_URL}/api/agents?${params.toString()}`, { headers })
        if (!res.ok) return [] as { id: string; name: string }[]
        const data = await res.json()
        return (data.items || []) as { id: string; name: string }[]
      }

      // Prefer agents linked to this bot; after a transfer the assignee may be the only one on bot_agents,
      // which made the dropdown empty. Fall back to all active agents for the admin.
      let items: { id: string; name: string }[] = []
      if (conversation?.bot_id) {
        items = await load(true)
      }
      if (!conversation?.bot_id || items.length === 0) {
        items = await load(false)
      }

      const mapped = items
        .filter((a) => a.id !== selfId)
        .map((a) => ({ id: a.id, name: a.name }))

      let next = mapped
      if (next.length === 0 && conversation?.bot_id) {
        const all = await load(false)
        next = all.filter((a) => a.id !== selfId).map((a) => ({ id: a.id, name: a.name }))
      }
      setAgents(next)
    } catch (err) {
      console.error('Failed to fetch agents:', err)
    }
  }, [conversation?.bot_id])

  useEffect(() => {
    fetchConversation()
    fetchWhispers()
    fetchCannedResponses()
  }, [fetchConversation])

  useEffect(() => {
    if (!agentIdRef.current) return
    fetchAgents()
  }, [fetchAgents])

  // Refetch canned responses when conversation loads so we can pass bot_id
  useEffect(() => {
    if (conversation?.id && agentIdRef.current) fetchCannedResponses()
  }, [conversation?.id, conversation?.bot_id])

  const handleAddCannedResponse = async () => {
    const title = newCannedTitle.trim()
    const content = newCannedContent.trim()
    if (!title || !content) {
      alert('Title and content are required')
      return
    }
    setSavingCanned(true)
    try {
      const res = await fetch(`${API_URL}/api/agent-features/canned-responses`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          title,
          content,
          shortcut: newCannedShortcut.trim() || null,
          category: newCannedCategory.trim() || null,
          agent_id: agentIdRef.current ?? null,
          bot_id: conversation?.bot_id ?? null,
        }),
      })
      if (!res.ok) {
        const data = await res.json()
        throw new Error(data.detail || 'Failed to add response')
      }
      setNewCannedTitle('')
      setNewCannedContent('')
      setNewCannedShortcut('')
      setNewCannedCategory('')
      setShowAddCannedModal(false)
      await fetchCannedResponses()
    } catch (err: any) {
      alert(err.message)
    } finally {
      setSavingCanned(false)
    }
  }

  const useCannedResponse = async (response: CannedResponse) => {
    setNewMessage(response.content)
    setShowCannedModal(false)
    // Track usage
    try {
      await fetch(`${API_URL}/api/agent-features/canned-responses/${response.id}/use`, { method: 'POST' })
    } catch (err) {
      console.error('Failed to track canned response usage:', err)
    }
  }

  const handleMessageInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const v = e.target.value
    const match = cannedResponses.find((r) => r.shortcut && r.shortcut.trim() === v.trim())
    if (match) {
      setNewMessage(match.content)
      fetch(`${API_URL}/api/agent-features/canned-responses/${match.id}/use`, { method: 'POST' }).catch((err) =>
        console.error('Failed to track canned response usage:', err)
      )
    } else {
      setNewMessage(v)
    }
  }

  const handleTransfer = async () => {
    if (!transferAgentId || !agentIdRef.current) return

    setTransferring(true)
    try {
      await fetch(
        `${API_URL}/api/agent-features/transfers/${conversationId}?from_agent_id=${agentIdRef.current}`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            to_agent_id: transferAgentId,
            reason: transferReason || null,
          }),
        }
      )
      setShowTransferModal(false)
      router.push('/counselor/queue')
    } catch (err: any) {
      alert('Failed to transfer: ' + err.message)
    } finally {
      setTransferring(false)
    }
  }

  // After backgrounding the tab or WS drop, catch up without polling /history every few seconds
  useEffect(() => {
    const onVis = () => {
      if (document.visibilityState === 'visible') void mergeHistoryFromServer()
    }
    document.addEventListener('visibilitychange', onVis)
    return () => document.removeEventListener('visibilitychange', onVis)
  }, [mergeHistoryFromServer])

  // Setup WebSocket connection for real-time delivery
  // useEffect(() => {
  //   if (!agentIdRef.current) return

  //   const closingRef = { current: false }
  //   const ws = new WebSocket(`${WS_URL}/ws/agent/${agentIdRef.current}`)
  //   wsRef.current = ws


  useEffect(() => {
    if (!agentId) return

    const closingRef = { current: false }
    const ws = new WebSocket(`${WS_URL}/ws/agent/${agentId}`)
    wsRef.current = ws


    // ws.onopen = () => {
    //   console.log('Agent WebSocket connected')
    //   void mergeHistoryFromServer()
    // }

    ws.onopen = () => {
  console.log('Agent WebSocket connected')
  // Small delay to ensure connection is stable before sending
  setTimeout(() => {
    if (ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({
        type: 'viewing_conversation',
        conversation_id: conversationId,
      }))
    }
  }, 500)
  void mergeHistoryFromServer()
} 


    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data)

        if (data.type === 'user_message' && data.conversation_id === conversationId) {
          setMessages(prev => {
            const msg = data.message
            if (!msg?.id) return prev
            if (prev.some(m => m.id === msg.id)) return prev
            return [...prev, msg]
          })
        } else if (data.type === 'message_sent') {
          // Our message was sent successfully
          setMessages(prev => {
            // Check if already added
            if (prev.some(m => m.id === data.message.id)) return prev
            return [...prev, data.message]
          })
        } else if (data.type === 'whisper' && data.conversation_id === conversationId) {
          // Supervisor whisper message
          setWhispers(prev => [...prev, {
            id: Date.now().toString(),
            content: data.content,
            from_agent_name: data.from_agent_name,
            created_at: data.timestamp,
            is_read: false,
          }])
        } else if (data.type === 'transfer_request') {
          // Someone wants to transfer a conversation to us
          alert(`Transfer request from ${data.from_agent_name}`)
        } else if (data.type === 'sla_warning') {
          // SLA warning
          alert(`SLA Warning: ${data.sla_type} - ${data.seconds_remaining}s remaining`)
        }
      } catch (err) {
        console.error('WebSocket message error:', err)
      }
    }

    ws.onerror = (err) => {
      console.error('WebSocket error:', err)
    }

    ws.onclose = () => {
      console.log('Agent WebSocket disconnected')
      if (!closingRef.current) void mergeHistoryFromServer()
    }

    // Ping to keep alive
    const pingInterval = setInterval(() => {
      if (ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: 'ping' }))
      }
    }, 30000)

    return () => {
      closingRef.current = true
      clearInterval(pingInterval)
      ws.close()
    }
  }, [agentId, conversationId])   
  // [conversationId, mergeHistoryFromServer])

  // Scroll to bottom on new messages
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  const handleSendMessage = async () => {
    if (!newMessage.trim() || !agentIdRef.current) return

    const content = newMessage.trim()
    setNewMessage('')
    setSending(true)

    try {
      // Send via WebSocket if connected
      if (wsRef.current?.readyState === WebSocket.OPEN) {
        wsRef.current.send(JSON.stringify({
          type: 'message',
          conversation_id: conversationId,
          content,
        }))
      } else {
        // Fallback to REST API
        const res = await fetch(
          `${API_URL}/api/agent/conversations/${conversationId}/message?agent_id=${agentIdRef.current}`,
          {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ content }),
          }
        )

        if (!res.ok) throw new Error('Failed to send message')
        const msg = await res.json()
        setMessages(prev => [...prev, msg])
      }
    } catch (err) {
      console.error('Failed to send message:', err)
      setNewMessage(content) // Restore message on failure
    } finally {
      setSending(false)
    }
  }

  const handlePassControl = async () => {
    if (!agentIdRef.current) return

    setPassing(true)

    try {
      const res = await fetch(
        `${API_URL}/api/agent/conversations/${conversationId}/pass-control?agent_id=${agentIdRef.current}`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ summary: passSummary || null }),
        }
      )

      if (!res.ok) throw new Error('Failed to pass control')

      setConversation(prev => prev ? { ...prev, control_mode: 'ai' } : null)
      setShowPassModal(false)
      setPassSummary('')
      await fetchConversation()
    } catch (err: any) {
      alert(err.message)
    } finally {
      setPassing(false)
    }
  }

  const handleTakeControl = async () => {
    if (!agentIdRef.current) return

    setTakingControl(true)
    try {
      const res = await fetch(
        `${API_URL}/api/agent/conversations/${conversationId}/take-control?agent_id=${agentIdRef.current}`,
        { method: 'POST' }
      )
      if (!res.ok) {
        const data = await res.json().catch(() => ({}))
        throw new Error(data.detail || 'Failed to take control')
      }
      const data = await res.json()
      setConversation(prev => prev ? { ...prev, control_mode: 'human' } : null)
      setMessages(data.messages || [])
    } catch (err: any) {
      alert(err.message)
    } finally {
      setTakingControl(false)
    }
  }

  const getAiSuggestion = async () => {
    setLoadingSuggestion(true)
    try {
      const res = await fetch(
        `${API_URL}/api/agent/conversations/${conversationId}/ai-suggestion`,
        { method: 'POST' }
      )
      if (!res.ok) throw new Error('Failed to get suggestion')
      const data = await res.json()
      setSuggestion(data.suggestion)
    } catch (err) {
      console.error('Failed to get AI suggestion:', err)
    } finally {
      setLoadingSuggestion(false)
    }
  }

  const useSuggestion = () => {
    if (suggestion) {
      setNewMessage(suggestion)
      setSuggestion(null)
    }
  }

  const getRoleIcon = (role: string) => {
    switch (role) {
      case 'user':
        return <User size={16} />
      case 'assistant':
        return <Bot size={16} />
      case 'agent':
        return <Headphones size={16} />
      default:
        return <Info size={16} />
    }
  }

  const getRoleColor = (role: string) => {
    switch (role) {
      case 'user':
        return 'bg-gray-100 text-gray-800'
      case 'assistant':
        return 'bg-blue-50 text-blue-800'
      case 'agent':
        return 'bg-purple-50 text-purple-800'
      case 'system':
        return 'bg-yellow-50 text-yellow-800 italic'
      default:
        return 'bg-gray-50 text-gray-600'
    }
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <Loader2 className="w-8 h-8 animate-spin text-purple-600" />
      </div>
    )
  }

  return (
    <div className="flex flex-col h-[calc(100vh-8rem)]">
      {/* Header */}
      <div className="bg-white rounded-xl shadow-sm border p-4 mb-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-4">
            <button
              onClick={() => router.push('/counselor/active')}
              className="p-2 hover:bg-gray-100 rounded-lg transition-colors"
            >
              <ArrowLeft size={20} />
            </button>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="font-semibold text-gray-900">
                  {conversation?.session_id?.slice(0, 12)}...
                </h1>
                <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${conversation?.control_mode === 'human'
                    ? 'bg-green-100 text-green-700'
                    : 'bg-gray-100 text-gray-700'
                  }`}>
                  {conversation?.control_mode === 'human' ? 'You control' : 'AI in control'}
                </span>
              </div>
              <div className="flex items-center gap-3 text-sm text-gray-500 mt-1">
                {conversation?.bot_name && (
                  <div className="flex items-center gap-1">
                    <Bot size={14} />
                    {conversation.bot_name}
                  </div>
                )}
                <div className="flex items-center gap-1">
                  <Clock size={14} />
                  Started {formatDate(conversation?.started_at)}
                </div>
              </div>
            </div>
          </div>
          {conversation?.control_mode === 'human' ? (
            <button
              onClick={() => setShowPassModal(true)}
              disabled={passing}
              className="flex items-center gap-2 px-4 py-2 bg-orange-100 text-orange-700 rounded-lg hover:bg-orange-200 transition-colors disabled:opacity-50"
            >
              <ArrowRightLeft size={18} />
              Pass to AI
            </button>
          ) : (
            <button
              onClick={handleTakeControl}
              disabled={takingControl}
              className="flex items-center gap-2 px-4 py-2 bg-green-600 text-white rounded-lg hover:bg-green-700 transition-colors disabled:opacity-50"
            >
              {takingControl ? <Loader2 size={18} className="animate-spin" /> : <Headphones size={18} />}
              Take control
            </button>
          )}
        </div>
      </div>

      {/* Messages */}
      <div className="flex-1 bg-white rounded-xl shadow-sm border overflow-hidden flex flex-col">
        <div className="flex-1 overflow-y-auto p-4 space-y-3">
          {messages.map((msg, idx) => (
            <div
              key={msg.id || idx}
              className={`flex gap-3 ${msg.role === 'agent' ? 'flex-row-reverse' : ''}`}
            >
              <div className={`w-8 h-8 rounded-full flex items-center justify-center shrink-0 ${msg.role === 'user' ? 'bg-gray-200' :
                  msg.role === 'assistant' ? 'bg-blue-100' :
                    msg.role === 'agent' ? 'bg-purple-100' : 'bg-yellow-100'
                }`}>
                {getRoleIcon(msg.role)}
              </div>
              <div className={`max-w-[70%] ${msg.role === 'agent' ? 'text-right' : ''}`}>
                <div className={`inline-block px-4 py-2 rounded-2xl ${getRoleColor(msg.role)}`}>
                  <p className="text-sm whitespace-pre-wrap">{msg.content}</p>
                </div>
                <p className="text-xs text-gray-400 mt-1 px-2">
                  {msg.sender_name ? `${msg.sender_name} • ` : ''}
                  {formatTimeOnly(msg.created_at)}
                </p>
              </div>
            </div>
          ))}
          <div ref={messagesEndRef} />
        </div>

        {/* AI Suggestion */}
        {suggestion && (
          <div className="border-t p-3 bg-blue-50">
            <div className="flex items-start gap-3">
              <Sparkles className="text-blue-600 shrink-0 mt-1" size={18} />
              <div className="flex-1">
                <p className="text-sm text-blue-800 mb-2">{suggestion}</p>
                <div className="flex gap-2">
                  <button
                    onClick={useSuggestion}
                    className="px-3 py-1 bg-blue-600 text-white text-sm rounded-lg hover:bg-blue-700"
                  >
                    Use this
                  </button>
                  <button
                    onClick={() => setSuggestion(null)}
                    className="px-3 py-1 text-blue-600 text-sm hover:underline"
                  >
                    Dismiss
                  </button>
                </div>
              </div>
            </div>
          </div>
        )}

        {/* Input */}
        <div className="border-t p-4">
          <div className="flex items-center gap-2">
            <button
              onClick={getAiSuggestion}
              disabled={loadingSuggestion}
              className="p-2 text-blue-600 hover:bg-blue-50 rounded-lg transition-colors"
              title="Get AI suggestion"
            >
              {loadingSuggestion ? (
                <Loader2 size={20} className="animate-spin" />
              ) : (
                <Sparkles size={20} />
              )}
            </button>
            <button
              onClick={() => setShowCannedModal(true)}
              className="p-2 text-green-600 hover:bg-green-50 rounded-lg transition-colors"
              title="Canned responses"
            >
              <FileText size={20} />
            </button>
            <button
              onClick={() => {
                setTransferAgentId('')
                setShowTransferModal(true)
                void fetchAgents()
              }}
              className="p-2 text-orange-600 hover:bg-orange-50 rounded-lg transition-colors"
              title="Transfer to another counselor"
            >
              <ArrowRightLeft size={20} />
            </button>
            <input
              type="text"
              value={newMessage}
              onChange={handleMessageInputChange}
              onKeyPress={(e) => e.key === 'Enter' && !e.shiftKey && handleSendMessage()}
              placeholder="Type your message..."
              className="flex-1 px-4 py-3 border border-gray-300 rounded-xl focus:ring-2 focus:ring-purple-500 focus:border-purple-500"
              disabled={conversation?.control_mode !== 'human'}
            />
            <button
              onClick={handleSendMessage}
              disabled={!newMessage.trim() || sending || conversation?.control_mode !== 'human'}
              className="p-3 bg-purple-600 text-white rounded-xl hover:bg-purple-700 transition-colors disabled:opacity-50"
            >
              {sending ? (
                <Loader2 size={20} className="animate-spin" />
              ) : (
                <Send size={20} />
              )}
            </button>
          </div>
          {conversation?.control_mode !== 'human' && (
            <p className="text-sm text-gray-600 mt-2">
              AI is answering. Click &quot;Take control&quot; above to respond as the counselor.
            </p>
          )}
        </div>
      </div>

      {/* Pass Control Modal */}
      {showPassModal && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50 p-4">
          <div className="bg-white rounded-xl shadow-xl max-w-md w-full p-6">
            <h2 className="text-xl font-semibold text-gray-900 mb-2">
              Pass Control to AI
            </h2>
            <p className="text-gray-500 mb-4">
              The AI will continue the conversation using the context of your interaction.
            </p>
            <div className="mb-4">
              <label className="block text-sm font-medium text-gray-700 mb-1">
                Summary for AI (optional)
              </label>
              <textarea
                value={passSummary}
                onChange={(e) => setPassSummary(e.target.value)}
                placeholder="Brief summary of what was discussed and resolved..."
                rows={3}
                className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-purple-500"
              />
            </div>
            <div className="flex justify-end gap-3">
              <button
                onClick={() => setShowPassModal(false)}
                className="px-4 py-2 text-gray-700 hover:bg-gray-100 rounded-lg"
              >
                Cancel
              </button>
              <button
                onClick={handlePassControl}
                disabled={passing}
                className="px-4 py-2 bg-orange-600 text-white rounded-lg hover:bg-orange-700 disabled:opacity-50 flex items-center gap-2"
              >
                {passing && <Loader2 size={18} className="animate-spin" />}
                Pass to AI
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Canned Responses Modal */}
      {showCannedModal && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50 p-4">
          <div className="bg-white rounded-xl shadow-xl max-w-lg w-full p-6 max-h-[80vh] overflow-y-auto">
            <h2 className="text-xl font-semibold text-gray-900 mb-4">Canned Responses</h2>
            {cannedResponses.length === 0 ? (
              <p className="text-gray-500 text-center py-8">No canned responses available</p>
            ) : (
              <div className="space-y-2">
                {cannedResponses.map(response => (
                  <button
                    key={response.id}
                    onClick={() => useCannedResponse(response)}
                    className="w-full p-3 text-left border rounded-lg hover:border-purple-300 hover:bg-purple-50 transition-colors"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-medium text-gray-900">{response.title}</span>
                      {response.shortcut && (
                        <span className="px-2 py-0.5 bg-gray-100 text-gray-600 rounded text-xs">
                          {response.shortcut}
                        </span>
                      )}
                    </div>
                    <p className="text-sm text-gray-500 mt-1 line-clamp-2">{response.content}</p>
                  </button>
                ))}
              </div>
            )}
            <div className="flex justify-between mt-4">
              <button
                onClick={() => setShowAddCannedModal(true)}
                className="px-4 py-2 text-purple-600 hover:bg-purple-50 rounded-lg border border-purple-200"
              >
                Add canned response
              </button>
              <button
                onClick={() => setShowCannedModal(false)}
                className="px-4 py-2 text-gray-700 hover:bg-gray-100 rounded-lg"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Add Canned Response Modal */}
      {showAddCannedModal && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-[60] p-4">
          <div className="bg-white rounded-xl shadow-xl max-w-md w-full p-6">
            <h2 className="text-xl font-semibold text-gray-900 mb-4">Add Canned Response</h2>
            <div className="space-y-4">
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Title *</label>
                <input
                  type="text"
                  value={newCannedTitle}
                  onChange={(e) => setNewCannedTitle(e.target.value)}
                  placeholder="e.g. Greeting"
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-purple-500"
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Content *</label>
                <textarea
                  value={newCannedContent}
                  onChange={(e) => setNewCannedContent(e.target.value)}
                  placeholder="The message text to insert..."
                  rows={4}
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-purple-500"
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Shortcut (optional)</label>
                <input
                  type="text"
                  value={newCannedShortcut}
                  onChange={(e) => setNewCannedShortcut(e.target.value)}
                  placeholder="e.g. /hi"
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-purple-500"
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Category (optional)</label>
                <input
                  type="text"
                  value={newCannedCategory}
                  onChange={(e) => setNewCannedCategory(e.target.value)}
                  placeholder="e.g. Greetings"
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-purple-500"
                />
              </div>
            </div>
            <div className="flex justify-end gap-3 mt-6">
              <button
                onClick={() => {
                  setShowAddCannedModal(false)
                  setNewCannedTitle('')
                  setNewCannedContent('')
                  setNewCannedShortcut('')
                  setNewCannedCategory('')
                }}
                className="px-4 py-2 text-gray-700 hover:bg-gray-100 rounded-lg"
              >
                Cancel
              </button>
              <button
                onClick={handleAddCannedResponse}
                disabled={savingCanned}
                className="px-4 py-2 bg-purple-600 text-white rounded-lg hover:bg-purple-700 disabled:opacity-50 flex items-center gap-2"
              >
                {savingCanned && <Loader2 size={18} className="animate-spin" />}
                Add
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Transfer Modal */}
      {showTransferModal && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50 p-4">
          <div className="bg-white rounded-xl shadow-xl max-w-md w-full p-6">
            <h2 className="text-xl font-semibold text-gray-900 mb-2">Transfer Conversation</h2>
            <p className="text-gray-500 mb-4">
              Select a counselor to transfer this conversation to.
            </p>
            <div className="space-y-4">
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Transfer to</label>
                <select
                  value={transferAgentId}
                  onChange={(e) => setTransferAgentId(e.target.value)}
                  className="w-full px-3 py-2 border rounded-lg"
                >
                  <option value="">Select a counselor...</option>
                  {agents.map(agent => (
                    <option key={agent.id} value={agent.id}>{agent.name}</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Reason (optional)</label>
                <textarea
                  value={transferReason}
                  onChange={(e) => setTransferReason(e.target.value)}
                  placeholder="Why are you transferring?"
                  rows={2}
                  className="w-full px-3 py-2 border rounded-lg"
                />
              </div>
            </div>
            <div className="flex justify-end gap-3 mt-6">
              <button
                onClick={() => {
                  setShowTransferModal(false)
                  setTransferAgentId('')
                  setTransferReason('')
                }}
                className="px-4 py-2 text-gray-700 hover:bg-gray-100 rounded-lg"
              >
                Cancel
              </button>
              <button
                onClick={handleTransfer}
                disabled={!transferAgentId || transferring}
                className="px-4 py-2 bg-orange-600 text-white rounded-lg hover:bg-orange-700 disabled:opacity-50 flex items-center gap-2"
              >
                {transferring && <Loader2 size={16} className="animate-spin" />}
                Transfer
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Whisper Messages Panel */}
      {whispers.length > 0 && (
        <div className="fixed bottom-24 right-6 w-80 bg-indigo-900 text-white rounded-xl shadow-xl p-4 max-h-60 overflow-y-auto z-40">
          <div className="flex items-center justify-between mb-3">
            <h3 className="font-semibold flex items-center gap-2">
              <Eye size={16} />
              Supervisor Whispers
            </h3>
            <span className="text-xs text-indigo-300">{whispers.length} messages</span>
          </div>
          <div className="space-y-2">
            {whispers.map(whisper => (
              <div key={whisper.id} className="p-2 bg-indigo-800 rounded-lg">
                <p className="text-sm">{whisper.content}</p>
                <p className="text-xs text-indigo-300 mt-1">
                  From {whisper.from_agent_name}
                </p>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
