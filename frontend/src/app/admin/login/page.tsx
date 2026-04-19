'use client'

import { useState } from 'react'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { LogIn, Loader2, Eye, EyeOff } from 'lucide-react'
import { getPublicApiUrl } from '@/lib/publicEnv'

/** Backend origin — defaults to http://127.0.0.1:8000 when NEXT_PUBLIC_API_URL is unset (.env.local / next.config). */
const API_URL = getPublicApiUrl()

const LOGIN_TIMEOUT_MS = 60_000

function formatApiErrorDetail(detail: unknown): string {
  if (detail == null) return 'Invalid credentials'
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail
      .map((e) => (typeof e === 'object' && e && 'msg' in e ? String((e as { msg?: string }).msg) : String(e)))
      .filter(Boolean)
      .join('; ')
  }
  return 'Invalid credentials'
}

export default function LoginPage() {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const router = useRouter()

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setLoading(true)
    setError('')

    const controller = new AbortController()
    const t = setTimeout(() => controller.abort(), LOGIN_TIMEOUT_MS)

    try {
      const res = await fetch(`${API_URL}/api/agent/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, password }),
        signal: controller.signal,
      })

      const raw = await res.text()
      let data: Record<string, unknown> = {}
      if (raw) {
        try {
          data = JSON.parse(raw) as Record<string, unknown>
        } catch {
          throw new Error(
            `Bad response from server (${res.status}). Is ${API_URL} the FastAPI backend?`
          )
        }
      }

      if (!res.ok) {
        throw new Error(formatApiErrorDetail(data.detail) || `Login failed (${res.status})`)
      }

      const role = String(data.role || 'agent').toLowerCase()

      localStorage.setItem(
        'agent_info',
        JSON.stringify({
          agent_id: data.agent_id,
          admin_id: data.admin_id,
          name: data.name,
          email: data.email,
          role: data.role || 'agent',
        })
      )

      if (role === 'admin') {
        router.replace('/admin')
      } else {
        router.replace('/counselor/queue')
      }
    } catch (err: unknown) {
      if (err instanceof Error && err.name === 'AbortError') {
        setError(
          `No response from ${API_URL} after ${LOGIN_TIMEOUT_MS / 1000}s. Start the API: open a terminal, run: cd backend && python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000. Then open http://127.0.0.1:8000/health in a browser — it should show {"status":"healthy"}. If that hangs, check MongoDB (MONGODB_URI) in backend/.env.`
        )
      } else {
        setError(
          err instanceof Error
            ? err.message
            : 'Cannot reach the server. Start the API: cd backend && python -m uvicorn app.main:app --reload --port 8000'
        )
      }
    } finally {
      clearTimeout(t)
      setLoading(false)
    }
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-primary-50 to-blue-100 flex items-center justify-center p-4">
      <div className="bg-white rounded-2xl shadow-xl max-w-md w-full p-8">
        <div className="text-center mb-8">
          <div className="w-16 h-16 bg-primary-600 rounded-2xl flex items-center justify-center mx-auto mb-4">
            <LogIn className="text-white" size={32} />
          </div>
          <h1 className="text-2xl font-bold text-gray-900">Sign in</h1>
          <p className="text-gray-500 mt-2">
            Use your credentials. Sign in as <strong>Counselor</strong> or <strong>Admin</strong> on this page.
          </p>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          {error && (
            <div className="p-3 bg-red-50 text-red-600 rounded-lg text-sm">
              {error}
            </div>
          )}

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              Email
            </label>
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
              placeholder="you@company.com"
              required
            />
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              Password
            </label>
            <div className="relative">
              <input
                type={showPassword ? 'text' : 'password'}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500 pr-12"
                placeholder="••••••••"
                required
              />
              <button
                type="button"
                onClick={() => setShowPassword(!showPassword)}
                className="absolute right-3 top-1/2 -translate-y-1/2 text-gray-400 hover:text-gray-600"
              >
                {showPassword ? <EyeOff size={20} /> : <Eye size={20} />}
              </button>
            </div>
          </div>

          <button
            type="submit"
            disabled={loading}
            className="w-full py-3 bg-primary-600 text-white rounded-lg font-medium hover:bg-primary-700 transition-colors disabled:opacity-50 flex items-center justify-center gap-2"
          >
            {loading && <Loader2 size={20} className="animate-spin" />}
            Sign In
          </button>
        </form>

        <p className="mt-6 text-center text-sm text-gray-500">
          Don&apos;t have an account?{' '}
          <Link href="/admin/signup" className="text-primary-600 hover:underline font-medium">
            Sign up
          </Link>
        </p>
        <div className="mt-4 text-center space-y-1">
          <Link href="/" className="text-sm text-gray-500 hover:text-gray-700 block">
            ← Back to Home
          </Link>
          <p className="text-xs text-gray-400">
            API: {API_URL} — set <code className="text-gray-500">NEXT_PUBLIC_API_URL</code> in{' '}
            <code className="text-gray-500">.env.local</code> to override
          </p>
        </div>
      </div>
    </div>
  )
}
