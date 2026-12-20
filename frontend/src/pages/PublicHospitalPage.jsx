import React, { useCallback, useEffect, useRef, useState } from 'react'
import {
  ArrowRight,
  Building2,
  CalendarCheck,
  CheckCircle2,
  Clock,
  Eye,
  EyeOff,
  FileText,
  HeartPulse,
  Lock,
  Mail,
  MapPin,
  MessageCircle,
  Moon,
  Phone,
  ShieldCheck,
  Stethoscope,
  Sun,
  X,
} from 'lucide-react'
import { apiFetch, connectDashboardWS, resolveAssetUrl, setToken } from '../api'
import { getISTDateString } from '../utils/date'

const DAY_ORDER = [
  { key: 'mon', label: 'Monday' },
  { key: 'tue', label: 'Tuesday' },
  { key: 'wed', label: 'Wednesday' },
  { key: 'thu', label: 'Thursday' },
  { key: 'fri', label: 'Friday' },
  { key: 'sat', label: 'Saturday' },
  { key: 'sun', label: 'Sunday' },
]

const SHORT_DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

const LIVE_EVENTS = new Set([
  'doctor_updated',
  'schedule_updated',
  'hospital_updated',
  'knowledge_updated',
  'appointment_created',
  'appointment_updated',
  'appointment_rescheduled',
])

function formatHours(value) {
  if (!value) return 'Closed'
  const str = String(value).trim()
  if (str.toLowerCase() === 'closed') return 'Closed'
  const m = str.match(/^(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})$/)
  if (!m) return str
  const fmt = (hh, mm) => {
    const h = Number(hh)
    const ampm = h >= 12 ? 'PM' : 'AM'
    const h12 = h % 12 || 12
    return `${h12}:${mm} ${ampm}`
  }
  return `${fmt(m[1], m[2])} – ${fmt(m[3], m[4])}`
}

function formatSingleTime(hhmm) {
  if (!hhmm) return ''
  const [hh, mm] = String(hhmm).split(':')
  const h = Number(hh)
  if (!Number.isFinite(h)) return hhmm
  const ampm = h >= 12 ? 'PM' : 'AM'
  return `${h % 12 || 12}:${mm} ${ampm}`
}

function summarizeDoctorSchedules(schedules = []) {
  const open = schedules.filter((s) => !s.is_closed && (s.morning_start || s.evening_start))
  if (open.length === 0) return 'Schedule by appointment'
  const groups = new Map()
  for (const s of open) {
    const parts = []
    if (s.morning_start && s.morning_end) {
      parts.push(`${formatSingleTime(s.morning_start)}–${formatSingleTime(s.morning_end)}`)
    }
    if (s.evening_start && s.evening_end) {
      parts.push(`${formatSingleTime(s.evening_start)}–${formatSingleTime(s.evening_end)}`)
    }
    const label = parts.join(', ')
    if (!label) continue
    if (!groups.has(label)) groups.set(label, [])
    groups.get(label).push(SHORT_DAYS[s.day_of_week] || '')
  }
  return Array.from(groups.entries())
    .map(([hours, days]) => `${days.filter(Boolean).join(', ')}: ${hours}`)
    .slice(0, 2)
    .join(' · ')
}

const DEFAULT_TELEGRAM_URL = import.meta.env.VITE_TELEGRAM_BOT_URL || 'https://t.me/MediDesk_bot'

