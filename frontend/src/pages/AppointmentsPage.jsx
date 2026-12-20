import React, { useEffect, useState } from 'react'
import { AlertTriangle, CalendarClock, Check, Plus, RefreshCw, X } from 'lucide-react'
import { apiFetch } from '../api'
import { getISTDateString, getStatusBadgeClass } from '../utils/date'

const ACTIVE_RESCHEDULE_STATUSES = new Set(['Pending', 'Confirmed', 'Cancellation requested'])

export default function AppointmentsPage({ refreshSignal, initialFlaggedOnly = false }) {
  const [appointments, setAppointments] = useState([])
  const [cancellations, setCancellations] = useState([])
  const [doctors, setDoctors] = useState([])
  const [statusFilter, setStatusFilter] = useState('')
  const [sourceFilter, setSourceFilter] = useState('')
  const [flaggedOnly, setFlaggedOnly] = useState(initialFlaggedOnly)
  const [showBookModal, setShowBookModal] = useState(false)
  const [bookForm, setBookForm] = useState({
    patient_name: '',
    patient_phone: '',
    doctor_id: '',
    appointment_date: getISTDateString(1),
    slot_start: '',
    visit_type: 'consultation',
    notes: '',
  })
  const [availableSlots, setAvailableSlots] = useState([])
  const [loadingSlots, setLoadingSlots] = useState(false)

  const [rescheduleTarget, setRescheduleTarget] = useState(null)
  const [rescheduleForm, setRescheduleForm] = useState({
    new_doctor_id: '',
    new_date: getISTDateString(1),
    new_slot_start: '',
    reason: '',
  })
  const [rescheduleSlots, setRescheduleSlots] = useState([])
  const [loadingRescheduleSlots, setLoadingRescheduleSlots] = useState(false)

  const [pageError, setPageError] = useState('')
  const [pageNotice, setPageNotice] = useState('')
  const [modalError, setModalError] = useState('')
  const [remarksMap, setRemarksMap] = useState({})
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    setFlaggedOnly(initialFlaggedOnly)
  }, [initialFlaggedOnly])

  const load = async () => {
    setLoading(true)
    setPageError('')
    try {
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
    } catch (err) {
      setPageError(err.message || 'Failed to load appointments.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load() }, [statusFilter, sourceFilter, flaggedOnly, refreshSignal])

  useEffect(() => {
    if (!showBookModal || !bookForm.doctor_id || !bookForm.appointment_date) return
    let active = true
    setLoadingSlots(true)
    setBookForm((f) => ({ ...f, slot_start: '' }))
    apiFetch(`/api/doctors/${bookForm.doctor_id}/slots?target_date=${bookForm.appointment_date}`)
      .then((res) => {
        if (!active) return
        const open = (res.slots || []).filter((s) => s.available)
        setAvailableSlots(open)
        setBookForm((f) => ({ ...f, slot_start: open.length > 0 ? open[0].slot_start : '' }))
      })
      .catch(() => {
        if (!active) return
        setAvailableSlots([])
      })
      .finally(() => {
        if (active) setLoadingSlots(false)
      })
    return () => { active = false }
  }, [showBookModal, bookForm.doctor_id, bookForm.appointment_date])

  useEffect(() => {
    if (!rescheduleTarget || !rescheduleForm.new_doctor_id || !rescheduleForm.new_date) return
    let active = true
    setLoadingRescheduleSlots(true)
    setRescheduleForm((f) => ({ ...f, new_slot_start: '' }))
    apiFetch(`/api/doctors/${rescheduleForm.new_doctor_id}/slots?target_date=${rescheduleForm.new_date}`)
      .then((res) => {
        if (!active) return
        const open = (res.slots || []).filter((s) => s.available)
        setRescheduleSlots(open)
        setRescheduleForm((f) => ({ ...f, new_slot_start: open.length > 0 ? open[0].slot_start : '' }))
      })
      .catch(() => {
        if (!active) return
        setRescheduleSlots([])
      })
      .finally(() => {
        if (active) setLoadingRescheduleSlots(false)
      })
    return () => { active = false }
  }, [rescheduleTarget, rescheduleForm.new_doctor_id, rescheduleForm.new_date])

  const openBookModal = () => {
    setModalError('')
    setBookForm({
      patient_name: '',
      patient_phone: '',
      doctor_id: doctors[0] ? String(doctors[0].id) : '',
      appointment_date: getISTDateString(1),
      slot_start: '',
      visit_type: 'consultation',
      notes: '',
    })
    setShowBookModal(true)
  }

  const submitManualBooking = async (e) => {
    e.preventDefault()
    setModalError('')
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
      setPageNotice('Manual appointment booked successfully.')
      load()
    } catch (err) {
      setModalError(err.message)
    }
  }

  const openRescheduleModal = (appt) => {
    setModalError('')
    setRescheduleTarget(appt)
    setRescheduleForm({
      new_doctor_id: String(appt.doctor_id),
      new_date: appt.appointment_date >= getISTDateString(0) ? appt.appointment_date : getISTDateString(1),
      new_slot_start: '',
      reason: appt.reschedule_reason || 'Rescheduled by hospital staff',
    })
  }

  const submitReschedule = async (e) => {
    e.preventDefault()
    if (!rescheduleTarget) return
    setModalError('')
    try {
      const res = await apiFetch(`/api/appointments/${rescheduleTarget.id}/reschedule`, {
        method: 'POST',
        body: JSON.stringify({
          new_doctor_id: Number(rescheduleForm.new_doctor_id),
          new_date: rescheduleForm.new_date,
          new_slot_start: rescheduleForm.new_slot_start,
          reason: rescheduleForm.reason,
        }),
      })
      setRescheduleTarget(null)
      setPageNotice(`Rescheduled to ${res.appointment_date} at ${res.slot_start} (Token ${res.token_number}).`)
      load()
    } catch (err) {
      setModalError(err.message)
    }
  }

  const changeStatus = async (id, status) => {
    setPageError('')
    setPageNotice('')
    try {
      await apiFetch(`/api/appointments/${id}/status`, { method: 'PATCH', body: JSON.stringify({ status }) })
      setPageNotice(`Appointment marked as ${status}.`)
      load()
    } catch (err) {
      setPageError(err.message)
    }
  }

  const directCancel = async (id) => {
    const reason = window.prompt('Enter cancellation reason for audit log:')
    if (!reason || !reason.trim()) return
    setPageError('')
    setPageNotice('')
    try {
      await apiFetch(`/api/appointments/${id}/direct-cancel`, { method: 'POST', body: JSON.stringify({ reason: reason.trim() }) })
      setPageNotice('Appointment cancelled by staff.')
      load()
    } catch (err) {
      setPageError(err.message)
    }
  }

  const reviewCancel = async (reqId, action) => {
    setPageError('')
    setPageNotice('')
    try {
      await apiFetch(`/api/cancellations/${reqId}/review`, {
        method: 'POST',
        body: JSON.stringify({ action, staff_remarks: remarksMap[reqId] || '' }),
      })
      setPageNotice(`Cancellation request ${action === 'approve' ? 'approved' : 'rejected'}.`)
      load()
    } catch (err) {
      setPageError(err.message)
    }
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
          <button type="button" onClick={load} className="p-2 bg-slate-100 rounded-lg hover:bg-slate-200" title="Refresh">
            <RefreshCw className={`w-4 h-4 text-slate-700 ${loading ? 'animate-spin' : ''}`} />
          </button>
          <button type="button" onClick={openBookModal} className="inline-flex items-center gap-1.5 px-4 py-2 bg-teal-600 hover:bg-teal-700 text-white rounded-lg text-sm font-medium">
            <Plus className="w-4 h-4" /> New Manual Booking
          </button>
        </div>
      </div>

      {pageError && <div className="p-3 bg-rose-50 border border-rose-200 text-rose-700 text-sm rounded-xl">{pageError}</div>}
      {pageNotice && <div className="p-3 bg-emerald-50 border border-emerald-200 text-emerald-800 text-sm rounded-xl">{pageNotice}</div>}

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
                <div className="flex flex-wrap items-center gap-2">
                  <input
                    placeholder="Staff remarks..."
                    value={remarksMap[c.id] || ''}
                    onChange={(e) => setRemarksMap({ ...remarksMap, [c.id]: e.target.value })}
                    className="px-2.5 py-1 text-xs border rounded-lg border-slate-300"
                  />
                  <button type="button" onClick={() => reviewCancel(c.id, 'approve')} className="inline-flex items-center gap-1 px-2.5 py-1 bg-emerald-600 hover:bg-emerald-700 text-white text-xs rounded-lg">
                    <Check className="w-3.5 h-3.5" /> Approve
                  </button>
                  <button type="button" onClick={() => reviewCancel(c.id, 'reject')} className="inline-flex items-center gap-1 px-2.5 py-1 bg-rose-600 hover:bg-rose-700 text-white text-xs rounded-lg">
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
                  <div className="flex items-center gap-1">
                    <span>{a.token_number}</span>
                    {a.needs_reschedule_attention && (
                      <span title={a.reschedule_reason} className="inline-flex items-center text-amber-600">
                        <AlertTriangle className="w-3.5 h-3.5" />
                      </span>
                    )}
                  </div>
                  {a.needs_reschedule_attention && a.reschedule_reason && (
                    <div className="text-[10px] font-sans font-normal text-amber-700 mt-0.5 max-w-[160px]">{a.reschedule_reason}</div>
                  )}
                </td>
                <td className="px-4 py-3">
                  <div className="font-medium text-slate-900">{a.patient_name}</div>
                  <div className="text-xs text-slate-500">
                    {[a.patient_age ? `${a.patient_age}y` : '', a.patient_gender || '', a.patient_city || ''].filter(Boolean).join(' · ') || '—'}
                  </div>
                  <div className="text-[11px] text-slate-400">
                    {a.telegram_id ? `TG: ***${String(a.telegram_id).slice(-4)}` : `***${a.patient_phone_last4}`}
                  </div>
                </td>
                <td className="px-4 py-3">
                  <div className="text-slate-900">{a.doctor_name}</div>
                  <div className="text-xs text-slate-500">{a.department_name}</div>
                </td>
                <td className="px-4 py-3">
                  <div className="text-slate-900">{a.appointment_date}</div>
                  <span className="text-xs text-slate-500">{a.slot_start} – {a.slot_end}</span>
                </td>
                <td className="px-4 py-3">₹{a.fee_amount} <span className="text-xs text-emerald-700">(₹{a.paid_amount} paid)</span></td>
                <td className="px-4 py-3 capitalize">{a.booking_source}</td>
                <td className="px-4 py-3">
                  <span className={`px-2 py-0.5 text-xs font-medium rounded-full whitespace-nowrap ${getStatusBadgeClass(a.status)}`}>{a.status}</span>
                </td>
                <td className="px-4 py-3">
                  <div className="flex flex-wrap gap-1">
                    {ACTIVE_RESCHEDULE_STATUSES.has(a.status) && (
                      <>
                        <button type="button" onClick={() => changeStatus(a.id, 'Completed')} className="px-2 py-1 text-xs bg-emerald-50 text-emerald-700 rounded hover:bg-emerald-100">Complete</button>
                        <button type="button" onClick={() => openRescheduleModal(a)} className="inline-flex items-center gap-1 px-2 py-1 text-xs bg-sky-50 text-sky-700 rounded hover:bg-sky-100">
                          <CalendarClock className="w-3 h-3" /> Reschedule
                        </button>
                        <button type="button" onClick={() => changeStatus(a.id, 'No-show')} className="px-2 py-1 text-xs bg-amber-50 text-amber-700 rounded hover:bg-amber-100">No-show</button>
                        <button type="button" onClick={() => directCancel(a.id)} className="px-2 py-1 text-xs bg-rose-50 text-rose-700 rounded hover:bg-rose-100">Cancel</button>
                      </>
                    )}
                  </div>
                </td>
              </tr>
            ))}
            {appointments.length === 0 && (
              <tr>
                <td colSpan={8} className="px-4 py-8 text-center text-slate-400">No appointments match the selected filters.</td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {showBookModal && (
        <div className="fixed inset-0 bg-slate-900/60 flex items-center justify-center p-4 z-50">
          <form onSubmit={submitManualBooking} className="bg-white rounded-2xl border border-slate-200 max-w-md w-full p-6 space-y-4 shadow-2xl max-h-[90vh] overflow-y-auto">
            <h3 className="text-lg font-semibold text-slate-900">Manual Appointment Booking</h3>
            {modalError && <div className="p-2.5 bg-rose-50 text-rose-700 text-xs rounded-lg border border-rose-200">{modalError}</div>}
            <div className="space-y-3 text-sm">
              <input required placeholder="Patient Full Name" value={bookForm.patient_name} onChange={(e) => setBookForm({ ...bookForm, patient_name: e.target.value })} className="w-full px-3 py-2 border rounded-lg border-slate-300" />
              <input required placeholder="Patient Phone" value={bookForm.patient_phone} onChange={(e) => setBookForm({ ...bookForm, patient_phone: e.target.value })} className="w-full px-3 py-2 border rounded-lg border-slate-300" />
              <select value={bookForm.doctor_id} onChange={(e) => setBookForm({ ...bookForm, doctor_id: e.target.value })} className="w-full px-3 py-2 border rounded-lg border-slate-300">
                {doctors.map((d) => <option key={d.id} value={d.id}>{d.name} (₹{d.consultation_fee})</option>)}
              </select>
              <input type="date" required value={bookForm.appointment_date} onChange={(e) => setBookForm({ ...bookForm, appointment_date: e.target.value })} className="w-full px-3 py-2 border rounded-lg border-slate-300" />
              <select required value={bookForm.slot_start} onChange={(e) => setBookForm({ ...bookForm, slot_start: e.target.value })} className="w-full px-3 py-2 border rounded-lg border-slate-300">
                {loadingSlots && <option value="">Loading slots...</option>}
                {!loadingSlots && availableSlots.length === 0 && <option value="">No slots available</option>}
                {!loadingSlots && availableSlots.map((s) => <option key={s.slot_start} value={s.slot_start}>{s.slot_start} – {s.slot_end} ({s.session})</option>)}
              </select>
              <select value={bookForm.visit_type} onChange={(e) => setBookForm({ ...bookForm, visit_type: e.target.value })} className="w-full px-3 py-2 border rounded-lg border-slate-300">
                <option value="consultation">Consultation</option>
                <option value="follow_up">Follow-up</option>
              </select>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setShowBookModal(false)} className="px-4 py-2 text-sm bg-slate-100 hover:bg-slate-200 text-slate-700 rounded-lg">Cancel</button>
              <button type="submit" disabled={!bookForm.slot_start || loadingSlots} className="px-4 py-2 text-sm bg-teal-600 hover:bg-teal-700 text-white rounded-lg font-medium disabled:opacity-50">Confirm Booking</button>
            </div>
          </form>
        </div>
      )}

      {rescheduleTarget && (
        <div className="fixed inset-0 bg-slate-900/60 flex items-center justify-center p-4 z-50">
          <form onSubmit={submitReschedule} className="bg-white rounded-2xl border border-slate-200 max-w-md w-full p-6 space-y-4 shadow-2xl max-h-[90vh] overflow-y-auto">
            <div>
              <h3 className="text-lg font-semibold text-slate-900">Reschedule Appointment</h3>
              <p className="text-xs text-slate-500 mt-0.5">
                {rescheduleTarget.token_number} · {rescheduleTarget.patient_name} (currently {rescheduleTarget.appointment_date} {rescheduleTarget.slot_start})
              </p>
            </div>
            {modalError && <div className="p-2.5 bg-rose-50 text-rose-700 text-xs rounded-lg border border-rose-200">{modalError}</div>}
            <div className="space-y-3 text-sm">
              <select value={rescheduleForm.new_doctor_id} onChange={(e) => setRescheduleForm({ ...rescheduleForm, new_doctor_id: e.target.value })} className="w-full px-3 py-2 border rounded-lg border-slate-300">
                {doctors.map((d) => <option key={d.id} value={d.id}>{d.name} ({d.specialization})</option>)}
              </select>
              <input type="date" required value={rescheduleForm.new_date} onChange={(e) => setRescheduleForm({ ...rescheduleForm, new_date: e.target.value })} className="w-full px-3 py-2 border rounded-lg border-slate-300" />
              <select required value={rescheduleForm.new_slot_start} onChange={(e) => setRescheduleForm({ ...rescheduleForm, new_slot_start: e.target.value })} className="w-full px-3 py-2 border rounded-lg border-slate-300">
                {loadingRescheduleSlots && <option value="">Loading slots...</option>}
                {!loadingRescheduleSlots && rescheduleSlots.length === 0 && <option value="">No slots available</option>}
                {!loadingRescheduleSlots && rescheduleSlots.map((s) => <option key={s.slot_start} value={s.slot_start}>{s.slot_start} – {s.slot_end} ({s.session})</option>)}
              </select>
              <input placeholder="Reason for reschedule" value={rescheduleForm.reason} onChange={(e) => setRescheduleForm({ ...rescheduleForm, reason: e.target.value })} className="w-full px-3 py-2 border rounded-lg border-slate-300" />
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setRescheduleTarget(null)} className="px-4 py-2 text-sm bg-slate-100 hover:bg-slate-200 text-slate-700 rounded-lg">Cancel</button>
              <button type="submit" disabled={!rescheduleForm.new_slot_start || loadingRescheduleSlots} className="px-4 py-2 text-sm bg-teal-600 hover:bg-teal-700 text-white rounded-lg font-medium disabled:opacity-50">Confirm Reschedule</button>
            </div>
          </form>
        </div>
      )}
    </div>
  )
}
