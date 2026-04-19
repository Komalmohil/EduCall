'use client'

import { useState, useEffect } from 'react'
import Link from 'next/link'
import { usePathname, useRouter } from 'next/navigation'
import {
  Eye,
  Users,
  MessageSquare,
  AlertTriangle,
  Star,
  Menu,
  X,
  LogOut,
  BarChart3,
} from 'lucide-react'

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

interface SupervisorInfo {
  agent_id: string
  name: string
  email: string
  role: string
}

export default function SupervisorLayout({
  children,
}: {
  children: React.ReactNode
}) {
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [supervisor, setSupervisor] = useState<SupervisorInfo | null>(null)
  const [alerts, setAlerts] = useState({ sla: 0, queue: 0 })
  const pathname = usePathname()
  const router = useRouter()

  useEffect(() => {
    // Check for logged in supervisor
    const storedAgent = localStorage.getItem('agent_info')
    if (storedAgent) {
      try {
        const parsed = JSON.parse(storedAgent)
        if (parsed.role === 'supervisor' || parsed.role === 'admin') {
          setSupervisor(parsed)
          fetchAlerts()
        } else {
          router.push('/counselor/queue')
        }
      } catch {
        router.push('/counselor/login')
      }
    } else {
      router.push('/counselor/login')
    }
  }, [router])

  const fetchAlerts = async () => {
    try {
      // Fetch SLA issues
      const slaRes = await fetch(`${API_URL}/api/supervisor/sla/dashboard`)
      if (slaRes.ok) {
        const slaData = await slaRes.json()
        setAlerts(prev => ({ ...prev, sla: slaData.breach_count || 0 }))
      }

      // Fetch queue stats
      const queueRes = await fetch(`${API_URL}/api/supervisor/queue/stats`)
      if (queueRes.ok) {
        const queueData = await queueRes.json()
        setAlerts(prev => ({ ...prev, queue: queueData.pending_count || 0 }))
      }
    } catch (err) {
      console.error('Failed to fetch alerts:', err)
    }
  }

  // Poll for updates
  useEffect(() => {
    if (!supervisor) return
    const interval = setInterval(fetchAlerts, 15000)
    return () => clearInterval(interval)
  }, [supervisor])

  const handleLogout = () => {
    localStorage.removeItem('agent_info')
    router.push('/counselor/login')
  }

  const navItems = [
    {
      href: '/supervisor',
      label: 'Overview',
      icon: BarChart3,
    },
    {
      href: '/supervisor/agents',
      label: 'Counselors',
      icon: Users,
    },
    {
      href: '/supervisor/conversations',
      label: 'Live Conversations',
      icon: MessageSquare,
      badge: alerts.queue > 0 ? alerts.queue : undefined,
    },
    {
      href: '/supervisor/sla',
      label: 'SLA Dashboard',
      icon: AlertTriangle,
      badge: alerts.sla > 0 ? alerts.sla : undefined,
      badgeColor: 'red',
    },
    {
      href: '/supervisor/quality',
      label: 'Quality Scores',
      icon: Star,
    },
  ]

  if (!supervisor) {
    return (
      <div className="min-h-screen bg-gray-100 flex items-center justify-center">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-indigo-600" />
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
        className={`fixed inset-y-0 left-0 w-64 bg-slate-900 text-white transform transition-transform duration-200 ease-in-out z-50 lg:translate-x-0 ${
          sidebarOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="h-full flex flex-col">
          {/* Logo */}
          <div className="h-16 flex items-center justify-between px-6 border-b border-slate-700">
            <Link href="/supervisor" className="flex items-center gap-2">
              <div className="w-8 h-8 bg-indigo-600 rounded-lg flex items-center justify-center">
                <Eye className="text-white" size={18} />
              </div>
              <span className="font-semibold">EduCall</span>
            </Link>
            <button
              onClick={() => setSidebarOpen(false)}
              className="lg:hidden p-2 rounded-lg hover:bg-slate-800"
            >
              <X size={20} />
            </button>
          </div>

          {/* Supervisor Info */}
          <div className="p-4 border-b border-slate-700">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 bg-indigo-500 rounded-full flex items-center justify-center">
                <span className="font-semibold">
                  {supervisor.name.charAt(0).toUpperCase()}
                </span>
              </div>
              <div>
                <p className="font-medium">{supervisor.name}</p>
                <p className="text-xs text-slate-400 capitalize">{supervisor.role}</p>
              </div>
            </div>
          </div>

          {/* Navigation */}
          <nav className="flex-1 px-4 py-6 space-y-1">
            {navItems.map((item) => {
              const isActive = pathname === item.href
              const Icon = item.icon
              
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={`flex items-center justify-between px-4 py-3 rounded-lg transition-colors ${
                    isActive
                      ? 'bg-indigo-600 text-white'
                      : 'text-slate-300 hover:bg-slate-800'
                  }`}
                >
                  <div className="flex items-center gap-3">
                    <Icon size={20} />
                    <span className="font-medium">{item.label}</span>
                  </div>
                  {item.badge !== undefined && (
                    <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${
                      item.badgeColor === 'red' 
                        ? 'bg-red-500 text-white' 
                        : 'bg-slate-600 text-white'
                    }`}>
                      {item.badge}
                    </span>
                  )}
                </Link>
              )
            })}
          </nav>

          {/* Footer */}
          <div className="p-4 border-t border-slate-700 space-y-2">
            <Link
              href="/counselor/queue"
              className="flex items-center gap-2 text-sm text-slate-400 hover:text-white px-2"
            >
              ← Counselor dashboard
            </Link>
            <button
              onClick={handleLogout}
              className="flex items-center gap-2 text-sm text-red-400 hover:text-red-300 px-2 w-full"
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
              Supervisor Dashboard
            </h1>
          </div>
          <div className="flex items-center gap-4">
            {alerts.sla > 0 && (
              <Link
                href="/supervisor/sla"
                className="flex items-center gap-2 text-red-600 animate-pulse"
              >
                <AlertTriangle size={20} />
                <span className="text-sm font-medium">{alerts.sla} SLA breaches</span>
              </Link>
            )}
          </div>
        </header>

        {/* Page content */}
        <main className="p-6">{children}</main>
      </div>
    </div>
  )
}
