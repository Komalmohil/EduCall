'use client'

import { useState, useEffect } from 'react'
import Link from 'next/link'
import { usePathname, useRouter } from 'next/navigation'
import {
  LayoutDashboard,
  Users,
  Phone,
  BookOpen,
  Settings,
  Menu,
  X,
  Bot,
  MessageSquare,
  FileAudio,
  Play,
  Sparkles,
  Database,
  Headphones,
  Calendar,
  Webhook,
} from 'lucide-react'
import DashboardChatWidget from '@/components/widget/DashboardChatWidget'

const navItems = [
  { href: '/admin', label: 'Dashboard', icon: LayoutDashboard },
  { href: '/admin/bots', label: 'Bots', icon: Bot },
  { href: '/admin/agents', label: 'Counselors', icon: Headphones },
  { href: '/admin/knowledge-bases', label: 'Knowledge Bases', icon: Database },
  { href: '/admin/knowledge', label: 'Sources', icon: BookOpen },
  { href: '/admin/students', label: 'Students', icon: Users },
  { href: '/admin/calendar', label: 'Calendar', icon: Calendar },
  { href: '/admin/chat-logs', label: 'Chat Logs', icon: MessageSquare },
  { href: '/admin/recordings', label: 'Recordings', icon: FileAudio },
  // { href: '/admin/fine-tuning', label: 'Fine-Tuning', icon: Sparkles },
  // { href: '/admin/playground', label: 'Playground', icon: Play },
  // { href: '/admin/integrations', label: 'Integrations', icon: Webhook },
  { href: '/admin/settings', label: 'Settings', icon: Settings },
]

const authPaths = ['/admin/login', '/admin/signup']

export default function AdminLayout({
  children,
}: {
  children: React.ReactNode
}) {
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [authChecked, setAuthChecked] = useState(false)
  const pathname = usePathname()
  const router = useRouter()
  const isAuthPage = authPaths.some((p) => pathname === p || pathname.startsWith(p + '/'))

  useEffect(() => {
    if (isAuthPage) {
      setAuthChecked(true)
      return
    }
    const raw = localStorage.getItem('agent_info')
    if (!raw) {
      router.replace('/admin/login')
      return
    }
    try {
      const info = JSON.parse(raw)
      if (info.role !== 'admin') {
        router.replace('/admin/login')
        return
      }
    } catch {
      router.replace('/admin/login')
      return
    }
    setAuthChecked(true)
  }, [isAuthPage, pathname, router])

  if (isAuthPage) {
    return <>{children}</>
  }
  if (!authChecked) {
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
            <Link href="/admin" className="flex items-center gap-2">
              <div className="w-8 h-8 bg-primary-600 rounded-lg flex items-center justify-center">
                <span className="text-white font-bold">AI</span>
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

          {/* Navigation */}
          <nav className="flex-1 px-4 py-6 space-y-1">
            {navItems.map((item) => {
              const isActive =
                item.href === '/admin/playground'
                  ? pathname === '/admin/playground'
                  : item.href === '/admin/bots'
                    ? pathname === '/admin/bots' ||
                    pathname.startsWith('/admin/bots/') ||
                    pathname === '/admin/calls'
                    : item.href === '/admin/calendar'
                      ? pathname === '/admin/calendar'
                      : pathname === item.href || (item.href !== '/admin' && pathname.startsWith(item.href + '/'))
              const Icon = item.icon

              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={`flex items-center gap-3 px-4 py-3 rounded-lg transition-colors ${isActive
                    ? 'bg-primary-50 text-primary-600'
                    : 'text-gray-600 hover:bg-gray-50'
                    }`}
                >
                  <Icon size={20} />
                  <span className="font-medium">{item.label}</span>
                </Link>
              )
            })}
          </nav>

          {/* Footer */}
          <div className="p-4 border-t space-y-2">
            <a
              href="/counselor/login"
              target="_blank"
              rel="noopener noreferrer"
              className="flex items-center gap-2 text-sm text-primary-600 hover:text-primary-700"
            >
              Open counselor panel →
            </a>
            <Link
              href="/"
              className="flex items-center gap-2 text-sm text-gray-500 hover:text-gray-700"
            >
              ← Back to Website
            </Link>
          </div>
        </div>
      </aside>

      {/* Main content */}
      <div className="lg:pl-64">
        {/* Top bar */}
        <header className="h-16 bg-white border-b flex items-center px-6 sticky top-0 z-30">
          <button
            onClick={() => setSidebarOpen(true)}
            className="lg:hidden p-2 rounded-lg hover:bg-gray-100 mr-4"
          >
            <Menu size={20} />
          </button>
          <h1 className="text-lg font-semibold text-gray-900">
            Admin Console
          </h1>
        </header>

        {/* Page content */}
        <main className="p-6">{children}</main>
      </div>

      {/* Floating chatbot: uses bot selected in Settings (or NEXT_PUBLIC_DASHBOARD_BOT_ID) */}
      <DashboardChatWidget />
    </div>
  )
}
