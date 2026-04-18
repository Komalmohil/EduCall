'use client'

import { useState, useEffect, useMemo } from 'react'
import { useSearchParams } from 'next/navigation'
import { getBookings, getAdminConfig, getLead, Lead } from '@/lib/api'
import { ChevronLeft, ChevronRight, Calendar as CalendarIcon, X, User, Mail, Phone, Building2, Clock } from 'lucide-react'

const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
const DEFAULT_BUSINESS_TZ = 'Asia/Kolkata'
const MAX_VISIBLE_PER_DAY = 2

// Backend sends slot in UTC (often without 'Z'). Treat as UTC so display in business TZ is correct.
function parseUtc(iso: string | null | undefined): Date | null {
  if (!iso) return null
  const s = String(iso).trim()
  if (!s) return null
  const hasTz = /Z|[+-]\d{2}:?\d{2}$/.test(s)
  const normalized = hasTz ? s : s.replace(/\.\d{3}$/, '') + 'Z'
  const d = new Date(normalized)
  return isNaN(d.getTime()) ? null : d
}

function formatSlot(lead: Lead, timeZone: string): string {
  const d = parseUtc(lead.booking_slot_start || lead.booked_at)
  if (!d) return 'Time TBD'
  return d.toLocaleString('en-IN', { timeZone, dateStyle: 'medium', timeStyle: 'short' })
}

function formatTimeOnly(lead: Lead, timeZone: string): string {
  const d = parseUtc(lead.booking_slot_start || lead.booked_at)
  if (!d) return '--'
  return d.toLocaleTimeString('en-IN', { timeZone, hour: 'numeric', minute: '2-digit' })
}

function getEventDateKey(lead: Lead, timeZone: string): string {
  const d = parseUtc(lead.booking_slot_start || lead.booked_at)
  if (!d) return ''
  const formatter = new Intl.DateTimeFormat('en-CA', { timeZone, year: 'numeric', month: '2-digit', day: '2-digit' })
  const parts = formatter.formatToParts(d)
  const y = parts.find((p) => p.type === 'year')?.value ?? ''
  const m = parts.find((p) => p.type === 'month')?.value ?? ''
  const day = parts.find((p) => p.type === 'day')?.value ?? ''
  return `${y}-${m}-${day}`
}

