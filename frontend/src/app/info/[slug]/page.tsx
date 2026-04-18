'use client'

import Link from 'next/link'
import Header from '@/components/Header'

const FEATURES: Record<
  string,
  {
    title: string
    icon: string
    description: string
    details: string[]
    longContent: string[]
  }
> = {
  'smart-chat': {
    title: 'Smart Chat',
    icon: '💬',
    description:
      'AI-powered chat with RAG-based knowledge retrieval for accurate answers.',
    details: [
      'Uses your knowledge bases to answer questions accurately.',
      'Retrieval-augmented generation (RAG) keeps responses grounded in your data.',
      'Works across web chat widget, embed, and API.',
    ],
    longContent: [
      'Our Smart Chat combines large language models with your own documents and knowledge bases. When a customer asks a question, the system retrieves the most relevant snippets and generates a precise, on-brand answer.',
      'Deploy the chat widget on your website, embed it in your app, or use the API to power custom experiences. All conversations are logged and available in the admin console for review and improvement.',
    ],
  },
  'voice-calling': {
    title: 'Voice Calling',
    icon: '📞',
    description:
      'Click-to-call functionality with real-time voice AI conversation.',
    details: [
      'Customers can start a call with one click from your website.',
      'Real-time speech-to-text and text-to-speech for natural conversations.',
      'Twilio-powered telephony with configurable numbers.',
    ],
    longContent: [
      'Add a click-to-call button anywhere on your site. When a visitor clicks, they are connected to your AI voice agent in seconds. No app download or account required.',
      'The conversation flows naturally with low latency. Our voice pipeline uses state-of-the-art STT and TTS so the AI feels responsive and human-like. You can customize the voice and language in Settings.',
    ],
  },
  'lead-qualification': {
    title: 'Lead Qualification',
    icon: '✅',
    description:
      'Automated qualification flow with intelligent question sequencing.',
    details: [
      'Define qualifying criteria and scoring in the admin console.',
      'AI asks the right questions in the right order to qualify leads.',
      'Leads are captured and scored for your sales team.',
    ],
    longContent: [
      'Set up qualifying criteria, required fields, and scoring rules in the admin Leads section. The AI follows your flow and only asks relevant questions based on previous answers.',
      'Every qualified lead is stored with full conversation history and score. Your team can filter, export, and follow up from the Leads dashboard or your CRM via integrations.',
    ],
  },
  'appointment-booking': {
    title: 'Appointment Booking',
    icon: '📅',
    description: 'Seamless Google Calendar integration for scheduling meetings.',
    details: [
      'AI can offer to book meetings during the conversation.',
      'Google Calendar integration for availability and booking.',
      'Reduces back-and-forth and no-shows with confirmed slots.',
    ],
    longContent: [
      'When the conversation reaches the right moment, the AI can suggest booking a meeting and share your availability. Connect your Google Calendar once in Settings.',
      'The visitor picks a slot and receives confirmation. You get a calendar event and the lead is updated—no double-booking or manual back-and-forth.',
    ],
  },
  'human-escalation': {
    title: 'Human Escalation',
    icon: '👥',
    description: 'Automatic transfer to human agents when needed.',
    details: [
      'Escalation rules and handoff to live agents.',
      'Context is passed so agents have full conversation history.',
      'Queue and routing for your human agent team.',
    ],
    longContent: [
      'Define when to escalate: by topic, by customer request, or when the AI is unsure. When a handoff is triggered, the conversation is routed to your agent queue with full context.',
      'Agents see the full transcript and can continue the conversation seamlessly. After the handoff, the AI can take over again or the call can stay with the agent—your choice.',
    ],
  },
  'outbound-calls': {
    title: 'Outbound Calls',
    icon: '📲',
    description: 'AI-powered outbound calling for lead follow-up.',
    details: [
      'Trigger outbound calls from the admin or API.',
      'Same voice AI for consistent follow-up and reminders.',
      'Track call outcomes and update lead status.',
    ],
    longContent: [
      'Start outbound campaigns from the admin console or via API. Upload a list of leads, choose your bot and script, and the system places calls and captures outcomes.',
      'Use the same voice and logic as your inbound flows so every touchpoint is consistent. Update lead status, schedule callbacks, or log notes automatically from the conversation.',
    ],
  },
}

export default function InfoPage({
  params,
}: {
  params: { slug: string }
}) {
  const { slug } = params
  const feature = FEATURES[slug]

  if (!feature) {
    return (
      <main className="min-h-screen bg-gradient-to-b from-gray-50 to-gray-100">
        <Header />
        <div className="max-w-3xl mx-auto px-4 py-16">
          <h1 className="text-2xl font-bold text-gray-900">Feature not found</h1>
          <p className="mt-2 text-gray-600">
            The feature you’re looking for doesn’t exist.{' '}
            <Link href="/" className="text-primary-600 hover:underline">
              Return home
            </Link>
          </p>
        </div>
      </main>
    )
  }

  return (
    <main className="min-h-screen bg-gradient-to-b from-gray-50 to-gray-100">
     <Header /> 
      <div className="flex flex-col lg:flex-row gap-8 lg:gap-16 xl:gap-20 px-4 sm:px-6 md:px-8 py-8 max-w-7xl mx-auto">
        {/* Left: feature options */}
        <aside className="lg:w-56 xl:w-64 shrink-0">
          <nav className="lg:sticky lg:top-20 space-y-1">
            <p className="text-xs font-semibold text-gray-500 uppercase tracking-wide mb-4">
              Features
            </p>
            {Object.entries(FEATURES).map(([s, f]) => (
              <Link
                key={s}
                href={`/info/${s}`}
                className={`flex items-center gap-3 px-4 py-3 rounded-xl text-left font-medium transition-colors ${
                  s === slug
                    ? 'shiny-border bg-white text-primary-600 shadow-md'
                    : 'text-gray-600 hover:bg-white hover:text-gray-900 hover:shadow-sm'
                }`}
              >
                <span className="text-xl">{f.icon}</span>
                <span>{f.title}</span>
              </Link>
            ))}
          </nav>
        </aside>

        {/* Right: main content */}
        <div className="flex-1 min-w-0">
          <article className="bg-white rounded-2xl shadow-lg">
            <div className="p-8 md:p-10">
              <div className="flex items-center gap-4 mb-4">
                <span className="text-4xl">{feature.icon}</span>
                <h1 className="text-3xl md:text-4xl font-bold text-gray-900">
                  {feature.title}
                </h1>
              </div>
              <p className="mt-4 text-lg text-gray-600">{feature.description}</p>

              <div className="mt-8 space-y-6 text-gray-700">
                {feature.longContent.map((para, i) => (
                  <p key={i} className="leading-relaxed">
                    {para}
                  </p>
                ))}
              </div>

              <h2 className="mt-10 text-lg font-semibold text-gray-900">
                Key points
              </h2>
              <ul className="mt-4 space-y-3">
                {feature.details.map((item, i) => (
                  <li key={i} className="flex gap-3 text-gray-700">
                    <span className="text-primary-500 mt-1 shrink-0">•</span>
                    <span>{item}</span>
                  </li>
                ))}
              </ul>
            </div>
          </article>
        </div>
      </div>
    </main>
  )
}
