import React, { useEffect, useState } from 'react'
import { AlertTriangle, CalendarCheck, CheckCircle2, Clock, IndianRupee, RefreshCw, XCircle } from 'lucide-react'
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { apiFetch } from '../api'
import { getISTDateString, getStatusBadgeClass } from '../utils/date'

export default function OverviewPage({ onNavigate, refreshSignal }) {
  const today = getISTDateString(0)
  const thirtyDaysAgo = getISTDateString(-30)
  const thirtyDaysAhead = getISTDateString(30)

  const [startDate, setStartDate] = useState(thirtyDaysAgo)
  const [endDate, setEndDate] = useState(thirtyDaysAhead)
  const [closingDate, setClosingDate] = useState(today)
  const [analytics, setAnalytics] = useState(null)
  const [dailyClosing, setDailyClosing] = useState(null)
  const [recentAppts, setRecentAppts] = useState([])
  const [pendingCancels, setPendingCancels] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const loadData = async () => {
    setLoading(true)
    setError('')
    try {
      const [an, dc, appts, cancels] = await Promise.all([
        apiFetch(`/api/analytics/dashboard?start_date=${startDate}&end_date=${endDate}`),
        apiFetch(`/api/analytics/daily-closing?target_date=${closingDate}`),
        apiFetch(`/api/appointments?start_date=${startDate}&end_date=${endDate}`),
        apiFetch('/api/cancellations?status=Pending'),
      ])
      setAnalytics(an)
      setDailyClosing(dc)
      setRecentAppts(appts.slice(0, 8))
      setPendingCancels(cancels)
    } catch (err) {
      setError(err.message || 'Failed to load dashboard overview.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadData()
  }, [startDate, endDate, closingDate, refreshSignal])

  const s = analytics?.summary || {}
  const f = analytics?.financials || {}

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4 bg-white p-4 rounded-xl border border-slate-200 shadow-sm">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">Hospital Operations Overview</h2>
          <p className="text-sm text-slate-500">Real-time bookings, daily closing, and revenue visibility</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <label className="text-xs font-medium text-slate-500">From</label>
          <input type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} className="px-2.5 py-1.5 text-sm border rounded-lg border-slate-300" />
          <label className="text-xs font-medium text-slate-500">To</label>
          <input type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)} className="px-2.5 py-1.5 text-sm border rounded-lg border-slate-300" />
          <button type="button" onClick={loadData} className="inline-flex items-center gap-1.5 px-3 py-1.5 text-sm font-medium bg-slate-100 hover:bg-slate-200 rounded-lg text-slate-700">
            <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} /> Refresh
          </button>
        </div>
      </div>

      {error && (
        <div className="p-3 bg-rose-50 border border-rose-200 text-rose-700 text-sm rounded-xl">
          {error}
        </div>
      )}

      {(s.flagged_reschedule > 0 || pendingCancels.length > 0) && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {s.flagged_reschedule > 0 && (
            <div className="flex items-center justify-between gap-3 p-4 bg-amber-50 border border-amber-200 rounded-xl med-card-hover">
              <div className="flex items-center gap-3">
                <AlertTriangle className="w-5 h-5 text-amber-600 shrink-0" />
                <div>
                  <p className="text-sm font-semibold text-amber-900">{s.flagged_reschedule} Appointment(s) Flagged for Reschedule</p>
                  <p className="text-xs text-amber-700">Doctor schedule or availability changed after booking.</p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => onNavigate('appointments', { flaggedOnly: true })}
                className="px-3 py-1.5 text-xs font-semibold bg-amber-600 text-white rounded-lg hover:bg-amber-700 shrink-0"
              >
                Review
              </button>
            </div>
          )}
          {pendingCancels.length > 0 && (
            <div className="flex items-center justify-between gap-3 p-4 bg-rose-50 border border-rose-200 rounded-xl med-card-hover">
              <div className="flex items-center gap-3">
                <Clock className="w-5 h-5 text-rose-600 shrink-0" />
                <div>
                  <p className="text-sm font-semibold text-rose-900">{pendingCancels.length} Cancellation Request(s) Pending Approval</p>
                  <p className="text-xs text-rose-700">Submitted within hospital cutoff window.</p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => onNavigate('appointments')}
                className="px-3 py-1.5 text-xs font-semibold bg-rose-600 text-white rounded-lg hover:bg-rose-700 shrink-0"
              >
                Approve / Reject
              </button>
            </div>
          )}
        </div>
      )}

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-white p-5 rounded-xl border border-slate-200 med-kpi-3d">
          <div className="flex items-center justify-between text-slate-500 text-xs font-semibold">
            <span>TOTAL APPOINTMENTS</span>
            <span className="w-8 h-8 rounded-lg bg-gradient-to-br from-slate-800 to-teal-600 text-white flex items-center justify-center med-icon-3d">
              <CalendarCheck className="w-4 h-4" />
            </span>
          </div>
          <p className="mt-2 text-2xl font-bold text-slate-900">{s.total_appointments ?? 0}</p>
          <p className="mt-1 text-xs text-slate-500">Pending/Upcoming: {s.pending_or_upcoming ?? 0}</p>
        </div>

        <div className="bg-white p-5 rounded-xl border border-slate-200 med-kpi-3d">
          <div className="flex items-center justify-between text-slate-500 text-xs font-semibold">
            <span>COMPLETED VISITS</span>
            <span className="w-8 h-8 rounded-lg bg-gradient-to-br from-teal-500 to-emerald-600 text-white flex items-center justify-center med-icon-3d">
              <CheckCircle2 className="w-4 h-4" />
            </span>
          </div>
          <p className="mt-2 text-2xl font-bold text-emerald-700">{s.completed ?? 0}</p>
          <p className="mt-1 text-xs text-slate-500">Staff-verified completions</p>
        </div>

        <div className="bg-white p-5 rounded-xl border border-slate-200 med-kpi-3d">
          <div className="flex items-center justify-between text-slate-500 text-xs font-semibold">
            <span>CANCELLED / NO-SHOW</span>
            <span className="w-8 h-8 rounded-lg bg-gradient-to-br from-rose-500 to-amber-500 text-white flex items-center justify-center med-icon-3d">
              <XCircle className="w-4 h-4" />
            </span>
          </div>
          <p className="mt-2 text-2xl font-bold text-slate-900">
            {s.cancelled ?? 0} <span className="text-sm font-medium text-slate-500">/ {s.no_shows ?? 0}</span>
          </p>
          <p className="mt-1 text-xs text-slate-500">All cancellations & missed visits</p>
        </div>

        <div className="bg-white p-5 rounded-xl border border-slate-200 med-kpi-3d">
          <div className="flex items-center justify-between text-slate-500 text-xs font-semibold">
            <span>COLLECTED vs EXPECTED</span>
            <span className="w-8 h-8 rounded-lg bg-gradient-to-br from-amber-500 to-orange-500 text-white flex items-center justify-center med-icon-3d">
              <IndianRupee className="w-4 h-4" />
            </span>
          </div>
          <p className="mt-2 text-2xl font-bold text-slate-900">₹{f.actual_collected_payments ?? 0}</p>
          <p className="mt-1 text-xs text-slate-500">Expected Fees: ₹{f.expected_total_revenue ?? 0}</p>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 bg-white p-5 rounded-xl border border-slate-200 shadow-sm med-card-hover">
          <h3 className="text-sm font-semibold text-slate-800 mb-4">Daily Appointment Trends (Telegram vs Manual)</h3>
          <div className="h-64">
            {(analytics?.daily_trends || []).length === 0 ? (
              <div className="h-full flex items-center justify-center text-sm text-slate-400">No appointment data in selected date range</div>
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={analytics?.daily_trends || []}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Legend />
                  <Bar dataKey="telegram" stackId="a" fill="#0d9488" name="Telegram" radius={[0, 0, 0, 0]} />
                  <Bar dataKey="manual" stackId="a" fill="#6366f1" name="Manual" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            )}
          </div>
        </div>

        <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm space-y-4 med-card-hover">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-slate-800">Daily Closing Summary</h3>
            <input type="date" value={closingDate} onChange={(e) => setClosingDate(e.target.value)} className="px-2 py-1 text-xs border rounded-lg border-slate-300" />
          </div>
          {dailyClosing ? (
            <div className="space-y-2.5 text-sm">
              <div className="flex justify-between py-1 border-b border-slate-100">
                <span className="text-slate-600">Total Booked</span>
                <span className="font-semibold text-slate-900">{dailyClosing.total_booked}</span>
              </div>
              <div className="flex justify-between py-1 border-b border-slate-100">
                <span className="text-slate-600">Completed</span>
                <span className="font-semibold text-emerald-700">{dailyClosing.completed}</span>
              </div>
              <div className="flex justify-between py-1 border-b border-slate-100">
                <span className="text-slate-600">Pending / Confirmed</span>
                <span className="font-semibold text-teal-700">{dailyClosing.pending_or_confirmed}</span>
              </div>
              <div className="flex justify-between py-1 border-b border-slate-100">
                <span className="text-slate-600">Cancelled / No-shows</span>
                <span className="font-semibold text-rose-600">{dailyClosing.cancelled} / {dailyClosing.no_shows}</span>
              </div>
              <div className="flex justify-between py-1 border-b border-slate-100">
                <span className="text-slate-600">Recorded Fees</span>
                <span className="font-semibold text-slate-900">₹{dailyClosing.total_consultation_fees_recorded}</span>
              </div>
              <div className="flex justify-between py-1">
                <span className="text-slate-600">Actual Collected</span>
                <span className="font-bold text-indigo-700">₹{dailyClosing.actual_payments_collected}</span>
              </div>
            </div>
          ) : (
            <p className="text-xs text-slate-400">Loading daily summary...</p>
          )}
        </div>
      </div>

      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between">
          <h3 className="text-sm font-semibold text-slate-800">Recent Appointments</h3>
          <button type="button" onClick={() => onNavigate('appointments')} className="text-xs font-medium text-teal-600 hover:text-teal-700">View All →</button>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm text-left">
            <thead className="bg-slate-50 text-slate-500 text-xs uppercase">
              <tr>
                <th className="px-4 py-3">Token</th>
                <th className="px-4 py-3">Patient</th>
                <th className="px-4 py-3">Doctor</th>
                <th className="px-4 py-3">Date & Slot</th>
                <th className="px-4 py-3">Source</th>
                <th className="px-4 py-3">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {recentAppts.map((a) => (
                <tr key={a.id} className="hover:bg-slate-50">
                  <td className="px-4 py-3 font-mono text-xs font-semibold text-slate-800">{a.token_number}</td>
                  <td className="px-4 py-3 text-slate-900">{a.patient_name}</td>
                  <td className="px-4 py-3 text-slate-700">{a.doctor_name}</td>
                  <td className="px-4 py-3 text-slate-700">{a.appointment_date} · {a.slot_start}</td>
                  <td className="px-4 py-3 capitalize text-slate-600">{a.booking_source}</td>
                  <td className="px-4 py-3">
                    <span className={`px-2 py-0.5 text-xs font-medium rounded-full ${getStatusBadgeClass(a.status)}`}>{a.status}</span>
                  </td>
                </tr>
              ))}
              {recentAppts.length === 0 && (
                <tr><td colSpan={6} className="px-4 py-6 text-center text-slate-400">No appointments in selected range</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
