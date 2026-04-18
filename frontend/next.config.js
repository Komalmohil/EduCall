/** @type {import('next').NextConfig} */
const path = require('path')
const fs = require('fs')

// Load root .env so NEXT_PUBLIC_* and other vars are available (single .env for the repo)
const rootEnvPath = path.resolve(__dirname, '..', '.env')
if (fs.existsSync(rootEnvPath)) {
  const content = fs.readFileSync(rootEnvPath, 'utf8')
  content.split('\n').forEach((line) => {
    const match = line.match(/^([A-Za-z_][A-Za-z0-9_]*)=(.*)$/)
    if (match) {
      const key = match[1]
      const value = match[2].replace(/^["']|["']$/g, '').trim()
      if (!process.env[key]) process.env[key] = value
    }
  })
}

console.log('[next.config] public env', {
  NEXT_PUBLIC_APP_URL: process.env.NEXT_PUBLIC_APP_URL || '(empty)',
  NEXT_PUBLIC_API_URL: process.env.NEXT_PUBLIC_API_URL || '(empty)',
  NEXT_PUBLIC_WS_URL: process.env.NEXT_PUBLIC_WS_URL || '(empty)',
})

const nextConfig = {
  output: 'standalone',
  // Expose public frontend/backend URLs loaded from the repo root .env.
  env: {
    NEXT_PUBLIC_APP_URL: process.env.NEXT_PUBLIC_APP_URL || '',
    NEXT_PUBLIC_API_URL: process.env.NEXT_PUBLIC_API_URL || '',
    NEXT_PUBLIC_WS_URL: process.env.NEXT_PUBLIC_WS_URL || '',
  },
}

module.exports = nextConfig
