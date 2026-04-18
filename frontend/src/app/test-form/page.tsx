'use client'
import { useState } from 'react'
import { useRouter } from 'next/navigation'
import { createLead, initiateOutboundCall } from '@/lib/api'
import Header from '@/components/Header'

const PROJECT_TYPES = [
  'Web Application',
  'Mobile App',
  'API/Backend',
  'Data/AI Solution',
  'E-commerce',
  'Other',
]

const BUDGET_RANGES = [
  'Under $10k',
  '$10k - $50k',
  '$50k - $100k',
  '$100k - $250k',
  '$250k+',
  'Not determined',
]

const TIMELINES = [
  'Immediately',
  '1-3 months',
  '3-6 months',
  '6+ months',
  'Not sure',
]

const SERVICES = [
  'Custom Development',
  'UI/UX Design',
  'Mobile Development',
  'API Development',
  'Cloud Infrastructure',
  'AI/ML Solutions',
  'Maintenance & Support',
]

export default function TestFormPage() {
  const router = useRouter()
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [submitted, setSubmitted] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const [treatAsRealLead, setTreatAsRealLead] = useState(false)
  const [formData, setFormData] = useState({
    name: '',
    email: '',
    phone: '',
    company: '',
    country: '',
    preferred_contact_time: '',
    project_type: '',
    budget_range: '',
    timeline: '',
    services_needed: [] as string[],
    description: '',
  })

  const handleChange = (
    e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>
  ) => {
    const { name, value } = e.target
    setFormData(prev => ({ ...prev, [name]: value }))
  }

  const handleServicesChange = (service: string) => {
    setFormData(prev => ({
      ...prev,
      services_needed: prev.services_needed.includes(service)
        ? prev.services_needed.filter(s => s !== service)
        : [...prev.services_needed, service],
    }))
  }

  const validatePhone = (phone: string, country?: string): boolean => {
    const p = (phone || '').trim()
    const digits = p.replace(/\D/g, '')
    if (digits.length < 10) return false
    const hasCountryCode = /\+\d{1,4}\b/.test(p)
    const hasCountry = !!(country && String(country).trim())
    return hasCountryCode || hasCountry
  }

  const validateEmail = (email: string): boolean => {
    return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test((email || '').trim())
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)

    if (!validateEmail(formData.email)) {
      setError('Please enter a valid email address.')
      return
    }
    if (!(formData.country || '').trim()) {
      setError('Country is required.')
      return
    }
    if (!validatePhone(formData.phone, formData.country)) {
      setError('Please enter a valid phone (at least 10 digits) with a country code (e.g. +91, +1) or fill in Country.')
      return
    }

    setIsSubmitting(true)
    try {
      const lead = await createLead({
        ...formData,
        is_test: !treatAsRealLead,
        page_url: window.location.href,
      })
      setSubmitted(true)

      if (treatAsRealLead && lead?.id) {
        try {
          const callRes = await initiateOutboundCall(lead.id, { force: true })
          const updatedLead = callRes?.lead
          const status = updatedLead?.status ?? 'contacted'
          setTimeout(() => alert(`Call initiated. Lead status: ${status}. Check Admin → Leads to see the updated lead.`), 100)
        } catch (callErr) {
          setTimeout(
            () =>
              alert(
                `Lead created. Call could not be started: ${callErr instanceof Error ? callErr.message : 'Unknown error'}`
              ),
            100
          )
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to submit form')
    } finally {
      setIsSubmitting(false)
    }
  }

  if (submitted) {
    return (
      <div className="min-h-screen bg-gray-50 flex flex-col">
        <Header />
        <div className="flex-1 flex items-center justify-center p-4">
        <div className="max-w-md w-full bg-white rounded-xl shadow-lg p-8 text-center">
          <div className="flex items-center justify-center gap-2 text-yellow-600 mb-4">
            <svg className="w-4 h-4 shrink-0" fill="currentColor" viewBox="0 0 20 20" aria-hidden>
              <path fillRule="evenodd" d="M8.257 3.099c.765-1.36 2.722-1.36 3.486 0l5.58 9.92c.75 1.334-.213 2.98-1.742 2.98H4.42c-1.53 0-2.493-1.646-1.743-2.98l5.58-9.92zM11 13a1 1 0 11-2 0 1 1 0 012 0zm-1-8a1 1 0 00-1 1v3a1 1 0 002 0V6a1 1 0 00-1-1z" clipRule="evenodd" />
            </svg>
            <span className="text-xs font-semibold uppercase tracking-wide">Test mode</span>
          </div>
          <div className="w-16 h-16 bg-green-100 rounded-full flex items-center justify-center mx-auto mb-4">
            <svg className="w-8 h-8 text-green-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" />
            </svg>
          </div>
          <h2 className="text-2xl font-bold text-gray-900 mb-2">
            {treatAsRealLead ? 'Lead Submitted!' : 'Test Lead Submitted!'}
          </h2>
          <p className="text-gray-600 mb-6">
            {treatAsRealLead
              ? 'Your lead has been created and the call has been initiated automatically.'
              : 'Your test lead has been created. Test leads are not called; use "Treat as real lead" below to test outbound calls.'}
          </p>
          <div className="space-y-3">
            <button
              onClick={() => {
                setSubmitted(false)
                setTreatAsRealLead(false)
                setFormData({
                  name: '',
                  email: '',
                  phone: '',
                  company: '',
                  country: '',
                  preferred_contact_time: '',
                  project_type: '',
                  budget_range: '',
                  timeline: '',
                  services_needed: [],
                  description: '',
                })
              }}
              className="w-full px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 transition-colors"
            >
              Submit Another Test
            </button>
            <button
              onClick={() => router.push('/admin/leads')}
              className="w-full px-4 py-2 border border-gray-300 text-gray-700 rounded-lg hover:bg-gray-50 transition-colors"
            >
              View in Admin
            </button>
          </div>
        </div>
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-screen bg-gray-50 flex flex-col">
      <Header />

      <div className="flex-1 py-8 px-4">
        <div className="max-w-2xl mx-auto">
          <div className="bg-white rounded-xl shadow-lg p-8">
            <div className="mb-6 pb-6 border-b border-gray-100">
              <div className="flex items-center gap-2 text-yellow-600 mb-2">
                <svg className="w-5 h-5 shrink-0" fill="currentColor" viewBox="0 0 20 20" aria-hidden>
                  <path fillRule="evenodd" d="M8.257 3.099c.765-1.36 2.722-1.36 3.486 0l5.58 9.92c.75 1.334-.213 2.98-1.742 2.98H4.42c-1.53 0-2.493-1.646-1.743-2.98l5.58-9.92zM11 13a1 1 0 11-2 0 1 1 0 012 0zm-1-8a1 1 0 00-1 1v3a1 1 0 002 0V6a1 1 0 00-1-1z" clipRule="evenodd" />
                </svg>
                <span className="text-sm font-semibold uppercase tracking-wide">Test mode</span>
              </div>
              <h1 className="text-xl font-bold text-gray-900">Test Lead Form</h1>
              <p className="text-sm text-gray-600 mt-1">
                Submit a test lead to trigger the AI outbound calling flow.
              </p>
            </div>

            {error && (
              <div className="mb-6 p-4 bg-red-50 border border-red-200 rounded-lg text-red-700">
                {error}
              </div>
            )}

            <form onSubmit={handleSubmit} className="space-y-6">
            {/* Contact Information */}
            <div>
              <h3 className="text-lg font-semibold text-gray-900 mb-4">Contact Information</h3>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    Full Name *
                  </label>
                  <input
                    type="text"
                    name="name"
                    value={formData.name}
                    onChange={handleChange}
                    required
                    className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-transparent text-black"
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    Email *
                  </label>
                  <input
                    type="email"
                    name="email"
                    value={formData.email}
                    onChange={handleChange}
                    required
                    className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-transparent text-black"
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    Phone Number *
                  </label>
                  <input
                    type="tel"
                    name="phone"
                    value={formData.phone}
                    onChange={handleChange}
                    required
                    placeholder="+1 (555) 123-4567"
                    className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-transparent text-black"
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    Company
                  </label>
                  <input
                    type="text"
                    name="company"
                    value={formData.company}
                    onChange={handleChange}
                    className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-transparent text-black"
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    Country *
                  </label>
                  <input
                    type="text"
                    name="country"
                    value={formData.country}
                    onChange={handleChange}
                    required
                    placeholder="e.g. United States, India"
                    className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-transparent text-black"
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    Preferred Contact Time
                  </label>
                  <input
                    type="text"
                    name="preferred_contact_time"
                    value={formData.preferred_contact_time}
                    onChange={handleChange}
                    placeholder="e.g., Mornings, 2-5 PM EST"
                    className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-transparent text-black"
                  />
                </div>
              </div>
            </div>

            {/* Project Details */}
            <div>
              <h3 className="text-lg font-semibold text-gray-900 mb-4">Project Details</h3>
              <div className="space-y-4">
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    Project Type
                  </label>
                  <select
                    name="project_type"
                    value={formData.project_type}
                    onChange={handleChange}
                    className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-transparent text-black"
                  >
                    <option value="">Select a project type</option>
                    {PROJECT_TYPES.map(type => (
                      <option key={type} value={type}>{type}</option>
                    ))}
                  </select>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-1">
                      Budget Range
                    </label>
                    <select
                      name="budget_range"
                      value={formData.budget_range}
                      onChange={handleChange}
                      className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-transparent text-black"
                    >
                      <option value="">Select budget range</option>
                      {BUDGET_RANGES.map(range => (
                        <option key={range} value={range}>{range}</option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-1">
                      Timeline
                    </label>
                    <select
                      name="timeline"
                      value={formData.timeline}
                      onChange={handleChange}
                      className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-transparent text-black"
                    >
                      <option value="">Select timeline</option>
                      {TIMELINES.map(timeline => (
                        <option key={timeline} value={timeline}>{timeline}</option>
                      ))}
                    </select>
                  </div>
                </div>

                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-2">
                    Services Needed
                  </label>
                  <div className="grid grid-cols-2 gap-2">
                    {SERVICES.map(service => (
                      <label key={service} className="flex items-center gap-2 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={formData.services_needed.includes(service)}
                          onChange={() => handleServicesChange(service)}
                          className="w-4 h-4 text-primary-600 rounded focus:ring-primary-500"
                        />
                        <span className="text-sm text-gray-700">{service}</span>
                      </label>
                    ))}
                  </div>
                </div>

                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    Project Description
                  </label>
                  <textarea
                    name="description"
                    value={formData.description}
                    onChange={handleChange}
                    rows={4}
                    placeholder="Describe your project requirements..."
                    className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-transparent resize-none"
                  />
                </div>

                <div className="rounded-lg border border-amber-200 bg-amber-50/50 p-4">
                  <label className="flex items-center gap-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={treatAsRealLead}
                      onChange={(e) => setTreatAsRealLead(e.target.checked)}
                      className="w-4 h-4 text-primary-600 rounded focus:ring-primary-500"
                    />
                    <span className="text-sm font-medium text-gray-800">
                      Treat as real lead (AI will call this number)
                    </span>
                  </label>
                  <p className="text-xs text-gray-600 mt-1.5 ml-6">
                    {treatAsRealLead
                      ? 'This lead will be eligible for outbound calls after qualification. Ensure Twilio is configured.'
                      : 'Leave unchecked for test-only leads (no call will be placed).'}
                  </p>
                </div>
              </div>
            </div>

            {/* Submit */}
            <div className="pt-4">
              <button
                type="submit"
                disabled={isSubmitting}
                className="w-full px-6 py-3 bg-primary-600 text-white font-semibold rounded-lg hover:bg-primary-700 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
              >
                {isSubmitting ? 'Submitting...' : treatAsRealLead ? 'Submit Lead' : 'Submit Test Lead'}
              </button>
              <p className="text-sm text-gray-500 mt-2 text-center">
                {treatAsRealLead
                  ? 'Creates a real lead; the AI will call when scheduled (after qualification).'
                  : 'Creates a test lead (no outbound call).'}
              </p>
            </div>
            </form>
          </div>
        </div>
      </div>
    </div>
  )
}
