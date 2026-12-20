import React, { useEffect, useState } from 'react'
import {
  Activity,
  BarChart3,
  BookOpen,
  Building2,
  CalendarClock,
  CalendarDays,
  Globe,
  LayoutDashboard,
  LogOut,
  Moon,
  Stethoscope,
  Sun,
  Users,
  Wifi,
} from 'lucide-react'
import { apiFetch, connectDashboardWS, getToken, setToken } from './api'
import PublicHospitalPage from './pages/PublicHospitalPage'
import OverviewPage from './pages/OverviewPage'
import HospitalInfoPage from './pages/HospitalInfoPage'
import DoctorsPage from './pages/DoctorsPage'
import SchedulesPage from './pages/SchedulesPage'
import AppointmentsPage from './pages/AppointmentsPage'
import { PatientsPage, PaymentsPage } from './pages/PatientsAndPaymentsPage'
import TelegramPage from './pages/TelegramPage'
import KnowledgeBasePage from './pages/KnowledgeBasePage'
import AnalyticsPage from './pages/AnalyticsPage'
import { RulesPage } from './pages/AdminSettingsPage'

const NAV_ITEMS = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'appointments', label: 'Appointments', icon: CalendarDays },
  { id: 'doctors', label: 'Doctors & Departments', icon: Stethoscope },
  { id: 'schedules', label: 'Doctor Schedules', icon: CalendarClock },
  { id: 'patients_payments', label: 'Patients & Payments', icon: Users },
  { id: 'analytics', label: 'Analytics & Reports', icon: BarChart3 },
  { id: 'hospital_rules', label: 'Hospital & Rules', icon: Building2 },
  { id: 'ai_bot', label: 'AI Knowledge & Bot', icon: BookOpen },
]

function wantsAdminRoute() {
  return window.location.pathname.startsWith('/admin') || window.location.hash === '#admin'
}

