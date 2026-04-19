'use client'

import { useState, useEffect } from 'react'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { LogOut } from 'lucide-react'

const SITE_TITLE = 'EduCall'

export default function Header() {
  const [user, setUser] = useState<{ role: string; name?: string } | null>(null)
  const router = useRouter()

  useEffect(() => {
    try {
      const raw = typeof window !== 'undefined' ? localStorage.getItem('agent_info') : null
      if (raw) {
        const info = JSON.parse(raw)
        if (info.role && (info.admin_id || info.agent_id)) setUser({ role: info.role, name: info.name })
      } else {
        setUser(null)
      }
    } catch {
      setUser(null)
    }
  }, [])

  const handleLogout = () => {
    localStorage.removeItem('agent_info')
    setUser(null)
    router.push('/')
  }

  return (
    <header className="sticky top-0 z-40 bg-white border-b border-gray-200">
      <div className="w-full h-14 flex items-center justify-between px-4 sm:px-6 md:px-8">
        <Link
          href="/"
          className="text-xl font-bold text-gray-900 min-w-0 hover:text-primary-600 transition-colors"
        >
          {SITE_TITLE}
        </Link>
        <nav className="flex items-center gap-3 sm:gap-4 shrink-0">
          {user ? (
            <>
              <Link
                href={
                  user.role === 'admin'
                    ? '/admin'
                    : user.role === 'supervisor'
                      ? '/supervisor'
                      : '/counselor/queue'
                }
                className="text-gray-600 hover:text-primary-600 font-medium transition-colors"
              >
                {user.role === 'admin'
                  ? 'Admin Console'
                  : user.role === 'supervisor'
                    ? 'Supervisor Console'
                    : 'Counselor console'}
              </Link>
              <button
                type="button"
                onClick={handleLogout}
                className="flex items-center gap-2 px-4 py-2 text-gray-600 hover:text-red-600 font-medium transition-colors"
              >
                <LogOut size={18} />
                Logout
              </button>
            </>
          ) : (
            <>
              <Link
                href="/admin/login"
                className="text-gray-600 hover:text-primary-600 font-medium transition-colors"
              >
                Login
              </Link>
              <Link
                href="/admin/signup"
                className="px-4 py-2 bg-primary-600 text-white rounded-lg font-medium hover:bg-primary-700 transition-colors whitespace-nowrap"
              >
                Sign up
              </Link>
            </>
          )}
        </nav>
      </div>
    </header>
  )
}
