import React, { useEffect, useState } from 'react'
import { Building2, Plus, Save, Trash2, Upload } from 'lucide-react'
import { apiFetch, resolveAssetUrl } from '../api'

const DAYS = [
  { key: 'mon', label: 'Monday' },
  { key: 'tue', label: 'Tuesday' },
  { key: 'wed', label: 'Wednesday' },
  { key: 'thu', label: 'Thursday' },
  { key: 'fri', label: 'Friday' },
  { key: 'sat', label: 'Saturday' },
  { key: 'sun', label: 'Sunday' },
]

export default function HospitalInfoPage() {
  const [hospital, setHospital] = useState(null)
  const [newFacility, setNewFacility] = useState('')
  const [newHoliday, setNewHoliday] = useState({ date: '', name: '' })
  const [msg, setMsg] = useState('')
  const [error, setError] = useState('')
  const [logoFailed, setLogoFailed] = useState(false)

  const load = async () => {
    setError('')
    try {
      const data = await apiFetch('/api/hospital')
      setHospital(data)
      setLogoFailed(false)
    } catch (err) {
      setError(err.message || 'Failed to load hospital details.')
    }
  }

  useEffect(() => { load() }, [])

  const save = async (e) => {
    e.preventDefault()
    setMsg('')
    setError('')
    try {
      const updated = await apiFetch('/api/hospital', {
        method: 'PUT',
        body: JSON.stringify({
          name: hospital.name,
          address: hospital.address,
          contact_phone: hospital.contact_phone,
          contact_email: hospital.contact_email,
          website: hospital.website,
          facilities: hospital.facilities,
          timings: hospital.timings,
          emergency_contact: hospital.emergency_contact,
          holidays: hospital.holidays,
          policies_summary: hospital.policies_summary,
        }),
      })
      setHospital(updated)
      setMsg('Hospital information saved successfully.')
    } catch (err) {
      setError(err.message)
    }
  }

  const uploadLogo = async (e) => {
    const file = e.target.files?.[0]
    if (!file) return
    setMsg('')
    setError('')
    try {
      const fd = new FormData()
      fd.append('file', file)
      const res = await apiFetch('/api/hospital/logo', { method: 'POST', body: fd })
      setHospital({ ...hospital, logo_url: res.logo_url })
      setLogoFailed(false)
      setMsg('Logo uploaded and saved to database.')
    } catch (err) {
      setError(err.message)
    } finally {
      e.target.value = ''
    }
  }

  const addHoliday = () => {
    const name = newHoliday.name.trim()
    if (!newHoliday.date || !name) return
    const existing = hospital.holidays || []
    if (existing.some((h) => h.date === newHoliday.date)) {
      setError(`A holiday on ${newHoliday.date} already exists.`)
      return
    }
    setError('')
    setHospital({ ...hospital, holidays: [...existing, { date: newHoliday.date, name }] })
    setNewHoliday({ date: '', name: '' })
  }

  if (!hospital) {
    return (
      <div className={`p-6 rounded-xl ${error ? 'bg-rose-50 border border-rose-200 text-rose-700' : 'text-slate-500'}`}>
        {error || 'Loading hospital details...'}
      </div>
    )
  }

  return (
    <form onSubmit={save} className="space-y-6 max-w-5xl">
      <div className="flex flex-wrap items-center justify-between gap-4 bg-white p-5 rounded-xl border border-slate-200 shadow-sm">
        <div className="flex items-center gap-3">
          <div className="w-12 h-12 rounded-xl bg-white border border-teal-200 flex items-center justify-center overflow-hidden shrink-0">
            <img
              src={hospital.logo_url && !logoFailed ? resolveAssetUrl(hospital.logo_url) : '/hospital-logo.jpg'}
              alt="Hospital Logo"
              onError={() => setLogoFailed(true)}
              className="w-full h-full object-cover"
            />
          </div>
          <div>
            <h2 className="text-lg font-semibold text-slate-900">Hospital Information Management</h2>
            <p className="text-xs text-slate-500">Configure hospital profile, timings, facilities, holidays & policies without code</p>
          </div>
        </div>
        <div className="flex items-center gap-3">
          <label className="cursor-pointer inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium bg-slate-100 hover:bg-slate-200 rounded-lg text-slate-700">
            <Upload className="w-3.5 h-3.5" /> Upload Logo
            <input type="file" accept="image/*" onChange={uploadLogo} className="hidden" />
          </label>
          <button type="submit" className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-medium bg-teal-600 hover:bg-teal-700 text-white rounded-lg">
            <Save className="w-4 h-4" /> Save Changes
          </button>
        </div>
      </div>

      {error && <div className="p-3 bg-rose-50 border border-rose-200 text-rose-700 text-sm rounded-xl">{error}</div>}
      {msg && <div className="p-3 bg-emerald-50 border border-emerald-200 text-emerald-800 text-sm rounded-xl">{msg}</div>}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6 bg-white p-5 rounded-xl border border-slate-200 shadow-sm">
        <div>
          <label className="block text-xs font-medium text-slate-600 mb-1">Hospital Name</label>
          <input value={hospital.name} onChange={(e) => setHospital({ ...hospital, name: e.target.value })} className="w-full px-3 py-2 border rounded-lg text-sm border-slate-300" />
        </div>
        <div>
          <label className="block text-xs font-medium text-slate-600 mb-1">Emergency Contact</label>
          <input value={hospital.emergency_contact} onChange={(e) => setHospital({ ...hospital, emergency_contact: e.target.value })} className="w-full px-3 py-2 border rounded-lg text-sm border-slate-300" />
        </div>
        <div>
          <label className="block text-xs font-medium text-slate-600 mb-1">Contact Phone</label>
          <input value={hospital.contact_phone} onChange={(e) => setHospital({ ...hospital, contact_phone: e.target.value })} className="w-full px-3 py-2 border rounded-lg text-sm border-slate-300" />
        </div>
        <div>
          <label className="block text-xs font-medium text-slate-600 mb-1">Contact Email</label>
          <input value={hospital.contact_email} onChange={(e) => setHospital({ ...hospital, contact_email: e.target.value })} className="w-full px-3 py-2 border rounded-lg text-sm border-slate-300" />
        </div>
        <div className="md:col-span-2">
          <label className="block text-xs font-medium text-slate-600 mb-1">Website</label>
          <input value={hospital.website || ''} onChange={(e) => setHospital({ ...hospital, website: e.target.value })} placeholder="https://..." className="w-full px-3 py-2 border rounded-lg text-sm border-slate-300" />
        </div>
        <div className="md:col-span-2">
          <label className="block text-xs font-medium text-slate-600 mb-1">Address</label>
          <textarea rows={2} value={hospital.address} onChange={(e) => setHospital({ ...hospital, address: e.target.value })} className="w-full px-3 py-2 border rounded-lg text-sm border-slate-300" />
        </div>
        <div className="md:col-span-2">
          <label className="block text-xs font-medium text-slate-600 mb-1">Hospital Policies Summary</label>
          <textarea rows={3} value={hospital.policies_summary} onChange={(e) => setHospital({ ...hospital, policies_summary: e.target.value })} className="w-full px-3 py-2 border rounded-lg text-sm border-slate-300" />
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm space-y-3">
          <h3 className="text-sm font-semibold text-slate-800">Hospital Timings (Mon–Sun)</h3>
          {DAYS.map((d) => (
            <div key={d.key} className="flex items-center justify-between gap-3">
              <span className="text-sm text-slate-600 w-24">{d.label}</span>
              <input
                value={hospital.timings?.[d.key] || ''}
                onChange={(e) => setHospital({ ...hospital, timings: { ...hospital.timings, [d.key]: e.target.value } })}
                placeholder="08:00-20:00 or Closed"
                className="flex-1 px-3 py-1.5 border rounded-lg text-sm border-slate-300"
              />
            </div>
          ))}
        </div>

        <div className="space-y-6">
          <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm space-y-3">
            <h3 className="text-sm font-semibold text-slate-800">Facilities</h3>
            <div className="flex gap-2">
              <input value={newFacility} onChange={(e) => setNewFacility(e.target.value)} placeholder="Add facility..." className="flex-1 px-3 py-1.5 border rounded-lg text-sm border-slate-300" />
              <button
                type="button"
                onClick={() => {
                  const val = newFacility.trim()
                  if (!val) return
                  setHospital({ ...hospital, facilities: [...(hospital.facilities || []), val] })
                  setNewFacility('')
                }}
                className="px-3 py-1.5 bg-teal-600 hover:bg-teal-700 text-white rounded-lg text-sm"
              >
                <Plus className="w-4 h-4" />
              </button>
            </div>
            <div className="flex flex-wrap gap-2">
              {(hospital.facilities || []).map((fac, idx) => (
                <span key={idx} className="inline-flex items-center gap-1.5 px-2.5 py-1 bg-slate-100 text-slate-700 rounded-full text-xs">
                  {fac}
                  <button type="button" onClick={() => setHospital({ ...hospital, facilities: hospital.facilities.filter((_, i) => i !== idx) })} className="text-slate-400 hover:text-rose-600">×</button>
                </span>
              ))}
            </div>
          </div>

          <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm space-y-3">
            <h3 className="text-sm font-semibold text-slate-800">Hospital Holidays</h3>
            <div className="flex flex-wrap gap-2">
              <input type="date" value={newHoliday.date} onChange={(e) => setNewHoliday({ ...newHoliday, date: e.target.value })} className="px-2.5 py-1.5 border rounded-lg text-sm border-slate-300" />
              <input value={newHoliday.name} onChange={(e) => setNewHoliday({ ...newHoliday, name: e.target.value })} placeholder="Holiday name" className="flex-1 px-2.5 py-1.5 border rounded-lg text-sm border-slate-300" />
              <button
                type="button"
                onClick={addHoliday}
                className="px-3 py-1.5 bg-teal-600 hover:bg-teal-700 text-white rounded-lg text-sm"
              >
                <Plus className="w-4 h-4" />
              </button>
            </div>
            <div className="space-y-1.5">
              {(hospital.holidays || []).map((h, idx) => (
                <div key={idx} className="flex items-center justify-between text-sm bg-slate-50 px-3 py-1.5 rounded-lg">
                  <span><span className="font-mono text-xs text-slate-500 mr-2">{h.date}</span>{h.name}</span>
                  <button type="button" onClick={() => setHospital({ ...hospital, holidays: hospital.holidays.filter((_, i) => i !== idx) })} className="text-slate-400 hover:text-rose-600">
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </form>
  )
}