export default function App() {
  const [adminUser, setAdminUser] = useState(null)
  const [authChecking, setAuthChecking] = useState(() => Boolean(getToken()))
  const [viewMode, setViewMode] = useState(() => (wantsAdminRoute() ? 'admin' : 'public'))
  const [showLoginOnLoad, setShowLoginOnLoad] = useState(() => wantsAdminRoute())

  const [activeTab, setActiveTab] = useState('overview')
  const [subTab, setSubTab] = useState({
    patients_payments: 'patients',
    hospital_rules: 'hospital',
    ai_bot: 'telegram',
  })
  const [apptFlaggedPreset, setApptFlaggedPreset] = useState(false)
  const [wsConnected, setWsConnected] = useState(false)
  const [refreshSignal, setRefreshSignal] = useState(0)
  const [darkMode, setDarkMode] = useState(() => localStorage.getItem('medidesk_theme') === 'dark')

  useEffect(() => {
    document.documentElement.classList.toggle('dark-theme', darkMode)
  }, [darkMode])

  useEffect(() => {
    const token = getToken()
    if (!token) {
      setAuthChecking(false)
      return
    }
    apiFetch('/api/auth/verify')
      .then((user) => {
        setAdminUser(user)
        if (wantsAdminRoute()) {
          setViewMode('admin')
          setShowLoginOnLoad(false)
        }
      })
      .catch(() => {
        setToken(null)
        setAdminUser(null)
        setViewMode('public')
      })
      .finally(() => setAuthChecking(false))
  }, [])

  const toggleTheme = () => {
    setDarkMode((prev) => {
      const next = !prev
      localStorage.setItem('medidesk_theme', next ? 'dark' : 'light')
      return next
    })
  }

  const navigate = (tabId, options = {}) => {
    if (tabId === 'appointments') {
      setApptFlaggedPreset(Boolean(options.flaggedOnly))
    }
    setActiveTab(tabId)
  }

  const handleAdminLogin = (user) => {
    setAdminUser(user)
    setViewMode('admin')
    setShowLoginOnLoad(false)
    if (!window.location.pathname.startsWith('/admin')) {
      window.history.replaceState(null, '', '/admin')
    }
  }

  const handleLogout = () => {
    setToken(null)
    setAdminUser(null)
    setWsConnected(false)
    setViewMode('public')
    setShowLoginOnLoad(false)
    if (window.location.pathname !== '/') {
      window.history.replaceState(null, '', '/')
    }
  }

  const openPublicWebsite = () => {
    setViewMode('public')
    setShowLoginOnLoad(false)
    if (window.location.pathname !== '/') {
      window.history.replaceState(null, '', '/')
    }
  }

  const openAdminPortal = () => {
    if (!adminUser) return
    setViewMode('admin')
    if (!window.location.pathname.startsWith('/admin')) {
      window.history.replaceState(null, '', '/admin')
    }
  }

  useEffect(() => {
    if (!adminUser || viewMode !== 'admin') {
      setWsConnected(false)
      return
    }
    let ws = null
    let retryTimer = null
    let unmounted = false

    const connect = () => {
      if (unmounted) return
      ws = connectDashboardWS(() => {
        setRefreshSignal((s) => s + 1)
      })
      if (!ws) {
        retryTimer = setTimeout(connect, 5000)
        return
      }
      ws.onopen = () => setWsConnected(true)
      ws.onclose = () => {
        setWsConnected(false)
        if (!unmounted) {
          retryTimer = setTimeout(connect, 5000)
        }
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
  }, [adminUser, viewMode])

  if (authChecking) {
    return (
      <div className={`min-h-screen flex items-center justify-center bg-slate-50 text-slate-500 text-sm ${darkMode ? 'dark-theme' : ''}`}>
        Loading MediDesk...
      </div>
    )
  }

  if (!adminUser || viewMode !== 'admin') {
    return (
      <PublicHospitalPage
        darkMode={darkMode}
        onToggleTheme={toggleTheme}
        onAdminLogin={handleAdminLogin}
        initialShowLogin={!adminUser && showLoginOnLoad}
        isAdminLoggedIn={Boolean(adminUser)}
        onOpenAdminPortal={openAdminPortal}
      />
    )
  }

  const activeItem = NAV_ITEMS.find((n) => n.id === activeTab) || NAV_ITEMS[0]

  const renderTabButtons = (groupKey, tabs) => (
    <div className="inline-flex flex-wrap bg-white p-1 rounded-xl border border-slate-200 shadow-sm mb-5 gap-1">
      {tabs.map((t) => {
        const isActive = subTab[groupKey] === t.id
        return (
          <button
            key={t.id}
            type="button"
            onClick={() => setSubTab((prev) => ({ ...prev, [groupKey]: t.id }))}
            className={`px-4 py-2 rounded-lg text-sm font-medium whitespace-nowrap transition ${
              isActive ? 'bg-teal-600 text-white shadow-sm' : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            {t.label}
          </button>
        )
      })}
    </div>
  )

  return (
    <div className={`h-screen overflow-hidden flex bg-slate-50 ${darkMode ? 'dark-theme' : ''}`}>
      <aside className="w-64 bg-slate-900 text-slate-200 flex flex-col shrink-0">
        <div className="p-5 border-b border-slate-800 flex items-center gap-2.5">
          <div className="w-9 h-9 rounded-xl bg-white flex items-center justify-center shadow-lg shadow-teal-500/25 overflow-hidden shrink-0">
            <img src="/hospital-logo.jpg" alt="MediDesk" className="w-full h-full object-cover" />
          </div>
          <div>
            <h1 className="font-bold text-white leading-tight">MediDesk</h1>
            <p className="text-[11px] text-slate-400">Management Portal</p>
          </div>
        </div>

        <nav className="flex-1 p-3 space-y-1 overflow-y-auto">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon
            const active = activeTab === item.id
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => navigate(item.id)}
                className={`w-full flex items-center gap-2.5 px-3 py-2.5 rounded-xl text-sm font-medium transition ${
                  active
                    ? 'bg-gradient-to-r from-teal-600 to-emerald-600 text-white shadow-md shadow-teal-900/30'
                    : 'text-slate-300 hover:bg-slate-800/80 hover:text-white'
                }`}
              >
                <Icon className="w-4 h-4 shrink-0" />
                <span className="truncate">{item.label}</span>
              </button>
            )
          })}
        </nav>

        <div className="p-4 border-t border-slate-800 text-xs space-y-2">
          <button
            type="button"
            onClick={openPublicWebsite}
            className="w-full flex items-center gap-2 px-3 py-2 rounded-lg bg-slate-800/80 hover:bg-slate-700 text-teal-300 font-medium transition"
          >
            <Globe className="w-3.5 h-3.5" />
            <span>View Public Website</span>
          </button>
          <button
            type="button"
            onClick={toggleTheme}
            className="w-full flex items-center gap-2 px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 font-medium transition"
          >
            {darkMode ? <Sun className="w-3.5 h-3.5 text-amber-400" /> : <Moon className="w-3.5 h-3.5 text-slate-300" />}
            <span>{darkMode ? 'White Theme' : 'Black Theme'}</span>
          </button>
          <button
            type="button"
            onClick={handleLogout}
            className="w-full flex items-center gap-2 px-3 py-2 rounded-lg bg-rose-950/60 hover:bg-rose-900/80 text-rose-300 border border-rose-800/50 font-medium transition"
          >
            <LogOut className="w-3.5 h-3.5" />
            <span>Logout</span>
          </button>
          <div className="flex items-center justify-between text-slate-400 pt-1">
            <span className="inline-flex items-center gap-1.5">
              <Wifi className={`w-3.5 h-3.5 ${wsConnected ? 'text-emerald-400' : 'text-slate-500'}`} />
              {wsConnected ? 'Live Sync Active' : 'Connecting...'}
            </span>
          </div>
          <p className="font-semibold text-white truncate">{adminUser.full_name || 'Hospital Admin'}</p>
        </div>
      </aside>

      <div className="flex-1 flex flex-col min-w-0">
        <header className="bg-white/90 backdrop-blur-md border-b border-slate-200 px-6 py-4 flex items-center justify-between shrink-0">
          <div>
            <h2 className="text-lg font-semibold text-slate-900">{activeItem.label}</h2>
            <p className="text-xs text-slate-500">MediDesk Hospital Management & Agentic AI Platform</p>
          </div>
          <span
            className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-medium border ${
              wsConnected
                ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                : 'bg-slate-100 text-slate-500 border-slate-200'
            }`}
          >
            <span className={`w-2 h-2 rounded-full ${wsConnected ? 'bg-emerald-500' : 'bg-slate-400'}`} />
            {wsConnected ? 'Real-Time Connected' : 'Connecting...'}
          </span>
        </header>

        <main className="flex-1 p-6 overflow-y-auto">
          <div className="max-w-7xl mx-auto">
            {activeTab === 'overview' && <OverviewPage onNavigate={navigate} refreshSignal={refreshSignal} />}
            {activeTab === 'appointments' && (
              <AppointmentsPage refreshSignal={refreshSignal} initialFlaggedOnly={apptFlaggedPreset} />
            )}
            {activeTab === 'doctors' && <DoctorsPage refreshSignal={refreshSignal} />}
            {activeTab === 'schedules' && <SchedulesPage refreshSignal={refreshSignal} />}
            {activeTab === 'patients_payments' && (
              <div>
                {renderTabButtons('patients_payments', [
                  { id: 'patients', label: 'Patients Directory' },
                  { id: 'payments', label: 'Fees & Payments' },
                ])}
                {subTab.patients_payments === 'patients' ? (
                  <PatientsPage refreshSignal={refreshSignal} />
                ) : (
                  <PaymentsPage refreshSignal={refreshSignal} />
                )}
              </div>
            )}
            {activeTab === 'analytics' && <AnalyticsPage refreshSignal={refreshSignal} />}
            {activeTab === 'hospital_rules' && (
              <div>
                {renderTabButtons('hospital_rules', [
                  { id: 'hospital', label: 'Hospital Information' },
                  { id: 'rules', label: 'Booking & Cancellation Rules' },
                ])}
                {subTab.hospital_rules === 'hospital' ? <HospitalInfoPage /> : <RulesPage />}
              </div>
            )}
            {activeTab === 'ai_bot' && (
              <div>
                {renderTabButtons('ai_bot', [
                  { id: 'telegram', label: 'Telegram Bot Simulator' },
                  { id: 'knowledge', label: 'AI Knowledge Base (RAG)' },
                ])}
                {subTab.ai_bot === 'telegram' ? (
                  <TelegramPage refreshSignal={refreshSignal} onBooked={() => setRefreshSignal((s) => s + 1)} />
                ) : (
                  <KnowledgeBasePage refreshSignal={refreshSignal} />
                )}
              </div>
            )}
          </div>
        </main>
      </div>
    </div>
  )
}
