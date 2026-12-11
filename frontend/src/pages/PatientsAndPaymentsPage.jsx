import React, { useEffect, useState } from 'react'
import { Eye, EyeOff, IndianRupee, Plus } from 'lucide-react'
import { apiFetch } from '../api'

export function PatientsPage() {
  const [patients, setPatients] = useState([])
  const [reveal, setReveal] = useState(false)

  useEffect(() => {
    apiFetch(`/api/patients?reveal_sensitive=${reveal}`).then(setPatients)
  }, [reveal])

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between bg-white p-4 rounded-xl border border-slate-200 shadow-sm">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">Patients Directory</h2>
          <p className="text-xs text-slate-500">Sensitive phone & medical fields are encrypted at rest</p>
        </div>
        <button onClick={() => setReveal(!reveal)} className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium bg-slate-100 hover:bg-slate-200 rounded-lg">
          {reveal ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
          {reveal ? 'Mask Sensitive Info' : 'Decrypt Phone Numbers'}
        </button>
      </div>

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
              <tr key={p.id}>
                <td className="px-4 py-3 font-medium text-slate-900">{p.full_name}</td>
                <td className="px-4 py-3">{p.age ? `${p.age} yrs` : '—'} · {p.gender || '—'}</td>
                <td className="px-4 py-3">{p.city || '—'}</td>
                <td className="px-4 py-3 font-mono text-xs">{p.phone}</td>
                <td className="px-4 py-3">{p.total_appointments}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

export function PaymentsPage() {
  const [payments, setPayments] = useState([])
  const [appointments, setAppointments] = useState([])
  const [form, setForm] = useState({ appointment_id: '', amount: '', payment_method: 'UPI', transaction_ref: '' })

  const load = async () => {
    const [pays, appts] = await Promise.all([apiFetch('/api/payments'), apiFetch('/api/appointments')])
    setPayments(pays)
    setAppointments(appts.filter((a) => a.status !== 'Cancelled'))
  }

  useEffect(() => { load() }, [])

  const submit = async (e) => {
    e.preventDefault()
    await apiFetch('/api/payments', {
      method: 'POST',
      body: JSON.stringify({
        appointment_id: Number(form.appointment_id),
        amount: Number(form.amount),
        payment_method: form.payment_method,
        transaction_ref: form.transaction_ref || null,
      }),
    })
    setForm({ appointment_id: '', amount: '', payment_method: 'UPI', transaction_ref: '' })
    load()
  }

  return (
    <div className="space-y-6">
      <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm space-y-4">
        <h2 className="text-lg font-semibold text-slate-900">Record Payment</h2>
        <form onSubmit={submit} className="grid grid-cols-1 md:grid-cols-5 gap-3 text-sm">
          <select required value={form.appointment_id} onChange={(e) => {
            const appt = appointments.find((a) => String(a.id) === e.target.value)
            setForm({ ...form, appointment_id: e.target.value, amount: appt ? String(appt.fee_amount) : '' })
          }} className="md:col-span-2 px-3 py-2 border rounded-lg border-slate-300">
            <option value="">Select Appointment Token...</option>
            {appointments.map((a) => (
              <option key={a.id} value={a.id}>{a.token_number} · {a.patient_name} (Fee ₹{a.fee_amount})</option>
            ))}
          </select>
          <input type="number" required placeholder="Amount (₹)" value={form.amount} onChange={(e) => setForm({ ...form, amount: e.target.value })} className="px-3 py-2 border rounded-lg border-slate-300" />
          <select value={form.payment_method} onChange={(e) => setForm({ ...form, payment_method: e.target.value })} className="px-3 py-2 border rounded-lg border-slate-300">
            <option value="UPI">UPI</option>
            <option value="Cash">Cash</option>
            <option value="Card">Card</option>
            <option value="Online">Online</option>
          </select>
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
              <th className="px-4 py-3">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {payments.map((p) => (
              <tr key={p.id}>
                <td className="px-4 py-3 font-mono text-xs">{p.token_number}</td>
                <td className="px-4 py-3">{p.patient_name}</td>
                <td className="px-4 py-3">{p.doctor_name}</td>
                <td className="px-4 py-3 font-semibold text-emerald-700">₹{p.amount}</td>
                <td className="px-4 py-3">{p.payment_method}</td>
                <td className="px-4 py-3"><span className="px-2 py-0.5 text-xs rounded-full bg-emerald-100 text-emerald-800">{p.status}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
