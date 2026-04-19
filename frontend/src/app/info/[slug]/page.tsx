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
    title: 'Smart chat',
    icon: '💬',
    description:
      'AI chat grounded in your catalogs, policies, and FAQs so prospective students get trustworthy answers.',
    details: [
      'Uses your knowledge bases for programs, admissions, and campus life.',
      'Retrieval-augmented generation (RAG) keeps answers aligned with your materials.',
      'Works in the website widget, embeds, and internal tools.',
    ],
    longContent: [
      'EduCall combines large language models with your own documents—viewbooks, requirement sheets, and policy PDFs. When a student asks about deadlines, prerequisites, or tuition, the assistant pulls the right passages and responds in clear language.',
      'Deploy the chat widget on recruitment pages, embed it in your applicant portal, or connect via API. Conversations are logged so admissions can review trends and improve prompts over time.',
    ],
  },
  'voice-calling': {
    title: 'Voice counseling',
    icon: '📞',
    description:
      'Natural voice conversations for students who prefer to talk instead of type.',
    details: [
      'One-click voice from your website or campaigns.',
      'Low-latency speech-to-text and text-to-speech tuned for clarity.',
      'Twilio-backed telephony with numbers you control.',
    ],
    longContent: [
      'Add voice alongside chat so families can ask nuanced questions out loud. EduCall connects them to the same knowledge base as your text experience, keeping messaging consistent.',
      'Counselors can take over from the queue when a conversation needs a human voice. Settings let you choose languages, voices, and escalation paths that match your institution.',
    ],
  },
  'admission-readiness': {
    title: 'Admission readiness',
    icon: '✅',
    description:
      'Structured criteria and scoring so your team sees which students are ready for the next step.',
    details: [
      'Configure admission criteria and weighting in the admin console.',
      'The assistant gathers the right details in a conversational flow.',
      'Student records stay organized with transcripts and fit signals.',
    ],
    longContent: [
      'Define what “ready” means for your institution—GPA bands, program interest, geography, or custom fields. EduCall’s assistant follows your playbook and only asks what still matters based on prior answers.',
      'Each record includes conversation history and qualification signals so counselors prioritize outreach. Export to your CRM or SIS, or trigger automated follow-up when a student hits your thresholds.',
    ],
  },
  'appointment-booking': {
    title: 'Campus and advisor visits',
    icon: '📅',
    description: 'Google Calendar scheduling for tours, advising blocks, and info sessions.',
    details: [
      'Offer slots when the conversation shows strong interest.',
      'Google Calendar keeps availability accurate.',
      'Fewer email threads and more confirmed visits.',
    ],
    longContent: [
      'When a student is ready to visit or meet an advisor, EduCall can surface real-time availability. Connect Google Calendar once in Settings and the assistant handles the rest.',
      'Students receive confirmations instantly, and your team sees the booking tied to the student record—no double-booking or manual copy/paste.',
    ],
  },
  'human-escalation': {
    title: 'Counselor handoff',
    icon: '👥',
    description: 'Escalate to a live counselor with full context when empathy or judgment is required.',
    details: [
      'Rules for sensitive topics, VIP segments, or “talk to a person” requests.',
      'Counselors inherit the full transcript and student metadata.',
      'Queue views show who is waiting and how long they have been on hold.',
    ],
    longContent: [
      'Choose when to route chats or calls to humans—visa questions, financial hardship, or competitive programs are common triggers. EduCall packages the entire thread for the counselor who accepts.',
      'After the handoff, counselors can pass control back to the AI for routine follow-ups, or keep the conversation human-led. You stay in control of the experience.',
    ],
  },
  'outbound-calls': {
    title: 'Outbound follow-up',
    icon: '📲',
    description: 'Voice outreach that sounds like your front office, not a robocall.',
    details: [
      'Trigger calls from the admin console or your systems via API.',
      'Same assistant persona as inbound experiences.',
      'Statuses update automatically from call outcomes.',
    ],
    longContent: [
      'Remind students about incomplete applications, event RSVPs, or document deadlines. EduCall places the call, captures disposition, and updates the student timeline.',
      'Because outbound uses the same bots and knowledge as inbound, answers stay consistent with what students already heard on your website chat.',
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
