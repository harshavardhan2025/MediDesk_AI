import React, { useCallback, useEffect, useRef, useState } from 'react'
import {
  ArrowRight,
  Building2,
  CheckCircle2,
  Clock,
  Eye,
  EyeOff,
  FileText,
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
  { key: 'mon', label: 'Mon' },
  { key: 'tue', label: 'Tue' },
  { key: 'wed', label: 'Wed' },
  { key: 'thu', label: 'Thu' },
  { key: 'fri', label: 'Fri' },
  { key: 'sat', label: 'Sat' },
  { key: 'sun', label: 'Sun' },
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
    return `${h % 12 || 12}:${mm} ${h >= 12 ? 'PM' : 'AM'}`
  }
  return `${fmt(m[1], m[2])} – ${fmt(m[3], m[4])}`
}

function formatSingleTime(hhmm) {
  if (!hhmm) return ''
  const [hh, mm] = String(hhmm).split(':')
  const h = Number(hh)
  if (!Number.isFinite(h)) return hhmm
  return `${h % 12 || 12}:${mm} ${h >= 12 ? 'PM' : 'AM'}`
}

function summarizeDoctorSchedules(schedules = []) {
  const open = schedules.filter((s) => !s.is_closed && (s.morning_start || s.evening_start))
  if (open.length === 0) return 'By appointment'
  const groups = new Map()
  for (const s of open) {
    const parts = []
    if (s.morning_start && s.morning_end) parts.push(`${formatSingleTime(s.morning_start)}–${formatSingleTime(s.morning_end)}`)
    if (s.evening_start && s.evening_end) parts.push(`${formatSingleTime(s.evening_start)}–${formatSingleTime(s.evening_end)}`)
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

function dedupeHolidays(holidays = []) {
  const seen = new Set()
  const out = []
  for (const h of holidays) {
    const key = String(h?.date || '').trim()
    if (!key || seen.has(key)) continue
    seen.add(key)
    out.push({ date: key, name: h.name })
  }
  return out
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

      const todayIST = getISTDateString(0)
      const slotEntries = await Promise.all(
        activeDocs.map(async (d) => {
          try {
            const info = await apiFetch(`/api/doctors/${d.id}/slots?target_date=${todayIST}`)
            const openCount = (info.slots || []).filter((s) => s.available).length
            return [d.id, { openCount, available: Boolean(info.available) }]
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
      if (isInitial) setLoadError('Connecting to MediDesk server...')
    } finally {
      fetchingRef.current = false
      if (isInitial) setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadLiveDirectory(true)
    const timer = setInterval(() => {
      if (document.visibilityState === 'visible') loadLiveDirectory(false)
    }, 30000)
    return () => clearInterval(timer)
  }, [loadLiveDirectory])

  useEffect(() => {
    let ws = null
    let retryTimer = null
    let unmounted = false

    const connect = () => {
      if (unmounted) return
      ws = connectDashboardWS((msg) => {
        if (!msg || LIVE_EVENTS.has(msg.event)) loadLiveDirectory(false)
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
  const facilities = hospital?.facilities || []
  const timings = hospital?.timings || {}
  const holidays = dedupeHolidays(hospital?.holidays || [])
  const cutoffHours = hospital?.policy_config?.auto_cancel_cutoff_hours ?? 2
  const maxAdvanceDays = hospital?.policy_config?.max_advance_booking_days ?? 30
  const allowSameDay = hospital?.policy_config?.allow_same_day_booking ?? true
  const totalOpenToday = Object.values(todaySlotsMap).reduce((sum, x) => sum + (x?.openCount || 0), 0)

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
      setLoginErr(err.message || 'Invalid ID or password.')
    } finally {
      setLoginBusy(false)
    }
  }

  return (
    <div className={`min-h-screen flex flex-col bg-slate-50 text-slate-900 ${darkMode ? 'dark-theme' : ''}`}>
      {/* Clean Sticky Navbar */}
      <header className="sticky top-0 z-40 bg-white/90 backdrop-blur-md border-b border-slate-200">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between gap-4">
          <a href="#top" className="flex items-center gap-2.5 shrink-0">
            <div className="w-9 h-9 rounded-xl bg-white border border-slate-200 flex items-center justify-center shadow-sm overflow-hidden shrink-0">
              <img
                src={hospital?.logo_url && !logoFailed ? resolveAssetUrl(hospital.logo_url) : '/hospital-logo.jpg'}
                alt={hospName}
                onError={() => setLogoFailed(true)}
                className="w-full h-full object-cover"
              />
            </div>
            <div className="flex items-center gap-2">
              <span className="font-bold text-slate-900 text-sm sm:text-base">{hospName}</span>
              <span
                title={liveConnected ? 'Live updates active' : 'Syncing automatically'}
                className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full text-[10px] font-semibold ${
                  liveConnected ? 'bg-emerald-50 text-emerald-700' : 'bg-slate-100 text-slate-500'
                }`}
              >
                <span className={`w-1.5 h-1.5 rounded-full ${liveConnected ? 'bg-emerald-500 animate-pulse' : 'bg-slate-400'}`} />
                Live
              </span>
            </div>
          </a>

          <nav className="hidden lg:flex items-center gap-6 text-sm font-medium text-slate-600">
            <a href="#departments" className="hover:text-teal-600 transition">Departments</a>
            <a href="#doctors" className="hover:text-teal-600 transition">Doctors</a>
            <a href="#timings" className="hover:text-teal-600 transition">Timings</a>
            <a href="#policies" className="hover:text-teal-600 transition">Policies</a>
            <button type="button" onClick={() => setShowPrivacyModal(true)} className="hover:text-teal-600 transition">
              Privacy
            </button>
          </nav>

          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={onToggleTheme}
              title={darkMode ? 'White Theme' : 'Black Theme'}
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
              Book Now
            </a>

            <button
              type="button"
              onClick={openManagementAccess}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold border border-slate-700"
            >
              <Lock className="w-3.5 h-3.5" />
              <span>{isAdminLoggedIn ? 'Admin' : 'Management'}</span>
            </button>
          </div>
        </div>
      </header>

      <main id="top" className="flex-1">
        {/* Crisp Hero Coverage Banner */}
        <section className="relative w-full min-h-[430px] sm:min-h-[480px] flex items-center overflow-hidden bg-slate-900">
          <img
            src="/hospital-hero.jpg"
            alt={hospName}
            className="absolute inset-0 w-full h-full object-cover object-center"
          />
          <div className="absolute inset-0 bg-gradient-to-r from-slate-950/90 via-slate-950/65 to-teal-950/25" />

          <div className="relative z-10 max-w-7xl mx-auto px-4 sm:px-6 py-14 w-full">
            <div className="max-w-xl space-y-5">
              <h1 className="text-3xl sm:text-5xl font-extrabold text-white tracking-tight leading-tight">
                {hospName}
              </h1>
              <p className="text-base sm:text-lg text-slate-200">
                24×7 Emergency care and instant appointment booking via Telegram ({telegramHandle}).
              </p>

              <div className="flex flex-wrap items-center gap-3 pt-1">
                <a
                  href={telegramUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-2 px-5 py-3 rounded-xl bg-gradient-to-r from-teal-500 to-emerald-500 hover:from-teal-600 hover:to-emerald-600 text-white text-sm font-semibold shadow-lg shadow-teal-900/40"
                >
                  <MessageCircle className="w-4 h-4" />
                  Book on Telegram
                  <ArrowRight className="w-4 h-4" />
                </a>
                <a
                  href="#doctors"
                  className="inline-flex items-center gap-2 px-5 py-3 rounded-xl bg-white/15 hover:bg-white/25 text-white border border-white/30 text-sm font-semibold backdrop-blur-sm"
                >
                  View Doctors
                </a>
              </div>

              <div className="flex flex-wrap gap-3 pt-2 text-xs text-slate-200">
                <span className="px-3 py-1.5 rounded-lg bg-slate-900/65 border border-white/15 backdrop-blur-sm">
                  <strong className="text-white">{doctors.length}</strong> Doctors
                </span>
                <span className="px-3 py-1.5 rounded-lg bg-slate-900/65 border border-white/15 backdrop-blur-sm">
                  <strong className="text-white">{departments.length}</strong> Departments
                </span>
                <span className="px-3 py-1.5 rounded-lg bg-slate-900/65 border border-white/15 backdrop-blur-sm">
                  <strong className="text-teal-300">24×7</strong> Emergency
                </span>
                <span className="px-3 py-1.5 rounded-lg bg-slate-900/65 border border-white/15 backdrop-blur-sm">
                  {totalOpenToday > 0 ? (
                    <><strong className="text-emerald-300">{totalOpenToday}</strong> Open Today</>
                  ) : (
                    <><strong className="text-amber-300">Closed</strong> Today</>
                  )}
                </span>
              </div>
            </div>
          </div>
        </section>

        {/* Compact Contact Bar */}
        <section className="bg-white border-b border-slate-200">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 py-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs sm:text-sm">
            <div className="flex items-center gap-2.5">
              <Phone className="w-4 h-4 text-rose-600 shrink-0" />
              <span className="font-bold text-rose-600">{emergency}</span>
            </div>
            <div className="flex items-center gap-2.5">
              <Phone className="w-4 h-4 text-teal-600 shrink-0" />
              <span className="text-slate-800 font-medium">{phone}</span>
            </div>
            <div className="flex items-center gap-2.5">
              <Mail className="w-4 h-4 text-indigo-600 shrink-0" />
              <span className="text-slate-800 font-medium truncate">{email}</span>
            </div>
            <div className="flex items-center gap-2.5">
              <MapPin className="w-4 h-4 text-amber-600 shrink-0" />
              <span className="text-slate-700 truncate">{address}</span>
            </div>
          </div>
        </section>

        {loadError && (
          <div className="max-w-7xl mx-auto px-4 sm:px-6 pt-5">
            <div className="p-3 bg-amber-50 border border-amber-200 text-amber-800 text-sm rounded-xl">{loadError}</div>
          </div>
        )}

        {/* Quick 3-Step Telegram Bar */}
        <section className="max-w-7xl mx-auto px-4 sm:px-6 pt-12 pb-6">
          <div className="bg-white rounded-2xl border border-slate-200 p-5 flex flex-col lg:flex-row items-start lg:items-center justify-between gap-4">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-sm flex-1">
              {[
                { n: '1', t: 'Open Telegram Bot' },
                { n: '2', t: 'Pick doctor & live slot' },
                { n: '3', t: 'Get token & reminders' },
              ].map((s) => (
                <div key={s.n} className="flex items-center gap-2.5">
                  <span className="w-7 h-7 rounded-full bg-teal-50 text-teal-700 border border-teal-200 font-bold text-xs flex items-center justify-center shrink-0">
                    {s.n}
                  </span>
                  <span className="font-semibold text-slate-800">{s.t}</span>
                </div>
              ))}
            </div>
            <a
              href={telegramUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-teal-600 hover:bg-teal-700 text-white text-xs sm:text-sm font-semibold shrink-0"
            >
              <MessageCircle className="w-4 h-4" />
              {telegramHandle}
            </a>
          </div>
        </section>

        {/* Live Departments */}
        <section id="departments" className="max-w-7xl mx-auto px-4 sm:px-6 py-10 space-y-5">
          <h2 className="text-xl sm:text-2xl font-bold text-slate-900">Departments ({departments.length})</h2>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {departments.map((d) => {
              const docCount = doctors.filter((doc) => doc.department_id === d.id).length
              return (
                <div key={d.id} className="p-4 rounded-2xl bg-white border border-slate-200 med-card-hover flex items-center justify-between gap-3">
                  <div className="flex items-center gap-3 min-w-0">
                    <span className="w-9 h-9 rounded-xl bg-teal-50 text-teal-600 border border-teal-200 flex items-center justify-center shrink-0">
                      <Building2 className="w-4 h-4" />
                    </span>
                    <div className="min-w-0">
                      <h3 className="font-bold text-slate-900 text-sm truncate">{d.name}</h3>
                      <p className="text-[11px] text-slate-500 truncate">{d.floor_location || d.description || 'OPD Clinic'}</p>
                    </div>
                  </div>
                  <span className="px-2.5 py-1 rounded-full bg-slate-100 text-slate-700 text-[11px] font-semibold shrink-0">
                    {docCount} {docCount === 1 ? 'Doc' : 'Docs'}
                  </span>
                </div>
              )
            })}
            {!loading && departments.length === 0 && (
              <p className="col-span-full text-sm text-slate-400">No active departments.</p>
            )}
          </div>
        </section>

        {/* Live Doctors */}
        <section id="doctors" className="max-w-7xl mx-auto px-4 sm:px-6 py-10 space-y-5">
          <div className="flex items-center justify-between gap-3">
            <h2 className="text-xl sm:text-2xl font-bold text-slate-900">Doctors ({doctors.length})</h2>
            <span className="text-xs text-slate-500">Live fees & schedules</span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {doctors.map((doc) => {
              const slotStatus = todaySlotsMap[doc.id]
              const meta = [doc.qualification, doc.experience_years ? `${doc.experience_years} yrs` : ''].filter(Boolean).join(' · ')
              return (
                <div key={doc.id} className="bg-white rounded-2xl border border-slate-200 p-4 flex flex-col justify-between gap-3 med-card-hover">
                  <div className="space-y-2.5">
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex items-center gap-3 min-w-0">
                        <div className="w-12 h-12 rounded-xl bg-teal-50 border border-teal-200 flex items-center justify-center overflow-hidden shrink-0">
                          {doc.photo_url && !failedDocPhotos[doc.id] ? (
                            <img
                              src={resolveAssetUrl(doc.photo_url)}
                              alt={doc.name}
                              onError={() => setFailedDocPhotos((prev) => ({ ...prev, [doc.id]: true }))}
                              className="w-full h-full object-cover"
                            />
                          ) : (
                            <Stethoscope className="w-5 h-5 text-teal-600" />
                          )}
                        </div>
                        <div className="min-w-0">
                          <h3 className="font-bold text-slate-900 text-sm truncate">{doc.name}</h3>
                          <p className="text-xs text-teal-700 font-medium truncate">{doc.specialization}</p>
                          {meta && <p className="text-[11px] text-slate-500 truncate">{meta}</p>}
                        </div>
                      </div>
                      {slotStatus && (
                        <span
                          className={`px-2 py-0.5 rounded-full text-[10px] font-semibold shrink-0 border ${
                            slotStatus.openCount > 0
                              ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                              : 'bg-slate-100 text-slate-600 border-slate-200'
                          }`}
                        >
                          {slotStatus.openCount > 0 ? `${slotStatus.openCount} open` : 'Closed today'}
                        </span>
                      )}
                    </div>

                    <div className="text-[11px] text-slate-600 flex items-start gap-1.5">
                      <Clock className="w-3.5 h-3.5 text-teal-600 shrink-0 mt-0.5" />
                      <span>{summarizeDoctorSchedules(doc.schedules)}</span>
                    </div>

                    <div className="grid grid-cols-3 gap-2 text-xs bg-slate-50 px-3 py-2 rounded-xl">
                      <div><span className="text-slate-500 text-[10px] block">Fee</span><strong>₹{doc.consultation_fee}</strong></div>
                      <div><span className="text-slate-500 text-[10px] block">Follow-up</span><strong>₹{doc.follow_up_fee}</strong></div>
                      <div><span className="text-slate-500 text-[10px] block">Slot</span><strong>{doc.appointment_duration_mins}m</strong></div>
                    </div>
                  </div>
                  <a
                    href={telegramUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-xl bg-teal-50 hover:bg-teal-600 text-teal-700 hover:text-white border border-teal-200 text-xs font-semibold transition"
                  >
                    <MessageCircle className="w-3.5 h-3.5" />
                    Book on Telegram
                  </a>
                </div>
              )
            })}
          </div>
        </section>

        {/* Live Timings, Facilities & Rules */}
        <section id="timings" className="bg-white border-t border-slate-200 py-12">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 grid grid-cols-1 lg:grid-cols-3 gap-5">
            <div className="bg-slate-50 rounded-2xl border border-slate-200 p-5 space-y-3">
              <h3 className="font-bold text-slate-900 text-sm flex items-center gap-2">
                <Clock className="w-4 h-4 text-teal-600" /> OPD Timings
              </h3>
              <div className="space-y-1.5 text-xs">
                {DAY_ORDER.map(({ key, label }) => {
                  const val = formatHours(timings[key] || (key === 'sun' ? 'Closed' : '08:00-21:00'))
                  const isClosed = val.toLowerCase() === 'closed'
                  return (
                    <div key={key} className="flex justify-between py-0.5 border-b border-slate-200/70 last:border-b-0">
                      <span className="text-slate-600">{label}</span>
                      <span className={`font-semibold ${isClosed ? 'text-rose-600' : 'text-slate-900'}`}>{val}</span>
                    </div>
                  )
                })}
              </div>
              <p className="text-[11px] font-medium text-emerald-700">Emergency: 24×7</p>
            </div>

            <div className="bg-slate-50 rounded-2xl border border-slate-200 p-5 space-y-3">
              <h3 className="font-bold text-slate-900 text-sm">Facilities</h3>
              <ul className="space-y-1.5 text-xs text-slate-700">
                {facilities.map((fac, idx) => (
                  <li key={idx} className="flex items-center gap-2">
                    <CheckCircle2 className="w-3.5 h-3.5 text-teal-600 shrink-0" />
                    <span>{fac}</span>
                  </li>
                ))}
              </ul>
              {holidays.length > 0 && (
                <div className="pt-2 border-t border-slate-200 space-y-1">
                  <p className="text-[10px] font-bold uppercase text-slate-500">Holidays</p>
                  {holidays.map((h, i) => (
                    <div key={i} className="flex justify-between text-xs text-slate-700">
                      <span>{h.name}</span>
                      <span className="font-mono text-slate-500">{h.date}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="bg-slate-50 rounded-2xl border border-slate-200 p-5 flex flex-col justify-between gap-4">
              <div className="space-y-2.5">
                <h3 className="font-bold text-slate-900 text-sm flex items-center gap-2">
                  <ShieldCheck className="w-4 h-4 text-indigo-600" /> Rules & Privacy
                </h3>
                <div className="text-xs text-slate-700 space-y-1.5">
                  <div className="flex justify-between"><span>Free cancel</span><strong>&gt; {cutoffHours} hrs before</strong></div>
                  <div className="flex justify-between"><span>Advance booking</span><strong>Up to {maxAdvanceDays} days</strong></div>
                  <div className="flex justify-between"><span>Same-day booking</span><strong>{allowSameDay ? 'Allowed' : 'Off'}</strong></div>
                  <div className="flex justify-between"><span>Telegram chats</span><strong>Not saved in DB</strong></div>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setShowPrivacyModal(true)}
                className="w-full inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold"
              >
                <FileText className="w-3.5 h-3.5" />
                Privacy Policy
              </button>
            </div>
          </div>
        </section>

        {/* Live Policies & FAQs (compact expandable accordions) */}
        {publicPolicies.length > 0 && (
          <section id="policies" className="max-w-7xl mx-auto px-4 sm:px-6 py-10 space-y-4">
            <h2 className="text-lg sm:text-xl font-bold text-slate-900">Policies & FAQs</h2>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {publicPolicies.map((doc) => (
                <details key={doc.id} className="bg-white rounded-xl border border-slate-200 px-4 py-3 group">
                  <summary className="cursor-pointer list-none flex items-center justify-between gap-2 text-sm font-semibold text-slate-900">
                    <span>{doc.title}</span>
                    <span className="px-2 py-0.5 text-[10px] rounded-full bg-teal-50 text-teal-700 border border-teal-200 shrink-0">
                      {doc.category}
                    </span>
                  </summary>
                  <p className="mt-2.5 pt-2.5 border-t border-slate-100 text-xs text-slate-600 leading-relaxed whitespace-pre-line">
                    {doc.content_text}
                  </p>
                </details>
              ))}
            </div>
          </section>
        )}
      </main>

      {/* Compact Footer */}
      <footer className="bg-slate-950 text-slate-300 border-t border-slate-800">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 py-8 flex flex-col md:flex-row items-start md:items-center justify-between gap-4">
          <div className="space-y-1">
            <div className="flex items-center gap-2 text-white font-bold text-sm">
              <img
                src={hospital?.logo_url && !logoFailed ? resolveAssetUrl(hospital.logo_url) : '/hospital-logo.jpg'}
                alt={hospName}
                onError={() => setLogoFailed(true)}
                className="w-5 h-5 rounded object-cover bg-white"
              />
              <span>{hospName}</span>
            </div>
            <p className="text-xs text-slate-400">{address} · Emergency: {emergency}</p>
            <p className="text-[11px] text-slate-500">
              © {new Date().getFullYear()} {hospName} · Built for educational/study purposes (not a real hospital).
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-3 text-xs font-medium">
            <a href={telegramUrl} target="_blank" rel="noopener noreferrer" className="text-teal-400 hover:text-teal-300">
              {telegramHandle}
            </a>
            <button type="button" onClick={() => setShowPrivacyModal(true)} className="hover:text-white">
              Privacy Policy
            </button>
            <button
              type="button"
              onClick={openManagementAccess}
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700"
            >
              <Lock className="w-3 h-3" /> Management
            </button>
          </div>
        </div>
      </footer>

      {/* Privacy Policy Modal */}
      {showPrivacyModal && (
        <div className="fixed inset-0 bg-slate-950/70 backdrop-blur-sm z-50 flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl border border-slate-200 max-w-2xl w-full max-h-[86vh] flex flex-col shadow-2xl overflow-hidden">
            <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <ShieldCheck className="w-5 h-5 text-teal-600" />
                <h2 className="text-base font-bold text-slate-900">Privacy Policy & Terms</h2>
              </div>
              <button type="button" onClick={() => setShowPrivacyModal(false)} className="p-1.5 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700">
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="p-5 overflow-y-auto space-y-3.5 text-xs sm:text-sm text-slate-700 leading-relaxed">
              <p><strong>Data Collected:</strong> Confirmed booking details only — Name, Age, Gender, City, Phone/Telegram ID, Doctor, Date, and Slot.</p>
              <p><strong>Chat Privacy:</strong> Telegram conversations run in temporary memory only and are <strong>not</strong> stored in the database.</p>
              <p><strong>Security:</strong> Sensitive phone and medical notes are encrypted at rest. Users can only view or cancel their own bookings.</p>
              <p><strong>Cancellation Policy:</strong> Free cancellation more than <strong>{cutoffHours} hrs</strong> before the slot. Within {cutoffHours} hrs requires staff approval. Advance booking: up to <strong>{maxAdvanceDays} days</strong>.</p>
              <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs">
                <strong>Emergency Disclaimer:</strong> The AI assistant is for scheduling only, not medical diagnosis. Call <strong>{emergency}</strong> for emergencies.
              </div>
              <div className="p-3 rounded-xl bg-amber-50 border border-amber-200 text-amber-800 text-xs">
                <strong>Study Project Notice:</strong> Built strictly for educational and study purposes — sample demonstration data, not a real operational hospital.
              </div>
              <p className="text-xs text-slate-500">Contact: {email} · {phone} · {address}</p>
            </div>

            <div className="px-5 py-3 border-t border-slate-200 flex justify-end">
              <button type="button" onClick={() => setShowPrivacyModal(false)} className="px-4 py-1.5 rounded-lg bg-teal-600 hover:bg-teal-700 text-white text-xs font-semibold">
                Close
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Admin Management Access Login Modal */}
      {showLoginModal && (
        <div className="fixed inset-0 bg-slate-950/75 backdrop-blur-sm z-50 flex items-center justify-center p-4">
          <form onSubmit={handleLoginSubmit} className="bg-white rounded-2xl border border-slate-200 max-w-sm w-full p-6 space-y-4 shadow-2xl">
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <div className="w-9 h-9 rounded-xl bg-slate-900 text-teal-400 flex items-center justify-center shrink-0">
                  <Lock className="w-4 h-4" />
                </div>
                <div>
                  <h2 className="text-base font-bold text-slate-900">Management Access</h2>
                  <p className="text-[11px] text-slate-500">Admin only</p>
                </div>
              </div>
              <button type="button" onClick={() => setShowLoginModal(false)} className="p-1.5 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700">
                <X className="w-4 h-4" />
              </button>
            </div>

            {loginErr && <div className="p-2.5 bg-rose-50 border border-rose-200 text-rose-700 text-xs rounded-lg">{loginErr}</div>}

            <div className="space-y-3 text-sm">
              <input
                type="text"
                required
                autoFocus
                autoComplete="username"
                value={loginId}
                onChange={(e) => setLoginId(e.target.value)}
                placeholder="Admin ID / Email"
                className="w-full px-3 py-2.5 border rounded-lg border-slate-300"
              />
              <div className="relative">
                <input
                  type={showPw ? 'text' : 'password'}
                  required
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Password"
                  className="w-full px-3 py-2.5 pr-10 border rounded-lg border-slate-300"
                />
                <button type="button" onClick={() => setShowPw((v) => !v)} className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600">
                  {showPw ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </div>

            <button
              type="submit"
              disabled={loginBusy}
              className="w-full py-2.5 rounded-lg bg-gradient-to-r from-teal-600 to-emerald-600 hover:from-teal-700 hover:to-emerald-700 text-white text-sm font-semibold disabled:opacity-50"
            >
              {loginBusy ? 'Verifying...' : 'Sign In'}
            </button>
          </form>
        </div>
      )}
    </div>
  )
}
