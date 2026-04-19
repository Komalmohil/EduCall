'use client'

import { useState, useEffect, useRef, useCallback } from 'react'
import Link from 'next/link'
import { usePathname, useRouter } from 'next/navigation'
import {
  Headphones,
  MessageSquare,
  LogOut,
  Circle,
  Bell,
  Menu,
  X,
  ListTodo,
} from 'lucide-react'

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'
const WS_URL = process.env.NEXT_PUBLIC_WS_URL || (API_URL.replace(/^http/, 'ws'))

interface AgentInfo {
  agent_id: string
  name: string
  email: string
}

export default function CounselorLayout({
  children,
}: {
  children: React.ReactNode
}) {
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [agent, setAgent] = useState<AgentInfo | null>(null)
  const [isAvailable, setIsAvailable] = useState(false)
  const [pendingCount, setPendingCount] = useState(0)
  const [activeCount, setActiveCount] = useState(0)
  const pathname = usePathname()
  const router = useRouter()
  const prevPendingCountRef = useRef(0)

  const fetchStats = useCallback(async (agentId: string) => {
    try {
      const queueRes = await fetch(`${API_URL}/api/agent/queue?agent_id=${agentId}`)
      if (queueRes.ok) {
        const queueData = await queueRes.json()
        const newCount = queueData.count ?? 0
        const prevCount = prevPendingCountRef.current
        setPendingCount(newCount)
        prevPendingCountRef.current = newCount
        if (newCount > prevCount) {
          window.dispatchEvent(new CustomEvent('agent-queue-updated'))
        }
      }

      const activeRes = await fetch(`${API_URL}/api/agent/active?agent_id=${agentId}`)
      if (activeRes.ok) {
        const activeData = await activeRes.json()
        setActiveCount(activeData.count || 0)
      }
    } catch (err) {
      console.error('Failed to fetch stats:', err)
    }
  }, [])

  useEffect(() => {
    // Login page: no auth required
    if (pathname === '/counselor/login') return

    // Only agents (and supervisors) can use agent panel; admins go to admin
    const storedAgent = localStorage.getItem('agent_info')
    if (storedAgent) {
      try {
        const parsed = JSON.parse(storedAgent)
        if (parsed.role === 'admin') {
          router.replace('/admin')
          return
        }
        if (!parsed.agent_id) {
          router.push('/counselor/login')
          return
        }
        setAgent(parsed)
        fetchStats(parsed.agent_id)
      } catch {
        router.push('/counselor/login')
      }
    } else {
      router.push('/counselor/login')
    }
  }, [router, pathname, fetchStats])

  const toggleAvailability = async () => {
    if (!agent) return

    try {
      await fetch(`${API_URL}/api/agent/status/${agent.agent_id}?is_available=${!isAvailable}`, {
        method: 'POST',
      })
      setIsAvailable(!isAvailable)
    } catch (err) {
      console.error('Failed to toggle availability:', err)
    }
  }

  const handleLogout = () => {
    localStorage.removeItem('agent_info')
    router.push('/counselor/login')
  }

  // Resync badges after tab sleep / background (WebSocket may have missed edges)
  useEffect(() => {
    if (!agent || pathname === '/counselor/login') return
    const onVis = () => {
      if (document.visibilityState === 'visible') fetchStats(agent.agent_id)
    }
    document.addEventListener('visibilitychange', onVis)
    return () => document.removeEventListener('visibilitychange', onVis)
  }, [agent, pathname, fetchStats])

  // Single agent WebSocket: push counts on connect and on every queue change — no polling
  useEffect(() => {
    if (!agent || pathname === '/counselor/login') return
    // Chat page manages its own WebSocket — skip layout WS to avoid duplicate connections
    if (pathname.startsWith('/counselor/chat/')) return
    // Extra guard for SSR/hydration timing issues
    if (typeof window !== 'undefined' && window.location.pathname.startsWith('/counselor/chat/')) return


    const closingRef = { current: false }
    const wsBase = WS_URL.startsWith('ws') ? WS_URL : WS_URL.replace(/^http/, 'ws')
    const wsUrl = `${wsBase.replace(/\/$/, '')}/ws/agent/${agent.agent_id}`
    const currentPath = typeof window !== 'undefined' ? window.location.pathname : pathname
    if (currentPath.startsWith('/counselor/chat/')) return
    const ws = new WebSocket(wsUrl)
    ws.onopen = () => {
      if (typeof window !== 'undefined' && process.env.NODE_ENV === 'development') {
        console.debug('[Agent WS] connected', wsUrl)
      }
    }
    ws.onerror = () => {
      if (typeof window !== 'undefined' && process.env.NODE_ENV === 'development') {
        console.warn('[Agent WS] connection error', wsUrl)
      }
    }
    ws.onclose = () => {
      if (closingRef.current) return
      fetchStats(agent.agent_id)
    }
    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data)
        const type = data?.type
        if (type === 'queue_updated') {
          if (typeof data.count === 'number') {
            prevPendingCountRef.current = data.count
            setPendingCount(data.count)
          }
          if (typeof data.active_count === 'number') {
            setActiveCount(data.active_count)
          }
          window.dispatchEvent(new CustomEvent('agent-queue-updated'))
          return
        }
        if (type === 'transfer_request' || type === 'escalation') {
          window.dispatchEvent(new CustomEvent('agent-queue-updated'))
        }
        if (type === 'conversation_taken' && data.conversation_id) {
          window.dispatchEvent(
            new CustomEvent('agent-conversation-taken', { detail: { conversation_id: data.conversation_id } })
          )
          window.dispatchEvent(new CustomEvent('agent-queue-updated'))
        }
        if (type === 'transfer_accepted') {
          window.dispatchEvent(
            new CustomEvent('agent-transfer-accepted', {
              detail: { conversation_id: data.conversation_id, transfer_id: data.transfer_id },
            })
          )
          window.dispatchEvent(new CustomEvent('agent-queue-updated'))
        }
      } catch {
        // ignore
      }
    }
    const onActiveUpdated = () => {
      if (agent) fetchStats(agent.agent_id)
    }
    window.addEventListener('agent-active-updated', onActiveUpdated)
    return () => {
      closingRef.current = true
      window.removeEventListener('agent-active-updated', onActiveUpdated)
      if (ws.readyState === WebSocket.CONNECTING || ws.readyState === WebSocket.OPEN) {
        ws.close()
      }

    }
  }, [agent, pathname, fetchStats])

  const navItems = [
    {
      href: '/counselor/queue',
      label: 'Queue',
      icon: ListTodo,
      badge: pendingCount > 0 ? pendingCount : undefined,
    },
    {
      href: '/counselor/active',
      label: 'Active Chats',
      icon: MessageSquare,
      badge: activeCount > 0 ? activeCount : undefined,
    },
  ]

  // Login page: render without sidebar (no agent yet)
  if (pathname === '/counselor/login') {
    return <>{children}</>
  }

  if (!agent) {
    return (
      <div className="min-h-screen bg-gray-100 flex items-center justify-center">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary-600" />
      </div>
    )
  }

  return (
    <div className="min-h-screen bg-gray-100">
      {/* Mobile sidebar backdrop */}
      {sidebarOpen && (
        <div
          className="fixed inset-0 bg-black bg-opacity-50 z-40 lg:hidden"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      {/* Sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 w-64 bg-white shadow-lg transform transition-transform duration-200 ease-in-out z-50 lg:translate-x-0 ${sidebarOpen ? 'translate-x-0' : '-translate-x-full'
          }`}
      >
        <div className="h-full flex flex-col">
          {/* Logo */}
          <div className="h-16 flex items-center justify-between px-6 border-b">
            <Link href="/counselor/queue" className="flex items-center gap-2">
              <div className="w-8 h-8 bg-purple-600 rounded-lg flex items-center justify-center">
                <Headphones className="text-white" size={18} />
              </div>
              <span className="font-semibold text-gray-900">EduCall</span>
            </Link>
            <button
              onClick={() => setSidebarOpen(false)}
              className="lg:hidden p-2 rounded-lg hover:bg-gray-100"
            >
              <X size={20} />
            </button>
          </div>

          {/* Agent Info */}
          <div className="p-4 border-b">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 bg-purple-100 rounded-full flex items-center justify-center">
                <span className="text-purple-600 font-semibold">
                  {agent.name.charAt(0).toUpperCase()}
                </span>
              </div>
              <div className="flex-1">
                <p className="font-medium text-gray-900">{agent.name}</p>
                <div className="flex items-center gap-1.5">
                  <Circle
                    size={8}
                    className={isAvailable ? 'fill-green-500 text-green-500' : 'fill-gray-400 text-gray-400'}
                  />
                  <span className={`text-xs ${isAvailable ? 'text-green-600' : 'text-gray-500'}`}>
                    {isAvailable ? 'Available' : 'Away'}
                  </span>
                </div>
              </div>
            </div>
            <button
              onClick={toggleAvailability}
              className={`mt-3 w-full py-2 px-3 rounded-lg text-sm font-medium transition-colors ${isAvailable
                ? 'bg-green-100 text-green-700 hover:bg-green-200'
                : 'bg-gray-100 text-gray-700 hover:bg-gray-200'
                }`}
            >
              {isAvailable ? 'Go Away' : 'Go Available'}
            </button>
          </div>

          {/* Navigation */}
          <nav className="flex-1 px-4 py-6 space-y-1">
            {navItems.map((item) => {
              const isActive = pathname === item.href || pathname.startsWith(item.href + '/')
              const Icon = item.icon

              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={`flex items-center justify-between px-4 py-3 rounded-lg transition-colors ${isActive
                    ? 'bg-purple-50 text-purple-600'
                    : 'text-gray-600 hover:bg-gray-50'
                    }`}
                >
                  <div className="flex items-center gap-3">
                    <Icon size={20} />
                    <span className="font-medium">{item.label}</span>
                  </div>
                  {item.badge !== undefined && (
                    <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${isActive ? 'bg-purple-600 text-white' : 'bg-gray-200 text-gray-700'
                      }`}>
                      {item.badge}
                    </span>
                  )}
                </Link>
              )
            })}
          </nav>

          {/* Footer */}
          <div className="p-4 border-t space-y-2">
            <Link
              href="/counselor/queue"
              className="flex items-center gap-2 text-sm text-gray-500 hover:text-gray-700 px-2"
            >
              Counselor console →
            </Link>
            <button
              onClick={handleLogout}
              className="flex items-center gap-2 text-sm text-red-600 hover:text-red-700 px-2 w-full"
            >
              <LogOut size={16} />
              Logout
            </button>
          </div>
        </div>
      </aside>

      {/* Main content */}
      <div className="lg:pl-64">
        {/* Top bar */}
        <header className="h-16 bg-white border-b flex items-center justify-between px-6 sticky top-0 z-30">
          <div className="flex items-center gap-4">
            <button
              onClick={() => setSidebarOpen(true)}
              className="lg:hidden p-2 rounded-lg hover:bg-gray-100"
            >
              <Menu size={20} />
            </button>
            <h1 className="text-lg font-semibold text-gray-900">
              Counselor dashboard
            </h1>
          </div>
          <div className="flex items-center gap-4">
            {pendingCount > 0 && (
              <div className="flex items-center gap-2 text-orange-600">
                <Bell size={20} className="animate-pulse" />
                <span className="text-sm font-medium">{pendingCount} pending</span>
              </div>
            )}
          </div>
        </header>

        {/* Page content */}
        <main className="p-6">{children}</main>
      </div>
    </div>
  )
}
