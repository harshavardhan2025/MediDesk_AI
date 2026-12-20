import React, { useEffect, useState } from 'react'
import { Save, Trash2 } from 'lucide-react'
import { apiFetch } from '../api'
import { getISTDateString } from '../utils/date'

const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']

export default function SchedulesPage({ refreshSignal }) {
  const [doctors, setDoctors] = useState([])
  const [selectedDocId, setSelectedDocId] = useState('')
  const [schedules, setSchedules] = useState([])
  const [leaves, setLeaves] = useState([])
  const [overrides, setOverrides] = useState([])
  const [previewDate, setPreviewDate] = useState(getISTDateString(1))
  const [slotsData, setSlotsData] = useState(null)
  const [leaveForm, setLeaveForm] = useState({ leave_date: '', reason: 'Personal Leave', is_full_day: true })
  const [ovForm, setOvForm] = useState({
    override_date: '',
    morning_start: '09:00',
    morning_end: '13:00',
    evening_start: '',
    evening_end: '',
    is_closed: false,
    is_extra_availability: true,
    reason: 'Special extra clinic',
  })
  const [msg, setMsg] = useState('')
  const [error, setError] = useState('')

  const loadDoctors = async () => {
    try {
      const docs = await apiFetch('/api/doctors')
      setDoctors(docs)
      if (docs.length > 0 && !selectedDocId) setSelectedDocId(String(docs[0].id))
    } catch (err) {
      setError(err.message || 'Failed to load doctors.')
    }
  }

  useEffect(() => { loadDoctors() }, [])

  // Load weekly schedule matrix only when selected doctor or saved doctors change
  useEffect(() => {
    if (!selectedDocId || doctors.length === 0) return
    const doc = doctors.find((d) => String(d.id) === String(selectedDocId))
    if (doc) {
      const byDay = {}
      ;(doc.schedules || []).forEach((s) => { byDay[s.day_of_week] = s })
      setSchedules(
        WEEKDAYS.map((_, idx) => byDay[idx] || {
          day_of_week: idx,
          morning_start: '',
          morning_end: '',
          evening_start: '',
          evening_end: '',
          break_start: '',
          break_end: '',
          is_closed: idx === 6,
        })
      )
    }
  }, [selectedDocId, doctors])

  const loadLeavesAndOverrides = async (docId) => {
    if (!docId) return
    try {
      const [lv, ov] = await Promise.all([
        apiFetch(`/api/doctors/${docId}/leaves`),
        apiFetch(`/api/doctors/${docId}/overrides`),
      ])
      setLeaves(lv)
      setOverrides(ov)
    } catch (err) {
      setError(err.message || 'Failed to load leaves/overrides.')
    }
  }

  const loadSlotPreview = async (docId, targetDate) => {
    if (!docId || !targetDate) return
    try {
      const sl = await apiFetch(`/api/doctors/${docId}/slots?target_date=${targetDate}`)
      setSlotsData(sl)
    } catch (err) {
      setError(err.message || 'Failed to load slot preview.')
    }
  }

  useEffect(() => {
    if (selectedDocId) loadLeavesAndOverrides(selectedDocId)
  }, [selectedDocId, refreshSignal])

  useEffect(() => {
    if (selectedDocId && previewDate) loadSlotPreview(selectedDocId, previewDate)
  }, [selectedDocId, previewDate, refreshSignal])

  const updateDay = (idx, field, val) => {
    setSchedules((prev) => prev.map((s, i) => (i === idx ? { ...s, [field]: val } : s)))
  }

  const saveWeeklySchedule = async () => {
    setMsg('')
    setError('')
    for (const s of schedules) {
      if (s.is_closed) continue
      const label = WEEKDAYS[s.day_of_week]
      if (s.morning_start && s.morning_end && s.morning_start >= s.morning_end) {
        setError(`${label}: Morning start must be before end time.`)
        return
      }
      if (s.evening_start && s.evening_end && s.evening_start >= s.evening_end) {
        setError(`${label}: Evening start must be before end time.`)
        return
      }
      if (s.break_start && s.break_end && s.break_start >= s.break_end) {
        setError(`${label}: Break start must be before end time.`)
        return
      }
    }
    const payload = schedules.map((s) => ({
      day_of_week: s.day_of_week,
      morning_start: s.is_closed || !s.morning_start ? null : s.morning_start,
      morning_end: s.is_closed || !s.morning_end ? null : s.morning_end,
      evening_start: s.is_closed || !s.evening_start ? null : s.evening_start,
      evening_end: s.is_closed || !s.evening_end ? null : s.evening_end,
      break_start: s.is_closed || !s.break_start ? null : s.break_start,
      break_end: s.is_closed || !s.break_end ? null : s.break_end,
      is_closed: Boolean(s.is_closed),
    }))
    try {
      const res = await apiFetch(`/api/doctors/${selectedDocId}/schedules`, { method: 'PUT', body: JSON.stringify(payload) })
      setMsg(`Weekly schedule saved.${res.flagged_appointments ? ` (${res.flagged_appointments} future appointments flagged for review)` : ''}`)
      const docs = await apiFetch('/api/doctors')
      setDoctors(docs)
      loadSlotPreview(selectedDocId, previewDate)
    } catch (err) {
      setError(err.message)
    }
  }

  const selectedDoc = doctors.find((d) => String(d.id) === String(selectedDocId))

  const addLeave = async (e) => {
    e.preventDefault()
    if (!leaveForm.leave_date) return
    setMsg('')
    setError('')
    try {
      const res = await apiFetch(`/api/doctors/${selectedDocId}/leaves`, { method: 'POST', body: JSON.stringify(leaveForm) })
      setMsg(`Leave added for ${selectedDoc?.name || 'doctor'}.${res.flagged_appointments ? ` ${res.flagged_appointments} appointment(s) flagged for reschedule!` : ''}`)
      setLeaveForm({ leave_date: '', reason: 'Personal Leave', is_full_day: true })
      await Promise.all([loadLeavesAndOverrides(selectedDocId), loadSlotPreview(selectedDocId, previewDate)])
    } catch (err) {
      setError(err.message)
    }
  }

  const deleteLeave = async (id) => {
    setError('')
    setMsg('')
    try {
      await apiFetch(`/api/doctors/${selectedDocId}/leaves/${id}`, { method: 'DELETE' })
      setMsg('Leave removed.')
      await Promise.all([loadLeavesAndOverrides(selectedDocId), loadSlotPreview(selectedDocId, previewDate)])
    } catch (err) {
      setError(err.message)
    }
  }

  const addOverride = async (e) => {
    e.preventDefault()
    if (!ovForm.override_date) return
    setMsg('')
    setError('')
    const payload = {
      ...ovForm,
      morning_start: ovForm.is_closed || !ovForm.morning_start ? null : ovForm.morning_start,
      morning_end: ovForm.is_closed || !ovForm.morning_end ? null : ovForm.morning_end,
      evening_start: ovForm.is_closed || !ovForm.evening_start ? null : ovForm.evening_start,
      evening_end: ovForm.is_closed || !ovForm.evening_end ? null : ovForm.evening_end,
    }
    try {
      const res = await apiFetch(`/api/doctors/${selectedDocId}/overrides`, { method: 'POST', body: JSON.stringify(payload) })
      setMsg(`Schedule override saved.${res.flagged_appointments ? ` ${res.flagged_appointments} appointment(s) flagged!` : ''}`)
      setOvForm({ ...ovForm, override_date: '' })
      await Promise.all([loadLeavesAndOverrides(selectedDocId), loadSlotPreview(selectedDocId, previewDate)])
    } catch (err) {
      setError(err.message)
    }
  }

  const deleteOverride = async (id) => {
    setError('')
    setMsg('')
    try {
      await apiFetch(`/api/doctors/${selectedDocId}/overrides/${id}`, { method: 'DELETE' })
      setMsg('Schedule override removed.')
      await Promise.all([loadLeavesAndOverrides(selectedDocId), loadSlotPreview(selectedDocId, previewDate)])
    } catch (err) {
      setError(err.message)
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4 bg-white p-4 rounded-xl border border-slate-200 shadow-sm">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">Dynamic Doctor Scheduling</h2>
          <p className="text-xs text-slate-500">Configure weekday morning/evening sessions, breaks, leaves, and one-time overrides</p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <select value={selectedDocId} onChange={(e) => setSelectedDocId(e.target.value)} className="px-3 py-2 border rounded-lg text-sm border-slate-300 font-medium">
            {doctors.map((d) => <option key={d.id} value={d.id}>{d.name} ({d.specialization})</option>)}
          </select>
          <button type="button" onClick={saveWeeklySchedule} disabled={!selectedDocId} className="inline-flex items-center gap-1.5 px-4 py-2 bg-teal-600 hover:bg-teal-700 text-white rounded-lg text-sm font-medium disabled:opacity-50">
            <Save className="w-4 h-4" /> Save Weekly Schedule
          </button>
        </div>
      </div>

      {error && <div className="p-3 bg-rose-50 border border-rose-200 text-rose-700 text-sm rounded-xl">{error}</div>}
      {msg && <div className="p-3 bg-teal-50 border border-teal-200 text-teal-900 text-sm rounded-xl">{msg}</div>}

      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-x-auto">
        <table className="w-full text-sm text-left">
          <thead className="bg-slate-50 text-xs uppercase text-slate-500">
            <tr>
              <th className="px-4 py-3">Day</th>
              <th className="px-4 py-3">Closed</th>
              <th className="px-4 py-3">Morning Session</th>
              <th className="px-4 py-3">Evening Session</th>
              <th className="px-4 py-3">Break Time</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {schedules.map((s, idx) => (
              <tr key={idx}>
                <td className="px-4 py-3 font-medium text-slate-800">{WEEKDAYS[idx]}</td>
                <td className="px-4 py-3">
                  <input type="checkbox" checked={s.is_closed} onChange={(e) => updateDay(idx, 'is_closed', e.target.checked)} className="w-4 h-4 accent-teal-600" />
                </td>
                <td className="px-4 py-3">
                  <div className="flex items-center gap-1.5">
                    <input type="time" disabled={s.is_closed} value={s.morning_start || ''} onChange={(e) => updateDay(idx, 'morning_start', e.target.value)} className="px-2 py-1 border rounded text-xs disabled:opacity-40" />
                    <span>–</span>
                    <input type="time" disabled={s.is_closed} value={s.morning_end || ''} onChange={(e) => updateDay(idx, 'morning_end', e.target.value)} className="px-2 py-1 border rounded text-xs disabled:opacity-40" />
                  </div>
                </td>
                <td className="px-4 py-3">
                  <div className="flex items-center gap-1.5">
                    <input type="time" disabled={s.is_closed} value={s.evening_start || ''} onChange={(e) => updateDay(idx, 'evening_start', e.target.value)} className="px-2 py-1 border rounded text-xs disabled:opacity-40" />
                    <span>–</span>
                    <input type="time" disabled={s.is_closed} value={s.evening_end || ''} onChange={(e) => updateDay(idx, 'evening_end', e.target.value)} className="px-2 py-1 border rounded text-xs disabled:opacity-40" />
                  </div>
                </td>
                <td className="px-4 py-3">
                  <div className="flex items-center gap-1.5">
                    <input type="time" disabled={s.is_closed} value={s.break_start || ''} onChange={(e) => updateDay(idx, 'break_start', e.target.value)} className="px-2 py-1 border rounded text-xs disabled:opacity-40" />
                    <span>–</span>
                    <input type="time" disabled={s.is_closed} value={s.break_end || ''} onChange={(e) => updateDay(idx, 'break_end', e.target.value)} className="px-2 py-1 border rounded text-xs disabled:opacity-40" />
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm space-y-4">
          <h3 className="text-sm font-semibold text-slate-800">Doctor Leaves {selectedDoc ? `— ${selectedDoc.name}` : ''}</h3>
          <form onSubmit={addLeave} className="flex flex-wrap gap-2">
            <input type="date" required value={leaveForm.leave_date} onChange={(e) => setLeaveForm({ ...leaveForm, leave_date: e.target.value })} className="px-2.5 py-1.5 border rounded-lg text-sm border-slate-300" />
            <input value={leaveForm.reason} onChange={(e) => setLeaveForm({ ...leaveForm, reason: e.target.value })} placeholder="Reason" className="flex-1 px-2.5 py-1.5 border rounded-lg text-sm border-slate-300" />
            <button type="submit" className="px-3 py-1.5 bg-rose-600 hover:bg-rose-700 text-white rounded-lg text-sm font-medium">Add Leave</button>
          </form>
          <div className="space-y-2">
            {leaves.map((lv) => (
              <div key={lv.id} className="flex items-center justify-between bg-rose-50 border border-rose-200 px-3 py-2 rounded-lg text-sm">
                <span><strong className="font-mono text-xs mr-2">{lv.leave_date}</strong>{lv.reason}</span>
                <button type="button" onClick={() => deleteLeave(lv.id)} className="text-rose-600 hover:text-rose-800"><Trash2 className="w-4 h-4" /></button>
              </div>
            ))}
            {leaves.length === 0 && <p className="text-xs text-slate-400">No upcoming leaves scheduled.</p>}
          </div>
        </div>

        <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm space-y-4">
          <h3 className="text-sm font-semibold text-slate-800">Special Overrides / Extra Availability {selectedDoc ? `— ${selectedDoc.name}` : ''}</h3>
          <form onSubmit={addOverride} className="grid grid-cols-2 gap-2 text-sm">
            <input type="date" required value={ovForm.override_date} onChange={(e) => setOvForm({ ...ovForm, override_date: e.target.value })} className="px-2.5 py-1.5 border rounded-lg border-slate-300" />
            <input value={ovForm.reason} onChange={(e) => setOvForm({ ...ovForm, reason: e.target.value })} placeholder="Reason" className="px-2.5 py-1.5 border rounded-lg border-slate-300" />
            <div className="flex items-center gap-1">
              <span className="text-xs text-slate-500">AM:</span>
              <input type="time" disabled={ovForm.is_closed} value={ovForm.morning_start} onChange={(e) => setOvForm({ ...ovForm, morning_start: e.target.value })} className="px-2 py-1 border rounded text-xs disabled:opacity-40" />
              <input type="time" disabled={ovForm.is_closed} value={ovForm.morning_end} onChange={(e) => setOvForm({ ...ovForm, morning_end: e.target.value })} className="px-2 py-1 border rounded text-xs disabled:opacity-40" />
            </div>
            <div className="flex items-center gap-1">
              <span className="text-xs text-slate-500">PM:</span>
              <input type="time" disabled={ovForm.is_closed} value={ovForm.evening_start} onChange={(e) => setOvForm({ ...ovForm, evening_start: e.target.value })} className="px-2 py-1 border rounded text-xs disabled:opacity-40" />
              <input type="time" disabled={ovForm.is_closed} value={ovForm.evening_end} onChange={(e) => setOvForm({ ...ovForm, evening_end: e.target.value })} className="px-2 py-1 border rounded text-xs disabled:opacity-40" />
            </div>
            <label className="col-span-2 flex items-center gap-2 text-xs text-slate-700">
              <input type="checkbox" checked={ovForm.is_closed} onChange={(e) => setOvForm({ ...ovForm, is_closed: e.target.checked })} className="accent-indigo-600" />
              Mark Closed Instead
            </label>
            <button type="submit" className="col-span-2 py-1.5 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg text-sm font-medium">Save Override</button>
          </form>
          <div className="space-y-2">
            {overrides.map((ov) => (
              <div key={ov.id} className="flex items-center justify-between bg-indigo-50 border border-indigo-200 px-3 py-2 rounded-lg text-sm">
                <span>
                  <strong className="font-mono text-xs mr-2">{ov.override_date}</strong>
                  {ov.is_closed
                    ? 'CLOSED'
                    : [ov.morning_start && ov.morning_end ? `AM ${ov.morning_start}-${ov.morning_end}` : '', ov.evening_start && ov.evening_end ? `PM ${ov.evening_start}-${ov.evening_end}` : ''].filter(Boolean).join(', ') || 'Custom'}{' '}
                  · {ov.reason}
                </span>
                <button type="button" onClick={() => deleteOverride(ov.id)} className="text-indigo-600 hover:text-indigo-800"><Trash2 className="w-4 h-4" /></button>
              </div>
            ))}
            {overrides.length === 0 && <p className="text-xs text-slate-400">No schedule overrides configured.</p>}
          </div>
        </div>
      </div>

      <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm space-y-3">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-semibold text-slate-800">Live Slot Availability Preview</h3>
          <input type="date" value={previewDate} onChange={(e) => setPreviewDate(e.target.value)} className="px-2.5 py-1.5 border rounded-lg text-sm border-slate-300" />
        </div>
        {slotsData && (
          <div>
            {slotsData.reason && <p className="text-xs text-amber-700 mb-2">{slotsData.reason}</p>}
            <div className="flex flex-wrap gap-2">
              {(slotsData.slots || []).map((sl, idx) => (
                <span key={idx} title={sl.reason || 'Available'} className={`px-2.5 py-1 rounded-lg text-xs font-mono border ${sl.available ? 'bg-emerald-50 border-emerald-200 text-emerald-800' : 'bg-slate-100 border-slate-200 text-slate-400 line-through'}`}>
                  {sl.slot_start}
                </span>
              ))}
              {(slotsData.slots || []).length === 0 && !slotsData.reason && (
                <p className="text-xs text-slate-400">No slots configured for this date.</p>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
