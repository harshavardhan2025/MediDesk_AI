import React, { useEffect, useState } from 'react'
import {
  Activity,
  BarChart3,
  BookOpen,
  Building2,
  CalendarClock,
  CalendarDays,
  LayoutDashboard,
  ShieldCheck,
  Stethoscope,
  Users,
  Wifi,
} from 'lucide-react'
import { connectDashboardWS } from './api'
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

function SubTabBar({ tabs, active, onChange }) {
  return (
    <div className="inline-flex gap-1.5 p-1.5 mb-5 bg-white/80 backdrop-blur rounded-xl border border-slate-200/80 shadow-sm">
      {tabs.map((t) => (
        <button
          key={t.id}
          onClick={() => onChange(t.id)}
          className={`px-4 py-1.5 rounded-lg text-sm font-semibold transition-all ${
            active === t.id
              ? 'bg-gradient-to-r from-[#178582] to-[#0f6260] text-white shadow-md shadow-[#178582]/30 border border-[#BFA181]/40'
              : 'text-[#0A1828]/70 hover:bg-[#0A1828]/5 hover:text-[#0A1828]'
          }`}
        >
          {t.label}
        </button>
      ))}
    </div>
  )
}

export default function App() {
  const [activeTab, setActiveTab] = useState('overview')
  const [subTab, setSubTab] = useState({
    patients_payments: 'patients',
    hospital_rules: 'hospital',
    ai_bot: 'telegram',
  })
  const [wsConnected, setWsConnected] = useState(false)
  const [refreshSignal, setRefreshSignal] = useState(0)

  useEffect(() => {
    return connectDashboardWS(
      () => setRefreshSignal((s) => s + 1),
      (connected) => setWsConnected(connected),
    )
  }, [])

  const currentNav = NAV_ITEMS.find((n) => n.id === activeTab)

  return (
    <div className="min-h-screen flex">
      <aside className="w-68 bg-gradient-to-b from-[#0A1828] via-[#0d2137] to-[#081320] text-white flex flex-col shrink-0 shadow-2xl border-r border-[#BFA181]/20">
        <div className="p-5 border-b border-[#BFA181]/20 flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-[#178582] to-[#0f5e5c] border border-[#BFA181]/50 flex items-center justify-center text-[#BFA181] med-icon-3d">
            <Activity className="w-5 h-5" />
          </div>
          <div>
            <h1 className="font-bold text-white tracking-tight leading-tight">MediDesk</h1>
            <p className="text-[11px] text-[#BFA181] font-medium">Official Hospital Portal</p>
          </div>
        </div>

        <nav className="flex-1 p-3.5 space-y-1.5 overflow-y-auto">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon
            const active = activeTab === item.id
            return (
              <button
                key={item.id}
                onClick={() => setActiveTab(item.id)}
                className={`w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-sm font-medium transition-all ${
                  active
                    ? 'bg-gradient-to-r from-[#178582] to-[#126b68] text-white font-semibold shadow-lg shadow-[#178582]/35 border border-[#BFA181]/40 translate-x-0.5'
                    : 'text-slate-300 hover:bg-white/5 hover:text-[#BFA181]'
                }`}
              >
                <Icon className="w-4 h-4 shrink-0" />
                <span className="truncate">{item.label}</span>
              </button>
            )
          })}
        </nav>

        <div className="p-4 m-3 rounded-xl bg-white/5 border border-[#BFA181]/25 text-xs space-y-1.5 backdrop-blur">
          <div className="flex items-center justify-between text-slate-200">
            <span className="inline-flex items-center gap-1.5 font-medium">
              <Wifi className={`w-3.5 h-3.5 ${wsConnected ? 'text-[#178582]' : 'text-[#BFA181] animate-pulse'}`} />
              {wsConnected ? 'Live Sync Active' : 'Reconnecting...'}
            </span>
          </div>
          <p className="font-semibold text-[#BFA181] flex items-center gap-1.5">
            <ShieldCheck className="w-3.5 h-3.5 text-[#178582]" /> Hospital Admin
          </p>
        </div>
      </aside>

      <div className="flex-1 flex flex-col min-w-0">
        <header className="px-6 py-3.5 bg-white/90 backdrop-blur-md border-b border-[#0A1828]/10 flex items-center justify-between sticky top-0 z-20">
          <div>
            <h2 className="text-base font-bold text-[#0A1828] tracking-tight">{currentNav?.label}</h2>
            <p className="text-xs text-[#0A1828]/60">MediDesk Hospital Management & Agentic AI Platform</p>
          </div>
          <div className="flex items-center gap-2.5">
            <span className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold border ${
              wsConnected
                ? 'bg-[#178582]/10 text-[#0A1828] border-[#178582]/40'
                : 'bg-[#BFA181]/15 text-[#0A1828] border-[#BFA181]'
            }`}>
              <span className={`w-2 h-2 rounded-full ${wsConnected ? 'bg-[#178582]' : 'bg-[#BFA181] animate-pulse'}`} />
              {wsConnected ? 'Real-Time Connected' : 'Syncing...'}
            </span>
          </div>
        </header>

        <main className="flex-1 p-6 overflow-y-auto">
          {activeTab === 'overview' && <OverviewPage onNavigate={setActiveTab} refreshSignal={refreshSignal} />}
          {activeTab === 'appointments' && <AppointmentsPage refreshSignal={refreshSignal} />}
          {activeTab === 'doctors' && <DoctorsPage />}
          {activeTab === 'schedules' && <SchedulesPage />}
          {activeTab === 'patients_payments' && (
            <div>
              <SubTabBar
                tabs={[{ id: 'patients', label: 'Patients' }, { id: 'payments', label: 'Fees & Payments' }]}
                active={subTab.patients_payments}
                onChange={(id) => setSubTab((s) => ({ ...s, patients_payments: id }))}
              />
              {subTab.patients_payments === 'patients' ? <PatientsPage key={refreshSignal} /> : <PaymentsPage key={refreshSignal} />}
            </div>
          )}
          {activeTab === 'analytics' && <AnalyticsPage key={refreshSignal} />}
          {activeTab === 'hospital_rules' && (
            <div>
              <SubTabBar
                tabs={[{ id: 'hospital', label: 'Hospital Information' }, { id: 'rules', label: 'Booking & Cancellation Rules' }]}
                active={subTab.hospital_rules}
                onChange={(id) => setSubTab((s) => ({ ...s, hospital_rules: id }))}
              />
              {subTab.hospital_rules === 'hospital' ? <HospitalInfoPage /> : <RulesPage />}
            </div>
          )}
          {activeTab === 'ai_bot' && (
            <div>
              <SubTabBar
                tabs={[{ id: 'telegram', label: 'Telegram Bot Simulator' }, { id: 'knowledge', label: 'AI Knowledge Base (RAG)' }]}
                active={subTab.ai_bot}
                onChange={(id) => setSubTab((s) => ({ ...s, ai_bot: id }))}
              />
              {subTab.ai_bot === 'telegram' ? (
                <TelegramPage onBooked={() => setRefreshSignal((s) => s + 1)} />
              ) : (
                <KnowledgeBasePage />
              )}
            </div>
          )}
        </main>
      </div>
    </div>
  )
}
