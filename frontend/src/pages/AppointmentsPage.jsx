import React, { useEffect, useState } from 'react'
import { AlertTriangle, Check, Plus, RefreshCw, X } from 'lucide-react'
import { apiFetch } from '../api'

export default function AppointmentsPage({ refreshSignal }) {
  const [appointments, setAppointments] = useState([])
  const [cancellations, setCancellations] = useState([])
  const [doctors, setDoctors] = useState([])
  const [statusFilter, setStatusFilter] = useState('')
  const [sourceFilter, setSourceFilter] = useState('')
  const [flaggedOnly, setFlaggedOnly] = useState(false)
  const [showBookModal, setShowBookModal] = useState(false)
  const [bookForm, setBookForm] = useState({
    patient_name: '',
    patient_phone: '',
    doctor_id: '',
    appointment_date: new Date(Date.now() + 86400000).toISOString().slice(0, 10),
    slot_start: '',
    visit_type: 'consultation',
    notes: '',
  })
  const [availableSlots, setAvailableSlots] = useState([])
  const [error, setError] = useState('')
  const [remarksMap, setRemarksMap] = useState({})

  const load = async () => {
    const params = new URLSearchParams()
    if (statusFilter) params.set('status', statusFilter)
    if (sourceFilter) params.set('source', sourceFilter)
    if (flaggedOnly) params.set('flagged_only', 'true')
    const [appts, cancels, docs] = await Promise.all([
      apiFetch(`/api/appointments?${params.toString()}`),
      apiFetch('/api/cancellations'),
      apiFetch('/api/doctors?include_inactive=false'),
    ])
    setAppointments(appts)
    setCancellations(cancels)
    setDoctors(docs)
    if (docs.length > 0 && !bookForm.doctor_id) {
      setBookForm((f) => ({ ...f, doctor_id: String(docs[0].id) }))
    }
  }

  useEffect(() => { load() }, [statusFilter, sourceFilter, flaggedOnly, refreshSignal])

  useEffect(() => {
    if (showBookModal && bookForm.doctor_id && bookForm.appointment_date) {
      apiFetch(`/api/doctors/${bookForm.doctor_id}/slots?target_date=${bookForm.appointment_date}`)
        .then((res) => {
          const open = (res.slots || []).filter((s) => s.available)
          setAvailableSlots(open)
          if (open.length > 0) setBookForm((f) => ({ ...f, slot_start: open[0].slot_start }))
          else setBookForm((f) => ({ ...f, slot_start: '' }))
        })
        .catch(() => setAvailableSlots([]))
    }
  }, [showBookModal, bookForm.doctor_id, bookForm.appointment_date])

  const submitManualBooking = async (e) => {
    e.preventDefault()
    setError('')
    try {
      await apiFetch('/api/appointments', {
        method: 'POST',
        body: JSON.stringify({
          ...bookForm,
          doctor_id: Number(bookForm.doctor_id),
          booking_source: 'manual',
        }),
      })
      setShowBookModal(false)
      load()
    } catch (err) {
      setError(err.message)
    }
  }

  const changeStatus = async (id, status) => {
    await apiFetch(`/api/appointments/${id}/status`, { method: 'PATCH', body: JSON.stringify({ status }) })
    load()
  }

  const directCancel = async (id) => {
    const reason = window.prompt('Enter cancellation reason for audit log:')
    if (!reason) return
    await apiFetch(`/api/appointments/${id}/direct-cancel`, { method: 'POST', body: JSON.stringify({ reason }) })
    load()
  }

  const reviewCancel = async (reqId, action) => {
    await apiFetch(`/api/cancellations/${reqId}/review`, {
      method: 'POST',
      body: JSON.stringify({ action, staff_remarks: remarksMap[reqId] || '' }),
    })
    load()
  }

  const pendingCancels = cancellations.filter((c) => c.status === 'Pending')

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4 bg-white p-4 rounded-xl border border-slate-200 shadow-sm">
        <div className="flex flex-wrap items-center gap-2">
          <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} className="px-3 py-1.5 text-sm border rounded-lg border-slate-300">
            <option value="">All Statuses</option>
            {['Pending', 'Confirmed', 'Cancellation requested', 'Cancelled', 'Completed', 'No-show', 'Rescheduled'].map((s) => (
              <option key={s} value={s}>{s}</option>
            ))}
          </select>
          <select value={sourceFilter} onChange={(e) => setSourceFilter(e.target.value)} className="px-3 py-1.5 text-sm border rounded-lg border-slate-300">
            <option value="">All Sources</option>
            <option value="telegram">Telegram</option>
            <option value="manual">Manual</option>
          </select>
          <label className="inline-flex items-center gap-1.5 text-sm text-slate-700 px-2">
            <input type="checkbox" checked={flaggedOnly} onChange={(e) => setFlaggedOnly(e.target.checked)} className="accent-amber-600" />
            Flagged for Reschedule
          </label>
        </div>
        <div className="flex items-center gap-2">
          <button onClick={load} className="p-2 bg-slate-100 rounded-lg hover:bg-slate-200"><RefreshCw className="w-4 h-4 text-slate-700" /></button>
          <button onClick={() => setShowBookModal(true)} className="inline-flex items-center gap-1.5 px-4 py-2 bg-teal-600 hover:bg-teal-700 text-white rounded-lg text-sm font-medium">
            <Plus className="w-4 h-4" /> New Manual Booking
          </button>
        </div>
      </div>

      {pendingCancels.length > 0 && (
        <div className="bg-rose-50 border border-rose-200 rounded-xl p-5 space-y-3">
          <h3 className="text-sm font-semibold text-rose-900">Cancellation Requests Requiring Staff Approval ({pendingCancels.length})</h3>
          <div className="space-y-2">
            {pendingCancels.map((c) => (
              <div key={c.id} className="bg-white p-3 rounded-lg border border-rose-200 flex flex-wrap items-center justify-between gap-3 text-sm">
                <div>
                  <span className="font-mono text-xs font-semibold mr-2">{c.token_number}</span>
                  <strong>{c.patient_name}</strong> · {c.doctor_name} ({c.appointment_date} {c.slot_start})
                  <p className="text-xs text-slate-500 mt-0.5">Reason: {c.reason}</p>
                </div>
                <div className="flex items-center gap-2">
                  <input
                    placeholder="Staff remarks..."
                    value={remarksMap[c.id] || ''}
                    onChange={(e) => setRemarksMap({ ...remarksMap, [c.id]: e.target.value })}
                    className="px-2.5 py-1 text-xs border rounded-lg border-slate-300"
                  />
                  <button onClick={() => reviewCancel(c.id, 'approve')} className="inline-flex items-center gap-1 px-2.5 py-1 bg-emerald-600 text-white text-xs rounded-lg">
                    <Check className="w-3.5 h-3.5" /> Approve
                  </button>
                  <button onClick={() => reviewCancel(c.id, 'reject')} className="inline-flex items-center gap-1 px-2.5 py-1 bg-rose-600 text-white text-xs rounded-lg">
                    <X className="w-3.5 h-3.5" /> Reject
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-x-auto">
        <table className="w-full text-sm text-left">
          <thead className="bg-slate-50 text-xs uppercase text-slate-500">
            <tr>
              <th className="px-4 py-3">Token</th>
              <th className="px-4 py-3">Patient</th>
              <th className="px-4 py-3">Doctor & Dept</th>
              <th className="px-4 py-3">Date & Time</th>
              <th className="px-4 py-3">Fee / Paid</th>
              <th className="px-4 py-3">Source</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {appointments.map((a) => (
              <tr key={a.id} className={a.needs_reschedule_attention ? 'bg-amber-50/70' : 'hover:bg-slate-50'}>
                <td className="px-4 py-3 font-mono text-xs font-semibold">
                  {a.token_number}
                  {a.needs_reschedule_attention && (
                    <span title={a.reschedule_reason} className="ml-1 inline-flex items-center text-amber-600">
                      <AlertTriangle className="w-3.5 h-3.5" />
                    </span>
                  )}
                </td>
                <td className="px-4 py-3">
                  <div className="font-medium text-slate-900">{a.patient_name}</div>
                  <div className="text-xs text-slate-500">
                    {a.patient_age ? `${a.patient_age}y` : ''}{a.patient_gender ? ` · ${a.patient_gender}` : ''}{a.patient_city ? ` · ${a.patient_city}` : ''}
                  </div>
                  <div className="text-[11px] text-slate-400">
                    {a.telegram_id ? `TG: ${a.telegram_id}` : `***${a.patient_phone_last4}`}
                  </div>
                </td>
                <td className="px-4 py-3">
                  <div>{a.doctor_name}</div>
                  <div className="text-xs text-slate-500">{a.department_name}</div>
                </td>
                <td className="px-4 py-3">{a.appointment_date}<br /><span className="text-xs text-slate-500">{a.slot_start} – {a.slot_end}</span></td>
                <td className="px-4 py-3">₹{a.fee_amount} <span className="text-xs text-emerald-700">(₹{a.paid_amount} paid)</span></td>
                <td className="px-4 py-3 capitalize">{a.booking_source}</td>
                <td className="px-4 py-3">
                  <span className="px-2 py-0.5 text-xs font-medium rounded-full bg-slate-100 text-slate-800">{a.status}</span>
                </td>
                <td className="px-4 py-3">
                  <div className="flex flex-wrap gap-1">
                    {a.status === 'Confirmed' && (
                      <>
                        <button onClick={() => changeStatus(a.id, 'Completed')} className="px-2 py-1 text-xs bg-emerald-50 text-emerald-700 rounded hover:bg-emerald-100">Complete</button>
                        <button onClick={() => changeStatus(a.id, 'No-show')} className="px-2 py-1 text-xs bg-amber-50 text-amber-700 rounded hover:bg-amber-100">No-show</button>
                        <button onClick={() => directCancel(a.id)} className="px-2 py-1 text-xs bg-rose-50 text-rose-700 rounded hover:bg-rose-100">Cancel</button>
                      </>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {showBookModal && (
        <div className="fixed inset-0 bg-slate-900/50 flex items-center justify-center p-4 z-50">
          <form onSubmit={submitManualBooking} className="bg-white rounded-2xl max-w-md w-full p-6 space-y-4 shadow-xl">
            <h3 className="text-lg font-semibold">Manual Appointment Booking</h3>
            {error && <div className="p-2.5 bg-rose-50 text-rose-700 text-xs rounded-lg border border-rose-200">{error}</div>}
            <div className="space-y-3 text-sm">
              <input required placeholder="Patient Full Name" value={bookForm.patient_name} onChange={(e) => setBookForm({ ...bookForm, patient_name: e.target.value })} className="w-full px-3 py-2 border rounded-lg border-slate-300" />
              <input required placeholder="Patient Phone" value={bookForm.patient_phone} onChange={(e) => setBookForm({ ...bookForm, patient_phone: e.target.value })} className="w-full px-3 py-2 border rounded-lg border-slate-300" />
              <select value={bookForm.doctor_id} onChange={(e) => setBookForm({ ...bookForm, doctor_id: e.target.value })} className="w-full px-3 py-2 border rounded-lg border-slate-300">
                {doctors.map((d) => <option key={d.id} value={d.id}>{d.name} (₹{d.consultation_fee})</option>)}
              </select>
              <input type="date" required value={bookForm.appointment_date} onChange={(e) => setBookForm({ ...bookForm, appointment_date: e.target.value })} className="w-full px-3 py-2 border rounded-lg border-slate-300" />
              <select required value={bookForm.slot_start} onChange={(e) => setBookForm({ ...bookForm, slot_start: e.target.value })} className="w-full px-3 py-2 border rounded-lg border-slate-300">
                {availableSlots.length === 0 && <option value="">No slots available</option>}
                {availableSlots.map((s) => <option key={s.slot_start} value={s.slot_start}>{s.slot_start} – {s.slot_end} ({s.session})</option>)}
              </select>
              <select value={bookForm.visit_type} onChange={(e) => setBookForm({ ...bookForm, visit_type: e.target.value })} className="w-full px-3 py-2 border rounded-lg border-slate-300">
                <option value="consultation">Consultation</option>
                <option value="follow_up">Follow-up</option>
              </select>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setShowBookModal(false)} className="px-4 py-2 text-sm bg-slate-100 rounded-lg">Cancel</button>
              <button type="submit" disabled={!bookForm.slot_start} className="px-4 py-2 text-sm bg-teal-600 text-white rounded-lg font-medium disabled:opacity-50">Confirm Booking</button>
            </div>
          </form>
        </div>
      )}
    </div>
  )
}