export default function PublicHospitalPage({
  darkMode,
  onToggleTheme,
  onAdminLogin,
  initialShowLogin = false,
  isAdminLoggedIn = false,
  onOpenAdminPortal,
}) {
  const [hospital, setHospital] = useState(null)
  const [departments, setDepartments] = useState([])
  const [doctors, setDoctors] = useState([])
  const [todaySlotsMap, setTodaySlotsMap] = useState({})
  const [publicPolicies, setPublicPolicies] = useState([])
  const [liveConnected, setLiveConnected] = useState(false)
  const [lastUpdated, setLastUpdated] = useState(null)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [logoFailed, setLogoFailed] = useState(false)
  const [failedDocPhotos, setFailedDocPhotos] = useState({})

  const [showPrivacyModal, setShowPrivacyModal] = useState(() => window.location.hash === '#privacy')
  const [showLoginModal, setShowLoginModal] = useState(initialShowLogin)

  const [loginId, setLoginId] = useState('')
  const [password, setPassword] = useState('')
  const [showPw, setShowPw] = useState(false)
  const [loginBusy, setLoginBusy] = useState(false)
  const [loginErr, setLoginErr] = useState('')
  const fetchingRef = useRef(false)

  useEffect(() => {
    setShowLoginModal(initialShowLogin)
  }, [initialShowLogin])

  const loadLiveDirectory = useCallback(async (isInitial = false) => {
    if (fetchingRef.current) return
    fetchingRef.current = true
    if (isInitial) setLoading(true)
    try {
      const [h, deps, docs, kb] = await Promise.all([
        apiFetch('/api/hospital'),
        apiFetch('/api/hospital/departments'),
        apiFetch('/api/doctors?include_inactive=false'),
        apiFetch('/api/knowledge/public').catch(() => []),
      ])
      setHospital(h)
      setLogoFailed(false)
      setDepartments((deps || []).filter((d) => d.is_active))
      const activeDocs = docs || []
      setDoctors(activeDocs)
      setPublicPolicies(kb || [])
      setLoadError('')
      setLastUpdated(new Date())

      // Fetch live today's slot availability for each active doctor in parallel
      const todayIST = getISTDateString(0)
      const slotEntries = await Promise.all(
        activeDocs.map(async (d) => {
          try {
            const info = await apiFetch(`/api/doctors/${d.id}/slots?target_date=${todayIST}`)
            const openCount = (info.slots || []).filter((s) => s.available).length
            return [d.id, { openCount, available: Boolean(info.available), reason: info.reason || '' }]
          } catch {
            return [d.id, null]
          }
        })
      )
      const slotObj = {}
      for (const [docId, val] of slotEntries) {
        if (val) slotObj[docId] = val
      }
      setTodaySlotsMap(slotObj)
    } catch {
      if (isInitial) {
        setLoadError('Live hospital directory is waking up. Please wait a few seconds...')
      }
    } finally {
      fetchingRef.current = false
      if (isInitial) setLoading(false)
    }
  }, [])

  // Initial load + visible-tab periodic fallback refresh (every 30s)
  useEffect(() => {
    loadLiveDirectory(true)
    const timer = setInterval(() => {
      if (document.visibilityState === 'visible') {
        loadLiveDirectory(false)
      }
    }, 30000)
    return () => clearInterval(timer)
  }, [loadLiveDirectory])

  // Real-time WebSocket updates: whenever admin updates doctors, departments, schedules, policies, timings, or KB docs
  useEffect(() => {
    let ws = null
    let retryTimer = null
    let unmounted = false

    const connect = () => {
      if (unmounted) return
      ws = connectDashboardWS((msg) => {
        if (!msg || LIVE_EVENTS.has(msg.event)) {
          loadLiveDirectory(false)
        }
      })
      if (!ws) {
        retryTimer = setTimeout(connect, 5000)
        return
      }
      ws.onopen = () => setLiveConnected(true)
      ws.onclose = () => {
        setLiveConnected(false)
        if (!unmounted) retryTimer = setTimeout(connect, 5000)
      }
      ws.onerror = () => {
        if (ws && ws.readyState === WebSocket.OPEN) ws.close()
      }
    }

    connect()
    return () => {
      unmounted = true
      if (retryTimer) clearTimeout(retryTimer)
      if (ws && typeof ws.close === 'function') ws.close()
    }
  }, [loadLiveDirectory])

  const hospName = hospital?.name || 'MediDesk General Hospital'
  const telegramUrl = hospital?.telegram_url || DEFAULT_TELEGRAM_URL
  const telegramHandle = hospital?.telegram_bot_username ? `@${hospital.telegram_bot_username}` : '@MediDesk_bot'
  const emergency = hospital?.emergency_contact || '108 / +91-80-4567-8999'
  const phone = hospital?.contact_phone || '+91-80-4567-8900'
  const email = hospital?.contact_email || 'care@medidesk.ai'
  const address = hospital?.address || '42 Health Avenue, Indiranagar, Bengaluru 560038'
  const facilities = hospital?.facilities || [
    '24x7 Emergency & Trauma Care',
    'ICU & Cardiac Care Unit',
    'Digital X-Ray & MRI Diagnostics',
    'In-House Pharmacy',
    'Pathology & Blood Bank',
    'Cashless Insurance Desk',
  ]
  const timings = hospital?.timings || {}
  const holidays = hospital?.holidays || []
  const cutoffHours = hospital?.policy_config?.auto_cancel_cutoff_hours ?? 2
  const maxAdvanceDays = hospital?.policy_config?.max_advance_booking_days ?? 30
  const allowSameDay = hospital?.policy_config?.allow_same_day_booking ?? true
  const updatedTimeStr = lastUpdated
    ? lastUpdated.toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit' })
    : ''

  const openManagementAccess = () => {
    if (isAdminLoggedIn && onOpenAdminPortal) {
      onOpenAdminPortal()
      return
    }
    setLoginErr('')
    setShowLoginModal(true)
  }

  const handleLoginSubmit = async (e) => {
    e.preventDefault()
    if (!loginId.trim() || !password) return
    setLoginErr('')
    setLoginBusy(true)
    try {
      const res = await apiFetch('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({ identifier: loginId.trim(), password }),
      })
      setToken(res.access_token)
      setShowLoginModal(false)
      setLoginId('')
      setPassword('')
      if (onAdminLogin) onAdminLogin(res.user)
    } catch (err) {
      setLoginErr(err.message || 'Invalid Management ID or password.')
    } finally {
      setLoginBusy(false)
    }
  }

  return (
    <div className={`min-h-screen flex flex-col bg-slate-50 text-slate-900 ${darkMode ? 'dark-theme' : ''}`}>
      {/* Sticky Official Navbar */}
      <header className="sticky top-0 z-40 bg-white/90 backdrop-blur-md border-b border-slate-200">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between gap-4">
          <a href="#top" className="flex items-center gap-2.5 shrink-0">
            <div className="w-9 h-9 rounded-xl bg-white border border-slate-200 flex items-center justify-center shadow-md shadow-teal-500/20 overflow-hidden shrink-0">
              <img
                src={hospital?.logo_url && !logoFailed ? resolveAssetUrl(hospital.logo_url) : '/hospital-logo.jpg'}
                alt={hospName}
                onError={() => setLogoFailed(true)}
                className="w-full h-full object-cover"
              />
            </div>
            <div>
              <span className="font-bold text-slate-900 text-sm sm:text-base leading-tight block">{hospName}</span>
              <span className="text-[11px] text-slate-500 hidden sm:flex items-center gap-1.5">
                <span className={`w-1.5 h-1.5 rounded-full ${liveConnected ? 'bg-emerald-500' : 'bg-amber-400'}`} />
                {liveConnected ? 'Live Directory Synced' : 'Auto-Updating Directory'}
                {updatedTimeStr ? ` · ${updatedTimeStr} IST` : ''}
              </span>
            </div>
          </a>

          <nav className="hidden lg:flex items-center gap-5 text-sm font-medium text-slate-600">
            <a href="#about" className="hover:text-teal-600 transition">About</a>
            <a href="#departments" className="hover:text-teal-600 transition">Departments</a>
            <a href="#doctors" className="hover:text-teal-600 transition">Doctors</a>
            <a href="#timings" className="hover:text-teal-600 transition">Timings</a>
            <a href="#policies" className="hover:text-teal-600 transition">Policies</a>
            <button type="button" onClick={() => setShowPrivacyModal(true)} className="hover:text-teal-600 transition">
              Privacy Policy
            </button>
          </nav>

          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={onToggleTheme}
              title={darkMode ? 'Switch to White Theme' : 'Switch to Black Theme'}
              className="p-2 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700"
            >
              {darkMode ? <Sun className="w-4 h-4 text-amber-400" /> : <Moon className="w-4 h-4" />}
            </button>

            <a
              href={telegramUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="hidden sm:inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-gradient-to-r from-teal-600 to-emerald-600 hover:from-teal-700 hover:to-emerald-700 text-white text-xs sm:text-sm font-semibold shadow-sm"
            >
              <MessageCircle className="w-4 h-4" />
              Book on Telegram
            </a>

            <button
              type="button"
              onClick={openManagementAccess}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold shadow-sm border border-slate-700"
            >
              <Lock className="w-3.5 h-3.5" />
              <span>{isAdminLoggedIn ? 'Admin Portal' : 'Management'}</span>
            </button>
          </div>
        </div>
      </header>

      <main id="top" className="flex-1">
        {/* Hero / Coverage Banner */}
        <section className="relative w-full min-h-[500px] sm:min-h-[560px] flex items-center overflow-hidden bg-slate-900">
          <img
            src="/hospital-hero.jpg"
            alt={`${hospName} building`}
            className="absolute inset-0 w-full h-full object-cover object-center"
          />
          <div className="absolute inset-0 bg-gradient-to-r from-slate-950/92 via-slate-950/70 to-teal-950/35" />

          <div className="relative z-10 max-w-7xl mx-auto px-4 sm:px-6 py-16 w-full">
            <div className="max-w-2xl space-y-5">
              <span className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-teal-500/20 border border-teal-400/40 text-teal-200 text-xs font-semibold backdrop-blur-sm">
                <HeartPulse className="w-3.5 h-3.5" />
                24×7 Emergency · Live Doctors, Schedules & Telegram Booking
              </span>
              <h1 className="text-3xl sm:text-5xl font-extrabold text-white tracking-tight leading-tight">
                {hospName}
              </h1>
              <p className="text-base sm:text-lg text-slate-200 leading-relaxed">
                Trusted multi-specialty healthcare with real-time doctor scheduling, cashless insurance support,
                and an intelligent Telegram assistant ({telegramHandle}) for instant appointment booking,
                rescheduling, and 24-hour reminders.
              </p>

              <div className="flex flex-wrap items-center gap-3 pt-2">
                <a
                  href={telegramUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-2 px-6 py-3.5 rounded-xl bg-gradient-to-r from-teal-500 to-emerald-500 hover:from-teal-600 hover:to-emerald-600 text-white font-semibold shadow-lg shadow-teal-900/40"
                >
                  <MessageCircle className="w-5 h-5" />
                  Book Appointment on Telegram
                  <ArrowRight className="w-4 h-4" />
                </a>
                <a
                  href="#doctors"
                  className="inline-flex items-center gap-2 px-5 py-3.5 rounded-xl bg-white/15 hover:bg-white/25 text-white border border-white/30 font-semibold backdrop-blur-sm"
                >
                  <Stethoscope className="w-4 h-4" />
                  View Doctors & Fees
                </a>
                <button
                  type="button"
                  onClick={() => setShowPrivacyModal(true)}
                  className="inline-flex items-center gap-1.5 px-4 py-3.5 rounded-xl text-slate-200 hover:text-white text-sm font-medium underline underline-offset-4"
                >
                  <ShieldCheck className="w-4 h-4" />
                  Privacy Policy
                </button>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-4">
                <div className="p-3 rounded-xl bg-slate-900/65 border border-white/15 backdrop-blur-sm">
                  <p className="text-xl font-bold text-white">{doctors.length}</p>
                  <p className="text-[11px] text-slate-300">Active Specialists</p>
                </div>
                <div className="p-3 rounded-xl bg-slate-900/65 border border-white/15 backdrop-blur-sm">
                  <p className="text-xl font-bold text-white">{departments.length}</p>
                  <p className="text-[11px] text-slate-300">Departments</p>
                </div>
                <div className="p-3 rounded-xl bg-slate-900/65 border border-white/15 backdrop-blur-sm">
                  <p className="text-xl font-bold text-teal-300">24×7</p>
                  <p className="text-[11px] text-slate-300">Emergency Care</p>
                </div>
                <div className="p-3 rounded-xl bg-slate-900/65 border border-white/15 backdrop-blur-sm">
                  <p className="text-xl font-bold text-emerald-300">
                    {Object.values(todaySlotsMap).reduce((sum, x) => sum + (x?.openCount || 0), 0)}
                  </p>
                  <p className="text-[11px] text-slate-300">Slots Open Today</p>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Quick Contact Strip */}
        <section className="bg-white border-b border-slate-200">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 py-5 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 text-sm">
            <div className="flex items-start gap-3">
              <span className="p-2 rounded-lg bg-rose-50 text-rose-600 shrink-0"><Phone className="w-4 h-4" /></span>
              <div>
                <p className="text-xs text-slate-500 font-medium">24×7 Emergency Helpline</p>
                <p className="font-bold text-rose-600">{emergency}</p>
              </div>
            </div>
            <div className="flex items-start gap-3">
              <span className="p-2 rounded-lg bg-teal-50 text-teal-600 shrink-0"><Phone className="w-4 h-4" /></span>
              <div>
                <p className="text-xs text-slate-500 font-medium">OPD Reception</p>
                <p className="font-semibold text-slate-900">{phone}</p>
              </div>
            </div>
            <div className="flex items-start gap-3">
              <span className="p-2 rounded-lg bg-indigo-50 text-indigo-600 shrink-0"><Mail className="w-4 h-4" /></span>
              <div>
                <p className="text-xs text-slate-500 font-medium">Email Support</p>
                <p className="font-semibold text-slate-900 break-all">{email}</p>
              </div>
            </div>
            <div className="flex items-start gap-3">
              <span className="p-2 rounded-lg bg-amber-50 text-amber-600 shrink-0"><MapPin className="w-4 h-4" /></span>
              <div>
                <p className="text-xs text-slate-500 font-medium">Hospital Address</p>
                <p className="font-medium text-slate-900 text-xs leading-snug">{address}</p>
              </div>
            </div>
          </div>
        </section>

        {loadError && (
          <div className="max-w-7xl mx-auto px-4 sm:px-6 pt-6">
            <div className="p-3 bg-amber-50 border border-amber-200 text-amber-800 text-sm rounded-xl">{loadError}</div>
          </div>
        )}

        {/* About & How Telegram Booking Works */}
        <section id="about" className="max-w-7xl mx-auto px-4 sm:px-6 py-16 space-y-12">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-10 items-center">
            <div className="space-y-4">
              <span className="text-xs font-bold uppercase tracking-wider text-teal-600">About {hospName}</span>
              <h2 className="text-2xl sm:text-3xl font-bold text-slate-900 leading-tight">
                Quality clinical care made simple with real-time AI scheduling.
              </h2>
              <p className="text-slate-600 leading-relaxed">
                {hospName} brings together experienced specialists across {departments.length || 'multiple'} clinical
                departments under one roof. Every update made by hospital management — doctors, consultation fees,
                weekly schedules, leaves, OPD timings, holidays, facilities, and policies — refreshes live on this page
                automatically.
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-2 text-sm">
                {[
                  'Real-time SQL-verified doctor slots',
                  'No app download or account signup',
                  'Automatic 24h & 2h Telegram reminders',
                  'Runtime-only chat privacy (not saved to DB)',
                ].map((item) => (
                  <div key={item} className="flex items-center gap-2 text-slate-700">
                    <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                    <span>{item}</span>
                  </div>
                ))}
              </div>
            </div>

            <div className="bg-white rounded-2xl border border-slate-200 p-6 sm:p-8 shadow-sm med-card-hover space-y-5">
              <div className="flex items-center gap-3">
                <div className="w-11 h-11 rounded-xl bg-gradient-to-br from-teal-500 to-emerald-600 text-white flex items-center justify-center med-icon-3d">
                  <MessageCircle className="w-5 h-5" />
                </div>
                <div>
                  <h3 className="font-bold text-slate-900">Book Instantly on Telegram</h3>
                  <p className="text-xs text-slate-500">{telegramHandle} · Available 24/7</p>
                </div>
              </div>
              <ol className="space-y-3 text-sm text-slate-700">
                {[
                  { n: '1', t: 'Open the MediDesk Telegram Bot', d: 'Tap the button below and press Start in Telegram.' },
                  { n: '2', t: 'Describe symptoms or pick a doctor', d: 'Type e.g. "fever", "Book Dr. Ramesh tomorrow", or tap buttons.' },
                  { n: '3', t: 'Choose a live available slot', d: 'Every morning and evening open slot is shown in real time.' },
                  { n: '4', t: 'Confirm details & get your token', d: 'Receive instant token ID plus automatic 24h & 2h reminders.' },
                ].map((step) => (
                  <li key={step.n} className="flex items-start gap-3">
                    <span className="w-6 h-6 rounded-full bg-teal-50 text-teal-700 font-bold text-xs flex items-center justify-center shrink-0 mt-0.5 border border-teal-200">
                      {step.n}
                    </span>
                    <div>
                      <p className="font-semibold text-slate-900">{step.t}</p>
                      <p className="text-xs text-slate-500">{step.d}</p>
                    </div>
                  </li>
                ))}
              </ol>
              <a
                href={telegramUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="w-full inline-flex items-center justify-center gap-2 px-5 py-3 rounded-xl bg-gradient-to-r from-teal-600 to-emerald-600 hover:from-teal-700 hover:to-emerald-700 text-white font-semibold shadow-sm"
              >
                <MessageCircle className="w-4 h-4" />
                Open {telegramHandle} to Book
                <ArrowRight className="w-4 h-4" />
              </a>
            </div>
          </div>
        </section>

        {/* Live Departments */}
        <section id="departments" className="bg-white border-y border-slate-200 py-16">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 space-y-8">
            <div className="text-center max-w-2xl mx-auto space-y-2">
              <span className="text-xs font-bold uppercase tracking-wider text-teal-600">Clinical Specialties · Live</span>
              <h2 className="text-2xl sm:text-3xl font-bold text-slate-900">Our Departments ({departments.length})</h2>
              <p className="text-sm text-slate-500">Automatically updated whenever hospital departments change</p>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-5">
              {departments.map((d) => {
                const docCount = doctors.filter((doc) => doc.department_id === d.id).length
                return (
                  <div key={d.id} className="p-5 rounded-2xl bg-slate-50 border border-slate-200 med-card-hover space-y-2.5">
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2.5">
                        <span className="w-9 h-9 rounded-xl bg-teal-50 text-teal-600 border border-teal-200 flex items-center justify-center shrink-0">
                          <Building2 className="w-4 h-4" />
                        </span>
                        <h3 className="font-bold text-slate-900">{d.name}</h3>
                      </div>
                      {d.floor_location && (
                        <span className="px-2 py-0.5 text-[11px] rounded-full bg-white border border-slate-200 text-slate-600">
                          {d.floor_location}
                        </span>
                      )}
                    </div>
                    <p className="text-xs text-slate-600 leading-relaxed">{d.description || 'Comprehensive outpatient and specialist care.'}</p>
                    <p className="text-[11px] font-semibold text-teal-700">
                      {docCount} Active {docCount === 1 ? 'Doctor' : 'Doctors'}
                    </p>
                  </div>
                )
              })}
              {!loading && departments.length === 0 && (
                <p className="col-span-full text-center text-sm text-slate-400">Departments directory will appear here once configured.</p>
              )}
            </div>
          </div>
        </section>

        {/* Live Doctors Directory with Schedules & Today's Slot Status */}
        <section id="doctors" className="max-w-7xl mx-auto px-4 sm:px-6 py-16 space-y-8">
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div className="space-y-1.5">
              <span className="text-xs font-bold uppercase tracking-wider text-teal-600">Meet Our Specialists · Live</span>
              <h2 className="text-2xl sm:text-3xl font-bold text-slate-900">Doctors, Fees & Live Timings ({doctors.length})</h2>
              <p className="text-sm text-slate-500">Live availability, weekly hours, and instant slot booking via {telegramHandle}</p>
            </div>
            <a
              href={telegramUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-teal-600 hover:bg-teal-700 text-white text-sm font-semibold"
            >
              <CalendarCheck className="w-4 h-4" /> Check Live Slots
            </a>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
            {doctors.map((doc) => {
              const slotStatus = todaySlotsMap[doc.id]
              const scheduleSummary = summarizeDoctorSchedules(doc.schedules)
              return (
                <div key={doc.id} className="bg-white rounded-2xl border border-slate-200 p-5 flex flex-col justify-between gap-4 med-card-hover">
                  <div className="space-y-3">
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex items-start gap-3.5 min-w-0">
                        <div className="w-14 h-14 rounded-2xl bg-teal-50 border border-teal-200 flex items-center justify-center overflow-hidden shrink-0">
                          {doc.photo_url && !failedDocPhotos[doc.id] ? (
                            <img
                              src={resolveAssetUrl(doc.photo_url)}
                              alt={doc.name}
                              onError={() => setFailedDocPhotos((prev) => ({ ...prev, [doc.id]: true }))}
                              className="w-full h-full object-cover"
                            />
                          ) : (
                            <Stethoscope className="w-6 h-6 text-teal-600" />
                          )}
                        </div>
                        <div className="min-w-0">
                          <h3 className="font-bold text-slate-900 text-base leading-tight">{doc.name}</h3>
                          <p className="text-xs font-semibold text-teal-700 mt-0.5">{doc.specialization} · {doc.department_name}</p>
                          <p className="text-xs text-slate-500 mt-0.5">{doc.qualification} · {doc.experience_years} yrs exp</p>
                        </div>
                      </div>
                    </div>

                    {slotStatus && (
                      <div
                        className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-semibold border ${
                          slotStatus.openCount > 0
                            ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                            : 'bg-slate-100 text-slate-600 border-slate-200'
                        }`}
                      >
                        <span className={`w-1.5 h-1.5 rounded-full ${slotStatus.openCount > 0 ? 'bg-emerald-500' : 'bg-slate-400'}`} />
                        {slotStatus.openCount > 0
                          ? `${slotStatus.openCount} slot(s) available today`
                          : slotStatus.reason || 'Closed / No slots left today'}
                      </div>
                    )}

                    {doc.bio && <p className="text-xs text-slate-600 leading-relaxed">{doc.bio}</p>}

                    <div className="text-[11px] text-slate-600 flex items-start gap-1.5 bg-slate-50 px-3 py-2 rounded-lg">
                      <Clock className="w-3.5 h-3.5 text-teal-600 shrink-0 mt-0.5" />
                      <span>{scheduleSummary}</span>
                    </div>

                    <div className="grid grid-cols-3 gap-2 text-xs bg-slate-50 p-3 rounded-xl">
                      <div>
                        <span className="text-slate-500 block">Consultation</span>
                        <strong className="text-slate-900">₹{doc.consultation_fee}</strong>
                      </div>
                      <div>
                        <span className="text-slate-500 block">Follow-up</span>
                        <strong className="text-slate-900">₹{doc.follow_up_fee}</strong>
                      </div>
                      <div>
                        <span className="text-slate-500 block">Slot Time</span>
                        <strong className="text-slate-900">{doc.appointment_duration_mins} min</strong>
                      </div>
                    </div>
                  </div>
                  <a
                    href={telegramUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="w-full inline-flex items-center justify-center gap-1.5 px-4 py-2.5 rounded-xl bg-teal-50 hover:bg-teal-600 text-teal-700 hover:text-white border border-teal-200 text-xs font-semibold transition"
                  >
                    <MessageCircle className="w-3.5 h-3.5" />
                    Book {doc.name} on Telegram
                  </a>
                </div>
              )
            })}
            {!loading && doctors.length === 0 && (
              <p className="col-span-full text-center text-sm text-slate-400">Active doctors will appear here once added.</p>
            )}
          </div>
        </section>

        {/* Live Facilities, Timings, Holidays & Rules */}
        <section id="timings" className="bg-white border-t border-slate-200 py-16">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 grid grid-cols-1 lg:grid-cols-3 gap-6">
            <div className="bg-slate-50 rounded-2xl border border-slate-200 p-6 space-y-4 med-card-hover">
              <div className="flex items-center gap-2.5">
                <Clock className="w-5 h-5 text-teal-600" />
                <h3 className="font-bold text-slate-900">OPD Opening Timings (Live)</h3>
              </div>
              <div className="space-y-2 text-sm">
                {DAY_ORDER.map(({ key, label }) => {
                  const val = formatHours(timings[key] || (key === 'sun' ? 'Closed' : '08:00-21:00'))
                  const isClosed = val.toLowerCase() === 'closed'
                  return (
                    <div key={key} className="flex items-center justify-between py-1 border-b border-slate-200/70 last:border-b-0">
                      <span className="text-slate-600">{label}</span>
                      <span className={`font-semibold text-xs ${isClosed ? 'text-rose-600' : 'text-slate-900'}`}>{val}</span>
                    </div>
                  )
                })}
              </div>
              <p className="text-xs text-emerald-700 font-medium">Emergency & Trauma Care remains open 24×7 every day.</p>
            </div>

            <div className="bg-slate-50 rounded-2xl border border-slate-200 p-6 space-y-4 med-card-hover">
              <div className="flex items-center gap-2.5">
                <HeartPulse className="w-5 h-5 text-emerald-600" />
                <h3 className="font-bold text-slate-900">Facilities & Services</h3>
              </div>
              <ul className="space-y-2 text-sm text-slate-700">
                {facilities.map((fac, idx) => (
                  <li key={idx} className="flex items-center gap-2">
                    <CheckCircle2 className="w-4 h-4 text-teal-600 shrink-0" />
                    <span>{fac}</span>
                  </li>
                ))}
              </ul>
              {holidays.length > 0 && (
                <div className="pt-3 border-t border-slate-200 space-y-1.5">
                  <p className="text-xs font-semibold text-slate-500 uppercase">Upcoming Holidays</p>
                  {holidays.map((h, i) => (
                    <div key={i} className="text-xs flex justify-between text-slate-700">
                      <span>{h.name}</span>
                      <span className="font-mono text-slate-500">{h.date}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="bg-slate-50 rounded-2xl border border-slate-200 p-6 space-y-4 med-card-hover flex flex-col justify-between">
              <div className="space-y-3">
                <div className="flex items-center gap-2.5">
                  <ShieldCheck className="w-5 h-5 text-indigo-600" />
                  <h3 className="font-bold text-slate-900">Booking Rules & Privacy</h3>
                </div>
                <p className="text-xs text-slate-600 leading-relaxed">
                  {hospital?.policies_summary ||
                    `OPD consultations require prior slot booking. Automatic cancellation is allowed up to ${cutoffHours} hours before the appointment; requests within ${cutoffHours} hours require hospital staff approval.`}
                </p>
                <div className="text-xs text-slate-600 space-y-1.5 bg-white p-3.5 rounded-xl border border-slate-200">
                  <p><strong>Auto-Cancel Cutoff:</strong> More than {cutoffHours} hrs before slot</p>
                  <p><strong>Advance Booking:</strong> Up to {maxAdvanceDays} days ahead</p>
                  <p><strong>Same-Day Booking:</strong> {allowSameDay ? 'Allowed (15-min cutoff)' : 'Disabled'}</p>
                  <p><strong>Chat Privacy:</strong> Telegram chats stay in runtime memory only</p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setShowPrivacyModal(true)}
                className="w-full inline-flex items-center justify-center gap-1.5 px-4 py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold"
              >
                <FileText className="w-3.5 h-3.5" />
                Read Full Privacy Policy & Terms
              </button>
            </div>
          </div>
        </section>

        {/* Live Hospital Policies, Insurance & FAQs (synced from Knowledge Base) */}
        {publicPolicies.length > 0 && (
          <section id="policies" className="max-w-7xl mx-auto px-4 sm:px-6 py-16 space-y-8">
            <div className="text-center max-w-2xl mx-auto space-y-2">
              <span className="text-xs font-bold uppercase tracking-wider text-teal-600">Hospital Policies & Info · Live</span>
              <h2 className="text-2xl sm:text-3xl font-bold text-slate-900">Policies, Insurance & Patient Guides</h2>
              <p className="text-sm text-slate-500">Live approved updates published directly by hospital management</p>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
              {publicPolicies.map((doc) => (
                <div key={doc.id} className="bg-white rounded-2xl border border-slate-200 p-5 space-y-2.5 med-card-hover">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="font-bold text-slate-900 text-sm sm:text-base">{doc.title}</h3>
                    <span className="px-2.5 py-0.5 text-[11px] font-semibold rounded-full bg-teal-50 text-teal-700 border border-teal-200">
                      {doc.category}
                    </span>
                  </div>
                  <p className="text-xs text-slate-600 leading-relaxed whitespace-pre-line">{doc.content_text}</p>
                </div>
              ))}
            </div>
          </section>
        )}
      </main>

      {/* Footer */}
      <footer className="bg-slate-950 text-slate-300 border-t border-slate-800">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 py-10 flex flex-col md:flex-row items-start md:items-center justify-between gap-6">
          <div className="space-y-1.5">
            <div className="flex items-center gap-2 text-white font-bold">
              <img
                src={hospital?.logo_url && !logoFailed ? resolveAssetUrl(hospital.logo_url) : '/hospital-logo.jpg'}
                alt={hospName}
                onError={() => setLogoFailed(true)}
                className="w-6 h-6 rounded-md object-cover bg-white"
              />
              <span>{hospName}</span>
            </div>
            <p className="text-xs text-slate-400">{address} · Emergency: {emergency}</p>
            <p className="text-xs text-slate-500">© {new Date().getFullYear()} {hospName}. All rights reserved.</p>
            <p className="text-[11px] text-amber-300/90">
              Built for educational and study purposes as a software development project — not a real operational hospital.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-4 text-xs font-medium">
            <a href={telegramUrl} target="_blank" rel="noopener noreferrer" className="text-teal-400 hover:text-teal-300 inline-flex items-center gap-1">
              <MessageCircle className="w-3.5 h-3.5" /> Book on Telegram ({telegramHandle})
            </a>
            <button type="button" onClick={() => setShowPrivacyModal(true)} className="hover:text-white">
              Privacy Policy & Terms
            </button>
            <button
              type="button"
              onClick={openManagementAccess}
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700"
            >
              <Lock className="w-3 h-3" /> Management Access (Admin Only)
            </button>
          </div>
        </div>
      </footer>

      {/* Privacy Policy Modal */}
      {showPrivacyModal && (
        <div className="fixed inset-0 bg-slate-950/70 backdrop-blur-sm z-50 flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl border border-slate-200 max-w-3xl w-full max-h-[88vh] flex flex-col shadow-2xl overflow-hidden">
            <div className="px-6 py-4 border-b border-slate-200 flex items-center justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <ShieldCheck className="w-5 h-5 text-teal-600" />
                <div>
                  <h2 className="text-lg font-bold text-slate-900">Privacy Policy & Terms of Use</h2>
                  <p className="text-xs text-slate-500">{hospName} · Live Policy · Last updated December 2026</p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setShowPrivacyModal(false)}
                className="p-1.5 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="p-6 overflow-y-auto space-y-5 text-sm text-slate-700 leading-relaxed">
              <section className="space-y-1.5">
                <h3 className="font-bold text-slate-900">1. Information We Collect</h3>
                <p>
                  When you confirm an appointment through {telegramHandle} or our reception desk, we collect only the
                  essential details required to schedule and manage your visit: <strong>Full Name, Age, Gender, City,
                  Contact Phone or Telegram ID, Doctor, Department, Date, and Time Slot</strong>.
                </p>
              </section>

              <section className="space-y-1.5">
                <h3 className="font-bold text-slate-900">2. Telegram Chat Privacy</h3>
                <p>
                  Messages sent to our Telegram AI assistant are processed strictly in temporary runtime memory to
                  complete your current request (such as checking slots or selecting a doctor). We do <strong>not</strong>{' '}
                  permanently store your Telegram conversation transcripts inside the hospital database. Only confirmed
                  appointment records and patient profile fields are persisted.
                </p>
              </section>

              <section className="space-y-1.5">
                <h3 className="font-bold text-slate-900">3. Security & Data Protection</h3>
                <p>
                  Sensitive patient fields (such as phone numbers, addresses, and optional clinical notes) are encrypted
                  at rest using strong symmetric encryption. Telegram appointment lookups and cancellations enforce strict
                  account ownership checks so another user cannot view or cancel your bookings.
                </p>
              </section>

              <section className="space-y-1.5">
                <h3 className="font-bold text-slate-900">4. How We Use Your Information</h3>
                <p>
                  Your details are used solely for appointment confirmation, hospital token generation, 24-hour and
                  2-hour Telegram appointment reminders, schedule-change notifications, billing reconciliation, and
                  statutory audit logging. We never sell or share patient data with third-party advertisers.
                </p>
              </section>

              <section className="space-y-1.5">
                <h3 className="font-bold text-slate-900">5. Cancellation & Rescheduling Policy</h3>
                <p>
                  Appointments may be cancelled automatically through Telegram more than <strong>{cutoffHours} hours</strong>{' '}
                  prior to the scheduled slot. Requests made within {cutoffHours} hours require review and approval by
                  hospital staff. Once an appointment time has passed, online cancellation is closed. Bookings can be
                  made up to <strong>{maxAdvanceDays} days</strong> in advance.
                </p>
              </section>

              <section className="space-y-1.5 p-3.5 rounded-xl bg-rose-50 border border-rose-200">
                <h3 className="font-bold text-rose-900">6. Medical & Emergency Disclaimer</h3>
                <p className="text-rose-700 text-xs leading-relaxed">
                  The MediDesk AI assistant provides scheduling, fee, and hospital information only — it does{' '}
                  <strong>not</strong> provide medical diagnoses or prescriptions. If you experience chest pain, severe
                  bleeding, difficulty breathing, unconsciousness, or any medical emergency, immediately call{' '}
                  <strong>{emergency}</strong> or visit the nearest Emergency Department.
                </p>
              </section>

              <section className="space-y-1.5 p-3.5 rounded-xl bg-amber-50 border border-amber-200">
                <h3 className="font-bold text-amber-900">Educational / Study Project Notice</h3>
                <p className="text-amber-800 text-xs leading-relaxed">
                  This website and Telegram AI appointment system are built strictly for educational and study
                  purposes as a software project demonstration. {hospName} and its sample doctor directory are
                  demonstration data and not a real clinical hospital service.
                </p>
              </section>

              <section className="space-y-1.5">
                <h3 className="font-bold text-slate-900">7. Contact & Data Requests</h3>
                <p>
                  To request correction, access, or removal of your patient record, please contact hospital
                  administration at <strong>{email}</strong>, call <strong>{phone}</strong>, or visit{' '}
                  <strong>{address}</strong>.
                </p>
              </section>
            </div>

            <div className="px-6 py-3.5 border-t border-slate-200 flex justify-end">
              <button
                type="button"
                onClick={() => setShowPrivacyModal(false)}
                className="px-5 py-2 rounded-lg bg-teal-600 hover:bg-teal-700 text-white text-sm font-semibold"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Admin Management Access Login Modal */}
      {showLoginModal && (
        <div className="fixed inset-0 bg-slate-950/75 backdrop-blur-sm z-50 flex items-center justify-center p-4">
          <form
            onSubmit={handleLoginSubmit}
            className="bg-white rounded-2xl border border-slate-200 max-w-sm w-full p-6 space-y-5 shadow-2xl"
          >
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-slate-900 text-teal-400 flex items-center justify-center shrink-0">
                  <Lock className="w-5 h-5" />
                </div>
                <div>
                  <h2 className="text-lg font-bold text-slate-900">Management Access</h2>
                  <p className="text-xs text-slate-500">Authorized hospital administrators only</p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setShowLoginModal(false)}
                className="p-1.5 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {loginErr && (
              <div className="p-2.5 bg-rose-50 border border-rose-200 text-rose-700 text-xs rounded-lg">
                {loginErr}
              </div>
            )}

            <div className="space-y-3 text-sm">
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">Admin ID / Email</label>
                <input
                  type="text"
                  required
                  autoFocus
                  autoComplete="username"
                  value={loginId}
                  onChange={(e) => setLoginId(e.target.value)}
                  placeholder="Enter Management ID"
                  className="w-full px-3 py-2.5 border rounded-lg border-slate-300"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">Password</label>
                <div className="relative">
                  <input
                    type={showPw ? 'text' : 'password'}
                    required
                    autoComplete="current-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Enter Password"
                    className="w-full px-3 py-2.5 pr-10 border rounded-lg border-slate-300"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPw((v) => !v)}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600"
                  >
                    {showPw ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>
              </div>
            </div>

            <div className="space-y-2">
              <button
                type="submit"
                disabled={loginBusy}
                className="w-full py-2.5 rounded-lg bg-gradient-to-r from-teal-600 to-emerald-600 hover:from-teal-700 hover:to-emerald-700 text-white text-sm font-semibold disabled:opacity-50"
              >
                {loginBusy ? 'Verifying...' : 'Sign In to Admin Portal'}
              </button>
              <p className="text-[11px] text-center text-slate-400">
                Patients do not need to log in. Use Telegram ({telegramHandle}) to book.
              </p>
            </div>
          </form>
        </div>
      )}
    </div>
  )
}
