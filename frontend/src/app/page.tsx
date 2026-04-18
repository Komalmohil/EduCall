'use client'

import { useState, useEffect } from 'react'
import Link from 'next/link'
import Header from '@/components/Header'
import DashboardChatWidget from '@/components/widget/DashboardChatWidget'

function getConsoleEntry(): { href: string; label: string } {
  if (typeof window === 'undefined') return { href: '/admin', label: 'Admin Console →' }
  try {
    const raw = localStorage.getItem('agent_info')
    if (!raw) return { href: '/admin', label: 'Admin Console →' }
    const info = JSON.parse(raw)
    if (info.role === 'admin') return { href: '/admin', label: 'Admin Console →' }
    if (info.role === 'supervisor') return { href: '/supervisor', label: 'Supervisor Console →' }
    if (info.agent_id) return { href: '/agent/queue', label: 'Agent Console →' }
  } catch {
    /* ignore */
  }
  return { href: '/admin', label: 'Admin Console →' }
}

export default function Home() {
  const [showWidget, setShowWidget] = useState(true)
  const [consoleEntry, setConsoleEntry] = useState<{ href: string; label: string }>({
    href: '/admin',
    label: 'Admin Console →',
  })

  useEffect(() => {
    setConsoleEntry(getConsoleEntry())
  }, [])

  return (
    <main className="min-h-screen bg-gradient-to-b from-gray-50 to-gray-100">
      <Header />

      {/* Hero Section */}
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-20">
        <div className="text-center">
          <h1 className="text-4xl font-extrabold text-gray-900 sm:text-5xl md:text-6xl">
            <span className="block">AI-Powered</span>
            <span className="block text-primary-600">Voice & Chat Assistant</span>
          </h1>
          <p className="mt-3 max-w-md mx-auto text-base text-gray-500 sm:text-lg md:mt-5 md:text-xl md:max-w-3xl">
            Experience the future of customer engagement. Our AI assistant can help answer questions, 
            qualify leads, and schedule meetings - all through natural conversation.
          </p>
          
          <div className="mt-10 flex justify-center gap-4">
            <button
              onClick={() => setShowWidget(true)}
              className="px-8 py-3 bg-primary-600 text-white rounded-lg font-semibold hover:bg-primary-700 transition-colors shadow-lg"
            >
              Try Chat Demo
            </button>
            <a
              href="/test-form"
              className="px-8 py-3 bg-white text-primary-600 rounded-lg font-semibold border-2 border-primary-600 hover:bg-primary-50 transition-colors"
            >
              Test Lead Form
            </a>
          </div>
        </div>
      </div>

      {/* Features Section */}
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-16">
        <div className="grid grid-cols-1 md:grid-cols-3 gap-8">
          <FeatureCard
            slug="smart-chat"
            title="Smart Chat"
            description="AI-powered chat with RAG-based knowledge retrieval for accurate answers."
            icon="💬"
          />
          <FeatureCard
            slug="voice-calling"
            title="Voice Calling"
            description="Click-to-call functionality with real-time voice AI conversation."
            icon="📞"
          />
          <FeatureCard
            slug="lead-qualification"
            title="Lead Qualification"
            description="Automated qualification flow with intelligent question sequencing."
            icon="✅"
          />
          <FeatureCard
            slug="appointment-booking"
            title="Appointment Booking"
            description="Seamless Google Calendar integration for scheduling meetings."
            icon="📅"
          />
          <FeatureCard
            slug="human-escalation"
            title="Human Escalation"
            description="Automatic transfer to human agents when needed."
            icon="👥"
          />
          <FeatureCard
            slug="outbound-calls"
            title="Outbound Calls"
            description="AI-powered outbound calling for lead follow-up."
            icon="📲"
          />
        </div>
      </div>

      {/* Dashboard link: label matches role (agent vs admin) */}
      <div className="text-center py-10">
        <a
          href={consoleEntry.href}
          className="text-primary-600 hover:text-primary-700 font-medium"
        >
          {consoleEntry.label}
        </a>
      </div>

      {/* Chat Widget: uses bot selected in Settings or NEXT_PUBLIC_DASHBOARD_BOT_ID */}
      {showWidget && <DashboardChatWidget />}
    </main>
  )
}

function FeatureCard({
  slug,
  title,
  description,
  icon,
}: {
  slug: string
  title: string
  description: string
  icon: string
}) {
  return (
    <Link
      href={`/info/${slug}`}
      className="block h-full rounded-xl shiny-border-hover group"
    >
      <div className="bg-white p-6 rounded-xl shadow-md group-hover:shadow-xl transition-shadow duration-200 h-full">
        <div className="text-4xl mb-4">{icon}</div>
        <h3 className="text-lg font-semibold text-gray-900 mb-2">{title}</h3>
        <p className="text-gray-600">{description}</p>
      </div>
    </Link>
  )
}