export default function CalendarPage() {
  const searchParams = useSearchParams()
  const leadIdFromUrl = searchParams.get('leadId')
  const [viewYear, setViewYear] = useState(() => new Date().getFullYear())
  const [viewMonth, setViewMonth] = useState(() => new Date().getMonth())
  const [bookings, setBookings] = useState<Lead[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [selectedBooking, setSelectedBooking] = useState<Lead | null>(null)
  const [businessTimezone, setBusinessTimezone] = useState(DEFAULT_BUSINESS_TZ)
  // When set, show day panel: left = list of bookings for that day, right = detail
  const [dayListDateKey, setDayListDateKey] = useState<string | null>(null)

  useEffect(() => {
    getAdminConfig()
      .then((c) => setBusinessTimezone(c.business_hours_timezone || DEFAULT_BUSINESS_TZ))
      .catch(() => {})
  }, [])

  useEffect(() => {
    if (!leadIdFromUrl) return
    getLead(leadIdFromUrl)
      .then((lead) => {
        setSelectedBooking(lead)
        const d = parseUtc(lead.booking_slot_start || lead.booked_at)
        if (d && businessTimezone) {
          const formatter = new Intl.DateTimeFormat('en-CA', { timeZone: businessTimezone, year: 'numeric', month: '2-digit' })
          const parts = formatter.formatToParts(d)
          const y = parts.find((p) => p.type === 'year')?.value
          const m = parts.find((p) => p.type === 'month')?.value
          if (y && m) {
            setViewYear(parseInt(y, 10))
            setViewMonth(parseInt(m, 10) - 1)
          }
        }
      })
      .catch(() => {})
  }, [leadIdFromUrl, businessTimezone])

  const monthStart = useMemo(() => new Date(viewYear, viewMonth, 1), [viewYear, viewMonth])
  const monthEnd = useMemo(() => new Date(viewYear, viewMonth + 1, 0), [viewYear, viewMonth])
  const startStr = `${viewYear}-${String(viewMonth + 1).padStart(2, '0')}-01`
  const endStr = `${viewYear}-${String(viewMonth + 1).padStart(2, '0')}-${String(monthEnd.getDate()).padStart(2, '0')}`

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    getBookings(startStr, endStr)
      .then((data) => {
        if (!cancelled) setBookings(data)
      })
      .catch((err) => {
        if (!cancelled) setError(err?.message || 'Failed to load bookings')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => { cancelled = true }
  }, [startStr, endStr])

  const bookingsByDate = useMemo(() => {
    const map: Record<string, Lead[]> = {}
    for (const b of bookings) {
      const key = getEventDateKey(b, businessTimezone)
      if (!key) continue
      if (!map[key]) map[key] = []
      map[key].push(b)
    }
    // Sort each day's bookings by slot time
    for (const key of Object.keys(map)) {
      map[key].sort((a, b) => {
        const ta = parseUtc(a.booking_slot_start || a.booked_at)?.getTime() ?? 0
        const tb = parseUtc(b.booking_slot_start || b.booked_at)?.getTime() ?? 0
        return ta - tb
      })
    }
    return map
  }, [bookings, businessTimezone])

  const dayListBookings = dayListDateKey ? (bookingsByDate[dayListDateKey] ?? []) : []
  const closeDayPanel = () => {
    setDayListDateKey(null)
    setSelectedBooking(null)
  }
  const openDayPanel = (dateKey: string, dayBookings: Lead[]) => {
    setDayListDateKey(dateKey)
    setSelectedBooking(dayBookings[MAX_VISIBLE_PER_DAY] ?? dayBookings[0] ?? null)
  }

  const calendarGrid = useMemo(() => {
    const firstDay = monthStart.getDay()
    const daysInMonth = monthEnd.getDate()
    const prevMonthEnd = new Date(viewYear, viewMonth, 0).getDate()
    const rows: { day: number; isCurrentMonth: boolean; dateKey: string }[][] = []
    let row: { day: number; isCurrentMonth: boolean; dateKey: string }[] = []
    let dayCount = 1
    let nextMonthDay = 1
    const totalCells = Math.ceil((firstDay + daysInMonth) / 7) * 7
    for (let i = 0; i < totalCells; i++) {
      if (i < firstDay) {
        const d = prevMonthEnd - firstDay + i + 1
        const pm = viewMonth === 0 ? 11 : viewMonth - 1
        const py = viewMonth === 0 ? viewYear - 1 : viewYear
        row.push({
          day: d,
          isCurrentMonth: false,
          dateKey: `${py}-${String(pm + 1).padStart(2, '0')}-${String(d).padStart(2, '0')}`,
        })
      } else if (dayCount <= daysInMonth) {
        row.push({
          day: dayCount,
          isCurrentMonth: true,
          dateKey: `${viewYear}-${String(viewMonth + 1).padStart(2, '0')}-${String(dayCount).padStart(2, '0')}`,
        })
        dayCount++
      } else {
        const pm = viewMonth === 11 ? 0 : viewMonth + 1
        const py = viewMonth === 11 ? viewYear + 1 : viewYear
        row.push({
          day: nextMonthDay,
          isCurrentMonth: false,
          dateKey: `${py}-${String(pm + 1).padStart(2, '0')}-${String(nextMonthDay).padStart(2, '0')}`,
        })
        nextMonthDay++
      }
      if (row.length === 7) {
        rows.push(row)
        row = []
      }
    }
    if (row.length) rows.push(row)
    return rows
  }, [viewYear, viewMonth, monthStart, monthEnd])

  const monthLabel = monthStart.toLocaleString(undefined, { month: 'long', year: 'numeric' })

  const goPrev = () => {
    if (viewMonth === 0) {
      setViewMonth(11)
      setViewYear((y) => y - 1)
    } else setViewMonth((m) => m - 1)
  }
  const goNext = () => {
    if (viewMonth === 11) {
      setViewMonth(0)
      setViewYear((y) => y + 1)
    } else setViewMonth((m) => m + 1)
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <h2 className="text-2xl font-bold text-gray-900">Calendar</h2>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={goPrev}
            className="p-2 rounded-lg border border-gray-300 bg-white hover:bg-gray-50 transition-colors"
            aria-label="Previous month"
          >
            <ChevronLeft size={20} />
          </button>
          <span className="min-w-[180px] text-center font-semibold text-gray-800">
            {monthLabel}
          </span>
          <button
            type="button"
            onClick={goNext}
            className="p-2 rounded-lg border border-gray-300 bg-white hover:bg-gray-50 transition-colors"
            aria-label="Next month"
          >
            <ChevronRight size={20} />
          </button>
        </div>
      </div>

      {error && (
        <div className="bg-red-50 border border-red-200 rounded-lg p-4 text-red-700">
          {error}
        </div>
      )}

      <div className="bg-white rounded-xl border border-gray-200 shadow-sm overflow-hidden">
        <div className="grid grid-cols-7 border-b border-gray-200 bg-gray-50/80">
          {WEEKDAYS.map((d) => (
            <div
              key={d}
              className="py-3 text-center text-xs font-semibold text-gray-500 uppercase tracking-wider"
            >
              {d}
            </div>
          ))}
        </div>
        <div className="divide-y divide-gray-100">
          {calendarGrid.map((weekRow, rowIdx) => (
            <div key={rowIdx} className="grid grid-cols-7 min-h-[70px] sm:min-h-[90px]">
              {weekRow.map(({ day, isCurrentMonth, dateKey }) => {
                const dayBookings = bookingsByDate[dateKey] || []
                const isToday =
                  dateKey ===
                  `${new Date().getFullYear()}-${String(new Date().getMonth() + 1).padStart(2, '0')}-${String(new Date().getDate()).padStart(2, '0')}`
                return (
                  <div
                    key={dateKey}
                    className={`border-r border-gray-100 last:border-r-0 p-2 flex flex-col ${isCurrentMonth ? 'bg-white' : 'bg-gray-50/50'
                      } ${isToday ? 'ring-inset ring-2 ring-primary-500/30' : ''}`}
                  >
                    <span
                      className={`text-sm font-medium mb-1 ${isCurrentMonth ? 'text-gray-900' : 'text-gray-400'
                        } ${isToday ? 'text-primary-600' : ''}`}
                    >
                      {day}
                    </span>
                    <div className="flex-1 space-y-1 overflow-auto">
                      {loading ? (
                        rowIdx === 0 && day === 1 ? (
                          <div className="text-xs text-gray-400">Loading…</div>
                        ) : null
                      ) : (
                        dayBookings.slice(0, MAX_VISIBLE_PER_DAY).map((b) => (
                          <button
                            key={b.id}
                            type="button"
                            onClick={() => setSelectedBooking(b)}
                            className="w-full text-left px-2 py-1.5 rounded-md bg-primary-50 hover:bg-primary-100 border border-primary-200/60 text-xs font-medium text-primary-800 truncate transition-colors"
                            title={`${b.name} – ${formatSlot(b, businessTimezone)}`}
                          >
                            <span className="block truncate">{b.name}</span>
                            <span className="block truncate text-primary-600 text-[10px]">
                              {formatTimeOnly(b, businessTimezone)}
                            </span>
                          </button>
                        ))
                      )}
                      {!loading && dayBookings.length > MAX_VISIBLE_PER_DAY && (
                        <button
                          type="button"
                          onClick={() => openDayPanel(dateKey, dayBookings)}
                          className="w-full text-left text-[10px] font-medium text-primary-600 hover:text-primary-700 hover:underline pl-1 py-0.5"
                        >
                          +{dayBookings.length - MAX_VISIBLE_PER_DAY} more
                        </button>
                      )}
                    </div>
                  </div>
                )
              })}
            </div>
          ))}
        </div>
      </div>

      {/* Day panel: header (date + close) on top, then list left + detail right */}
      {dayListDateKey && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50"
          onClick={closeDayPanel}
          role="dialog"
          aria-modal="true"
          aria-labelledby="day-panel-title"
        >
          <div
            className="bg-white rounded-xl shadow-2xl w-full max-w-2xl h-[60vh] max-h-[480px] overflow-hidden flex flex-col"
            onClick={(e) => e.stopPropagation()}
          >
            {/* Top bar: date left, close right */}
            <div className="flex items-center justify-between shrink-0 px-5 py-4 border-b border-gray-200 bg-gray-50/80">
              <h2 id="day-panel-title" className="text-lg font-semibold text-gray-900">
                {dayListDateKey && (() => {
                  const [y, m, d] = dayListDateKey.split('-')
                  const dt = new Date(parseInt(y, 10), parseInt(m, 10) - 1, parseInt(d, 10))
                  return dt.toLocaleDateString(undefined, { weekday: 'long', month: 'short', day: 'numeric', year: 'numeric' })
                })()}
              </h2>
              <button
                type="button"
                onClick={closeDayPanel}
                className="p-2 -m-2 rounded-lg hover:bg-gray-200 text-gray-500 hover:text-gray-700 transition-colors"
                aria-label="Close"
              >
                <X size={22} strokeWidth={2} />
              </button>
            </div>

            {/* Content: list | detail (stack on narrow screens) */}
            <div className="flex-1 flex flex-col sm:flex-row min-h-0">
              <div className="w-full sm:w-40 shrink-0 border-b sm:border-b-0 sm:border-r border-gray-200 overflow-y-auto bg-gray-50/50 flex flex-col max-h-32 sm:max-h-none">
                <p className="px-3 py-2 text-xs font-medium text-gray-500 uppercase tracking-wider">Bookings</p>
                <ul className="flex-1 overflow-y-auto p-2 space-y-1 min-h-0">
                  {dayListBookings.map((b) => (
                    <li key={b.id}>
                      <button
                        type="button"
                        onClick={() => setSelectedBooking(b)}
                        className={`w-full text-left px-3 py-2.5 rounded-lg text-sm transition-colors ${selectedBooking?.id === b.id ? 'bg-primary-100 border border-primary-200 text-primary-900 font-medium shadow-sm' : 'hover:bg-gray-100 border border-transparent text-gray-800'}`}
                      >
                        <span className="block truncate font-medium">{b.name}</span>
                        <span className="block text-xs text-gray-500 mt-0.5">{formatTimeOnly(b, businessTimezone)}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
              <div className="flex-1 overflow-y-auto min-w-0 p-5">
                {selectedBooking ? (
                  <div className="max-w-md">
                    <div className="flex items-start gap-4">
                      <div className="w-12 h-12 rounded-full bg-primary-100 flex items-center justify-center shrink-0">
                        <User size={24} className="text-primary-600" />
                      </div>
                      <div className="min-w-0">
                        <p className="font-semibold text-gray-900 text-lg">{selectedBooking.name}</p>
                        <p className="text-sm text-gray-500 mt-0.5">{selectedBooking.source}</p>
                      </div>
                    </div>
                    <div className="mt-6 space-y-3 text-sm">
                      <div className="flex items-center gap-3 text-gray-700">
                        <Mail size={18} className="text-gray-400 shrink-0" />
                        <a href={`mailto:${selectedBooking.email}`} className="text-primary-600 hover:underline truncate">
                          {selectedBooking.email}
                        </a>
                      </div>
                      {selectedBooking.phone && String(selectedBooking.phone).trim() !== '' && (
                        <div className="flex items-center gap-3 text-gray-700">
                          <Phone size={18} className="text-gray-400 shrink-0" />
                          <a href={`tel:${selectedBooking.phone}`} className="text-primary-600 hover:underline">
                            {selectedBooking.phone}
                          </a>
                        </div>
                      )}
                      {selectedBooking.company && (
                        <div className="flex items-center gap-3 text-gray-700">
                          <Building2 size={18} className="text-gray-400 shrink-0" />
                          <span>{selectedBooking.company}</span>
                        </div>
                      )}
                    </div>
                    <div className="mt-6 pt-4 border-t border-gray-100">
                      <div className="flex items-center gap-2 text-gray-700 mb-1">
                        <Clock size={18} className="text-gray-400 shrink-0" />
                        <span className="font-medium">Scheduled time</span>
                      </div>
                      <p className="text-sm text-gray-600 mt-1">{formatSlot(selectedBooking, businessTimezone)}</p>
                    </div>
                    {selectedBooking.booking_status && (
                      <p className="mt-4 text-sm">
                        <span className="text-gray-500">Status:</span>{' '}
                        <span className="font-medium text-green-700">{selectedBooking.booking_status}</span>
                      </p>
                    )}
                    {selectedBooking.notes && (
                      <div className="mt-6 pt-4 border-t border-gray-100">
                        <p className="text-xs text-gray-500 uppercase tracking-wider mb-2">Notes</p>
                        <p className="text-sm text-gray-700">{selectedBooking.notes}</p>
                      </div>
                    )}
                  </div>
                ) : (
                  <p className="text-sm text-gray-500">Select a booking from the list.</p>
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Single booking detail modal (when clicking one of the 2 visible cards) */}
      {selectedBooking && !dayListDateKey && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50"
          onClick={() => setSelectedBooking(null)}
          role="dialog"
          aria-modal="true"
          aria-labelledby="booking-detail-title"
        >
          <div
            className="bg-white rounded-xl shadow-xl max-w-md w-full max-h-[90vh] overflow-hidden flex flex-col"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between px-6 py-4 border-b border-gray-200">
              <h3 id="booking-detail-title" className="text-lg font-semibold text-gray-900 flex items-center gap-2">
                <CalendarIcon size={20} className="text-primary-600" />
                Booking details
              </h3>
              <button
                type="button"
                onClick={() => setSelectedBooking(null)}
                className="p-2 rounded-lg hover:bg-gray-100 text-gray-500"
                aria-label="Close"
              >
                <X size={20} />
              </button>
            </div>
            <div className="px-6 py-4 overflow-y-auto space-y-4">
              <div className="flex items-start gap-3">
                <div className="w-10 h-10 rounded-full bg-primary-100 flex items-center justify-center shrink-0">
                  <User size={20} className="text-primary-600" />
                </div>
                <div>
                  <p className="font-medium text-gray-900">{selectedBooking.name}</p>
                  <p className="text-sm text-gray-500">{selectedBooking.source}</p>
                </div>
              </div>
              <div className="space-y-2 text-sm">
                <div className="flex items-center gap-2 text-gray-700">
                  <Mail size={16} className="text-gray-400 shrink-0" />
                  <a href={`mailto:${selectedBooking.email}`} className="text-primary-600 hover:underline">
                    {selectedBooking.email}
                  </a>
                </div>
                {selectedBooking.phone && String(selectedBooking.phone).trim() !== '' && (
                  <div className="flex items-center gap-2 text-gray-700">
                    <Phone size={16} className="text-gray-400 shrink-0" />
                    <a href={`tel:${selectedBooking.phone}`} className="text-primary-600 hover:underline">
                      {selectedBooking.phone}
                    </a>
                  </div>
                )}
                {selectedBooking.company && (
                  <div className="flex items-center gap-2 text-gray-700">
                    <Building2 size={16} className="text-gray-400 shrink-0" />
                    <span>{selectedBooking.company}</span>
                  </div>
                )}
              </div>
              <div className="pt-2 border-t border-gray-100">
                <div className="flex items-center gap-2 text-gray-700 mb-1">
                  <Clock size={16} className="text-gray-400 shrink-0" />
                  <span className="font-medium">Scheduled time</span>
                </div>
                <p className="text-sm text-gray-600">{formatSlot(selectedBooking, businessTimezone)}</p>
              </div>
              {selectedBooking.booking_status && (
                <p className="text-sm">
                  <span className="text-gray-500">Status:</span>{' '}
                  <span className="font-medium text-green-700">{selectedBooking.booking_status}</span>
                </p>
              )}
              {selectedBooking.notes && (
                <div className="pt-2 border-t border-gray-100">
                  <p className="text-xs text-gray-500 uppercase tracking-wider mb-1">Notes</p>
                  <p className="text-sm text-gray-700">{selectedBooking.notes}</p>
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
