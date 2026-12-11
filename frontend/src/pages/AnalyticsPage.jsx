import React, { useEffect, useState } from 'react'
import { Bar, BarChart, CartesianGrid, Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { apiFetch } from '../api'

const COLORS = ['#0d9488', '#6366f1', '#f59e0b', '#ec4899']

export default function AnalyticsPage() {
  const thirtyDaysAgo = new Date(Date.now() - 30 * 86400000).toISOString().slice(0, 10)
  const thirtyDaysAhead = new Date(Date.now() + 30 * 86400000).toISOString().slice(0, 10)
  const [startDate, setStartDate] = useState(thirtyDaysAgo)
  const [endDate, setEndDate] = useState(thirtyDaysAhead)
  const [data, setData] = useState(null)

  useEffect(() => {
    apiFetch(`/api/analytics/dashboard?start_date=${startDate}&end_date=${endDate}`).then(setData)
  }, [startDate, endDate])

  if (!data) return <div className="p-6 text-slate-500">Loading analytics...</div>

  const f = data.financials
  const m = data.metrics
  const sourcePie = [
    { name: 'Telegram', value: data.sources.telegram },
    { name: 'Manual', value: data.sources.manual },
  ]
  const feePie = [
    { name: 'Consultation Fees', value: f.expected_consultation_fees },
    { name: 'Follow-up Fees', value: f.expected_follow_up_fees },
  ]

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4 bg-white p-4 rounded-xl border border-slate-200 shadow-sm">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">Analytics & Financial Reports</h2>
          <p className="text-xs text-slate-500">Collected payments are tracked separately from expected consultation/follow-up fees</p>
        </div>
        <div className="flex items-center gap-2">
          <input type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} className="px-2.5 py-1.5 border rounded-lg text-sm border-slate-300" />
          <span className="text-slate-400">to</span>
          <input type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)} className="px-2.5 py-1.5 border rounded-lg text-sm border-slate-300" />
        </div>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm">
          <p className="text-xs text-slate-500">EXPECTED REVENUE</p>
          <p className="text-xl font-bold text-slate-900 mt-1">₹{f.expected_total_revenue}</p>
        </div>
        <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm">
          <p className="text-xs text-slate-500">ACTUAL COLLECTED</p>
          <p className="text-xl font-bold text-emerald-700 mt-1">₹{f.actual_collected_payments}</p>
        </div>
        <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm">
          <p className="text-xs text-slate-500">PATIENT RETENTION</p>
          <p className="text-xl font-bold text-teal-700 mt-1">{m.patient_retention_rate_pct}%</p>
        </div>
        <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm">
          <p className="text-xs text-slate-500">AVG LEAD TIME</p>
          <p className="text-xl font-bold text-indigo-700 mt-1">{m.avg_booking_lead_time_hours} hrs</p>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm">
          <h3 className="text-sm font-semibold text-slate-800 mb-3">Doctor-wise Expected vs Collected Revenue</h3>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.doctor_breakdown}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="doctor_name" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <Legend />
                <Bar dataKey="expected_revenue" fill="#6366f1" name="Expected (₹)" />
                <Bar dataKey="collected_revenue" fill="#0d9488" name="Collected (₹)" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm">
          <h3 className="text-sm font-semibold text-slate-800 mb-3">Peak Booking Hours</h3>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.peak_hours}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="hour" tick={{ fontSize: 11 }} />
                <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                <Tooltip />
                <Bar dataKey="count" fill="#0d9488" name="Appointments" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm">
          <h3 className="text-sm font-semibold text-slate-800 mb-2">Telegram vs Manual Booking Sources</h3>
          <div className="h-52">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie data={sourcePie} dataKey="value" nameKey="name" outerRadius={75} label>
                  {sourcePie.map((_, i) => <Cell key={i} fill={COLORS[i % COLORS.length]} />)}
                </Pie>
                <Tooltip />
                <Legend />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm">
          <h3 className="text-sm font-semibold text-slate-800 mb-2">Consultation vs Follow-up Fees</h3>
          <div className="h-52">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie data={feePie} dataKey="value" nameKey="name" outerRadius={75} label>
                  {feePie.map((_, i) => <Cell key={i} fill={COLORS[(i + 2) % COLORS.length]} />)}
                </Pie>
                <Tooltip />
                <Legend />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>
    </div>
  )
}
