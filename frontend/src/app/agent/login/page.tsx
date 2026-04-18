'use client'

import { useEffect } from 'react'
import { useRouter } from 'next/navigation'

/**
 * Common login is at /admin/login.
 * Redirect so admin and agent both use the same login; role is determined by credentials.
 */
export default function AgentLoginPage() {
  const router = useRouter()
  useEffect(() => {
    router.replace('/admin/login')
  }, [router])
  return (
    <div className="min-h-screen bg-gradient-to-b from-gray-50 to-gray-100 flex items-center justify-center">
      <p className="text-gray-500">Redirecting to sign in…</p>
    </div>
  )
}
