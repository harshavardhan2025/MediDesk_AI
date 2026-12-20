import React, { useEffect, useState } from 'react'
import { Eye, EyeOff, Plus } from 'lucide-react'
import { apiFetch } from '../api'

export function PatientsPage({ refreshSignal }) {
  const [patients, setPatients] = useState([])
  const [reveal, setReveal] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    setError('')
    apiFetch(`/api/patients?reveal_sensitive=${reveal}`)
      .then(setPatients)
      .catch((err) => setError(err.message || 'Failed to load patients.'))
  }, [reveal, refreshSignal])

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 bg-white p-4 rounded-xl border border-slate-200 shadow-sm">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">Patients Directory</h2>
          <p className="text-xs text-slate-500">Sensitive phone & medical fields are encrypted at rest</p>
        </div>
        <button type="button" onClick={() => setReveal(!reveal)} className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium bg-slate-100 hover:bg-slate-200 rounded-lg text-slate-700">
          {reveal ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
          {reveal ? 'Mask Sensitive Info' : 'Decrypt Phone Numbers'}
        </button>
      </div>

      {error && <div className="p-3 bg-rose-50 border border-rose-200 text-rose-700 text-sm rounded-xl">{error}</div>}

      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-x-auto">
        <table className="w-full text-sm text-left">
          <thead className="bg-slate-50 text-xs uppercase text-slate-500">
            <tr>
              <th className="px-4 py-3">Patient Name</th>
              <th className="px-4 py-3">Age / Gender</th>
              <th className="px-4 py-3">City</th>
              <th className="px-4 py-3">Phone</th>
              <th className="px-4 py-3">Total Appointments</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {patients.map((p) => (
              <tr key={p.id} className="hover:bg-slate-50">
                <td className="px-4 py-3 font-medium text-slate-900">{p.full_name}</td>
                <td className="px-4 py-3">{p.age ? `${p.age} yrs` : '—'} · {p.gender || '—'}</td>
                <td className="px-4 py-3">{p.city || '—'}</td>
                <td className="px-4 py-3 font-mono text-xs">{p.phone}</td>
                <td className="px-4 py-3">{p.total_appointments}</td>
              </tr>
            ))}
            {patients.length === 0 && (
              <tr><td colSpan={5} className="px-4 py-6 text-center text-slate-400">No patients registered yet.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}

export function PaymentsPage({ refreshSignal }) {
  const [payments, setPayments] = useState([])
  const [appointments, setAppointments] = useState([])
  const [form, setForm] = useState({ appointment_id: '', amount: '', payment_method: 'UPI', transaction_ref: '' })
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const load = async () => {
    setError('')
    try {
      const [pays, appts] = await Promise.all([apiFetch('/api/payments'), apiFetch('/api/appointments')])
      setPayments(pays)
      setAppointments(appts.filter((a) => a.status !== 'Cancelled' && a.status !== 'Rescheduled'))
    } catch (err) {
      setError(err.message || 'Failed to load payments.')
    }
  }

  useEffect(() => { load() }, [refreshSignal])

  const submit = async (e) => {
    e.preventDefault()
    setError('')
    setNotice('')
    const amountVal = Number(form.amount)
    if (!Number.isFinite(amountVal) || amountVal <= 0) {
      setError('Payment amount must be greater than zero.')
      return
    }
    try {
      await apiFetch('/api/payments', {
        method: 'POST',
        body: JSON.stringify({
          appointment_id: Number(form.appointment_id),
          amount: amountVal,
          payment_method: form.payment_method,
          transaction_ref: form.transaction_ref.trim() || null,
        }),
      })
      setForm({ appointment_id: '', amount: '', payment_method: 'UPI', transaction_ref: '' })
      setNotice('Payment recorded successfully.')
      load()
    } catch (err) {
      setError(err.message)
    }
  }

  return (
    <div className="space-y-6">
      {error && <div className="p-3 bg-rose-50 border border-rose-200 text-rose-700 text-sm rounded-xl">{error}</div>}
      {notice && <div className="p-3 bg-emerald-50 border border-emerald-200 text-emerald-800 text-sm rounded-xl">{notice}</div>}

      <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm space-y-4">
        <h2 className="text-lg font-semibold text-slate-900">Record Payment</h2>
        <form onSubmit={submit} className="grid grid-cols-1 md:grid-cols-6 gap-3 text-sm">
          <select
            required
            value={form.appointment_id}
            onChange={(e) => {
              const appt = appointments.find((a) => String(a.id) === e.target.value)
              const due = appt ? Math.max(0, Number(appt.fee_amount) - Number(appt.paid_amount || 0)) : ''
              setForm({ ...form, appointment_id: e.target.value, amount: due === '' ? '' : String(due > 0 ? due : appt.fee_amount) })
            }}
            className="md:col-span-2 px-3 py-2 border rounded-lg border-slate-300"
          >
            <option value="">Select Appointment Token...</option>
            {appointments.map((a) => {
              const due = Math.max(0, Number(a.fee_amount) - Number(a.paid_amount || 0))
              return (
                <option key={a.id} value={a.id}>
                  {a.token_number} · {a.patient_name} (Due ₹{due} / ₹{a.fee_amount})
                </option>
              )
            })}
          </select>
          <input type="number" min="1" step="any" required placeholder="Amount (₹)" value={form.amount} onChange={(e) => setForm({ ...form, amount: e.target.value })} className="px-3 py-2 border rounded-lg border-slate-300" />
          <select value={form.payment_method} onChange={(e) => setForm({ ...form, payment_method: e.target.value })} className="px-3 py-2 border rounded-lg border-slate-300">
            <option value="UPI">UPI</option>
            <option value="Cash">Cash</option>
            <option value="Card">Card</option>
            <option value="Online">Online</option>
          </select>
          <input placeholder="Txn Ref (optional)" value={form.transaction_ref} onChange={(e) => setForm({ ...form, transaction_ref: e.target.value })} className="px-3 py-2 border rounded-lg border-slate-300" />
          <button type="submit" className="inline-flex items-center justify-center gap-1.5 px-4 py-2 bg-teal-600 text-white rounded-lg font-medium hover:bg-teal-700">
            <Plus className="w-4 h-4" /> Record Paid
          </button>
        </form>
      </div>

      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-x-auto">
        <table className="w-full text-sm text-left">
          <thead className="bg-slate-50 text-xs uppercase text-slate-500">
            <tr>
              <th className="px-4 py-3">Token</th>
              <th className="px-4 py-3">Patient</th>
              <th className="px-4 py-3">Doctor</th>
              <th className="px-4 py-3">Amount</th>
              <th className="px-4 py-3">Method</th>
              <th className="px-4 py-3">Reference</th>
              <th className="px-4 py-3">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {payments.map((p) => (
              <tr key={p.id} className="hover:bg-slate-50">
                <td className="px-4 py-3 font-mono text-xs">{p.token_number}</td>
                <td className="px-4 py-3">{p.patient_name}</td>
                <td className="px-4 py-3">{p.doctor_name}</td>
                <td className="px-4 py-3 font-semibold text-emerald-700">₹{p.amount}</td>
                <td className="px-4 py-3">{p.payment_method}</td>
                <td className="px-4 py-3 font-mono text-xs text-slate-500">{p.transaction_ref || '—'}</td>
                <td className="px-4 py-3"><span className="px-2 py-0.5 text-xs rounded-full bg-emerald-100 text-emerald-800">{p.status}</span></td>
              </tr>
            ))}
            {payments.length === 0 && (
              <tr><td colSpan={7} className="px-4 py-6 text-center text-slate-400">No payments recorded yet.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
