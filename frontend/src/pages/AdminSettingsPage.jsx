import React, { useEffect, useState } from 'react'
import { Plus, Save, Shield } from 'lucide-react'
import { apiFetch } from '../api'

export function StaffPermissionsPage() {
  const [staff, setStaff] = useState([])
  const [logs, setLogs] = useState([])
  const [form, setForm] = useState({ email: '', full_name: '', role: 'receptionist', password: '' })
  const [err, setErr] = useState('')

  const load = async () => {
    try {
      const [s, l] = await Promise.all([apiFetch('/api/auth/staff'), apiFetch('/api/auth/audit-logs?limit=40')])
      setStaff(s)
      setLogs(l)
    } catch (e) {
      setErr(e.message)
    }
  }

  useEffect(() => { load() }, [])

  const createStaff = async (e) => {
    e.preventDefault()
    setErr('')
    try {
      await apiFetch('/api/auth/staff', { method: 'POST', body: JSON.stringify(form) })
      setForm({ email: '', full_name: '', role: 'receptionist', password: '' })
      load()
    } catch (e2) {
      setErr(e2.message)
    }
  }

  return (
    <div className="space-y-6">
      {err && <div className="p-3 bg-rose-50 text-rose-700 text-sm rounded-lg border border-rose-200">{err}</div>}
      <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm space-y-4">
        <h3 className="text-sm font-semibold text-slate-800 flex items-center gap-2"><Shield className="w-4 h-4 text-teal-600" /> Add Staff Account (RBAC)</h3>
        <form onSubmit={createStaff} className="grid grid-cols-1 md:grid-cols-5 gap-3 text-sm">
          <input required placeholder="Full Name" value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} className="px-3 py-2 border rounded-lg border-slate-300" />
          <input required type="email" placeholder="Email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} className="px-3 py-2 border rounded-lg border-slate-300" />
          <select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })} className="px-3 py-2 border rounded-lg border-slate-300">
            <option value="admin">admin</option>
            <option value="receptionist">receptionist</option>
            <option value="doctor">doctor</option>
            <option value="analyst">analyst</option>
          </select>
          <input required type="password" placeholder="Password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} className="px-3 py-2 border rounded-lg border-slate-300" />
          <button type="submit" className="inline-flex items-center justify-center gap-1 px-4 py-2 bg-teal-600 text-white rounded-lg font-medium">
            <Plus className="w-4 h-4" /> Add Staff
          </button>
        </form>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-200 text-sm font-semibold">Staff Users</div>
          <div className="divide-y divide-slate-100">
            {staff.map((u) => (
              <div key={u.id} className="p-3 flex items-center justify-between text-sm">
                <div>
                  <p className="font-medium text-slate-900">{u.full_name}</p>
                  <p className="text-xs text-slate-500">{u.email}</p>
                </div>
                <span className="px-2 py-0.5 text-xs bg-slate-100 rounded-full capitalize">{u.role}</span>
              </div>
            ))}
          </div>
        </div>

        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-200 text-sm font-semibold">Recent Audit Trail</div>
          <div className="max-h-80 overflow-y-auto divide-y divide-slate-100">
            {logs.map((l) => (
              <div key={l.id} className="p-3 text-xs">
                <div className="flex justify-between text-slate-500">
                  <span className="font-semibold text-slate-800">{l.action}</span>
                  <span>{l.staff_name}</span>
                </div>
                <p className="text-slate-500 mt-0.5">{l.entity_type} #{l.entity_id}</p>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}

export function RulesPage() {
  const [rules, setRules] = useState(null)
  const [msg, setMsg] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    setError('')
    apiFetch('/api/hospital')
      .then((h) => setRules(h.policy_config))
      .catch((err) => setError(err.message || 'Failed to load hospital rules.'))
  }, [])

  const save = async (e) => {
    e.preventDefault()
    setMsg('')
    setError('')
    try {
      const updated = await apiFetch('/api/hospital/policies', { method: 'PUT', body: JSON.stringify(rules) })
      setRules(updated)
      setMsg('Booking & cancellation rules updated.')
    } catch (err) {
      setError(err.message)
    }
  }

  if (!rules) {
    return (
      <div className={`p-6 rounded-xl ${error ? 'bg-rose-50 border border-rose-200 text-rose-700' : 'text-slate-500'}`}>
        {error || 'Loading rules...'}
      </div>
    )
  }

  return (
    <form onSubmit={save} className="max-w-2xl bg-white p-6 rounded-xl border border-slate-200 shadow-sm space-y-5">
      <div>
        <h2 className="text-lg font-semibold text-slate-900">Booking & Cancellation Rules</h2>
        <p className="text-xs text-slate-500">Configure cutoff windows, advance booking limits, and completion verification</p>
      </div>
      {error && <div className="p-3 bg-rose-50 border border-rose-200 text-rose-700 text-sm rounded-lg">{error}</div>}
      {msg && <div className="p-3 bg-emerald-50 border border-emerald-200 text-emerald-800 text-sm rounded-lg">{msg}</div>}
      <div className="space-y-4 text-sm">
        <div>
          <label className="block text-xs font-medium text-slate-600 mb-1">Auto-Cancellation Cutoff (Hours before appointment)</label>
          <input type="number" min="0" step="0.5" value={rules.auto_cancel_cutoff_hours} onChange={(e) => setRules({ ...rules, auto_cancel_cutoff_hours: Number(e.target.value) })} className="w-full px-3 py-2 border rounded-lg border-slate-300" />
          <p className="text-xs text-slate-400 mt-1">Before cutoff: auto-cancelled. Within cutoff: requires human staff approval.</p>
        </div>
        <div>
          <label className="block text-xs font-medium text-slate-600 mb-1">Max Advance Booking Window (Days)</label>
          <input type="number" min="1" value={rules.max_advance_booking_days} onChange={(e) => setRules({ ...rules, max_advance_booking_days: Number(e.target.value) })} className="w-full px-3 py-2 border rounded-lg border-slate-300" />
        </div>
        <label className="flex items-center gap-2.5">
          <input type="checkbox" checked={rules.allow_same_day_booking} onChange={(e) => setRules({ ...rules, allow_same_day_booking: e.target.checked })} className="w-4 h-4 accent-teal-600" />
          <span>Allow same-day future slot bookings</span>
        </label>
        <label className="flex items-center gap-2.5">
          <input type="checkbox" checked={rules.require_verified_completion} onChange={(e) => setRules({ ...rules, require_verified_completion: e.target.checked })} className="w-4 h-4 accent-teal-600" />
          <span>Require staff verification to mark appointments Completed (never auto-complete)</span>
        </label>
        <label className="flex items-center gap-2.5">
          <input type="checkbox" checked={rules.allow_telegram_booking} onChange={(e) => setRules({ ...rules, allow_telegram_booking: e.target.checked })} className="w-4 h-4 accent-teal-600" />
          <span>Enable Telegram AI Bot automatic booking</span>
        </label>
      </div>
      <button type="submit" className="inline-flex items-center gap-1.5 px-4 py-2 bg-teal-600 hover:bg-teal-700 text-white rounded-lg text-sm font-medium">
        <Save className="w-4 h-4" /> Save Rules
      </button>
    </form>
  )
}
