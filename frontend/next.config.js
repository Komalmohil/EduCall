/** @type {import('next').NextConfig} */
const path = require('path')
const fs = require('fs')

function loadEnvFile(filePath, { override } = { override: false }) {
  if (!fs.existsSync(filePath)) return
  const content = fs.readFileSync(filePath, 'utf8')
  content.split('\n').forEach((line) => {
    const trimmed = line.trim()
    if (!trimmed || trimmed.startsWith('#')) return
    const match = trimmed.match(/^([A-Za-z_][A-Za-z0-9_]*)=(.*)$/)
    if (match) {
      const key = match[1]
      const value = match[2].replace(/^["']|["']$/g, '').trim()
      if (override || !process.env[key]) process.env[key] = value
    }
  })
}

// Repo root .env, then frontend/.env, then frontend/.env.local (Next-style; .local wins)
loadEnvFile(path.resolve(__dirname, '..', '.env'), { override: false })
loadEnvFile(path.resolve(__dirname, '.env'), { override: true })
loadEnvFile(path.resolve(__dirname, '.env.local'), { override: true })

const DEFAULT_PUBLIC_API_URL = 'http://127.0.0.1:8000'
const DEFAULT_PUBLIC_WS_URL = 'ws://127.0.0.1:8000'

const resolvedPublicApiUrl =
  String(process.env.NEXT_PUBLIC_API_URL || '').trim() || DEFAULT_PUBLIC_API_URL
const resolvedPublicWsUrl =
  String(process.env.NEXT_PUBLIC_WS_URL || '').trim() || DEFAULT_PUBLIC_WS_URL

console.log('[next.config] public env (resolved for Next bundle)', {
  NEXT_PUBLIC_APP_URL: process.env.NEXT_PUBLIC_APP_URL || '(empty)',
  NEXT_PUBLIC_API_URL: resolvedPublicApiUrl,
  NEXT_PUBLIC_WS_URL: resolvedPublicWsUrl,
})

const nextConfig = {
  output: 'standalone',
  env: {
    NEXT_PUBLIC_APP_URL: process.env.NEXT_PUBLIC_APP_URL || '',
    NEXT_PUBLIC_API_URL: resolvedPublicApiUrl,
    NEXT_PUBLIC_WS_URL: resolvedPublicWsUrl,
  },
  async redirects() {
    return [
      { source: '/agent', destination: '/counselor/queue', permanent: false },
      { source: '/agent/:path*', destination: '/counselor/:path*', permanent: false },
      { source: '/admin/leads', destination: '/admin/students', permanent: false },
      { source: '/admin/leads/:path*', destination: '/admin/students/:path*', permanent: false },
      { source: '/info/lead-qualification', destination: '/info/admission-readiness', permanent: false },
    ]
  },
}

module.exports = nextConfig
