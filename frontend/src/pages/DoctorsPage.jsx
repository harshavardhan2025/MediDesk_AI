import React, { useEffect, useState } from 'react'
import { Plus, Stethoscope, ToggleLeft, ToggleRight, Upload } from 'lucide-react'
import { apiFetch, resolveAssetUrl } from '../api'

export default function DoctorsPage({ refreshSignal }) {
  const [departments, setDepartments] = useState([])
  const [doctors, setDoctors] = useState([])
  const [deptForm, setDeptForm] = useState({ name: '', description: '', floor_location: '' })
  const [showDocModal, setShowDocModal] = useState(false)
  const [editingDoc, setEditingDoc] = useState(null)
  const [docForm, setDocForm] = useState({
    name: '',
    department_id: '',
    qualification: '',
    specialization: '',
    experience_years: 5,
    consultation_fee: 500,
    follow_up_fee: 250,
    appointment_duration_mins: 15,
    max_patients_per_day: 25,
    bio: '',
  })
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const [failedPhotos, setFailedPhotos] = useState({})

  const load = async () => {
    setError('')
    try {
      const [deps, docs] = await Promise.all([apiFetch('/api/hospital/departments'), apiFetch('/api/doctors')])
      setDepartments(deps)
      setDoctors(docs)
    } catch (err) {
      setError(err.message || 'Failed to load doctors and departments.')
    }
  }

  useEffect(() => { load() }, [refreshSignal])

  const addDepartment = async (e) => {
    e.preventDefault()
    if (!deptForm.name.trim()) return
    setError('')
    setNotice('')
    try {
      await apiFetch('/api/hospital/departments', { method: 'POST', body: JSON.stringify(deptForm) })
      setDeptForm({ name: '', description: '', floor_location: '' })
      setNotice(`Added department ${deptForm.name.trim()}.`)
      load()
    } catch (err) {
      setError(err.message)
    }
  }

  const toggleDept = async (d) => {
    setError('')
    setNotice('')
    try {
      await apiFetch(`/api/hospital/departments/${d.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ is_active: !d.is_active }),
      })
      load()
    } catch (err) {
      setError(err.message)
    }
  }

  const openNewDoctor = () => {
    setError('')
    setEditingDoc(null)
    setDocForm({
      name: '',
      department_id: departments[0]?.id || '',
      qualification: '',
      specialization: '',
      experience_years: 5,
      consultation_fee: 500,
      follow_up_fee: 250,
      appointment_duration_mins: 15,
      max_patients_per_day: 25,
      bio: '',
    })
    setShowDocModal(true)
  }

  const openEditDoctor = (doc) => {
    setError('')
    setEditingDoc(doc)
    setDocForm({
      name: doc.name,
      department_id: doc.department_id || '',
      qualification: doc.qualification,
      specialization: doc.specialization,
      experience_years: doc.experience_years,
      consultation_fee: doc.consultation_fee,
      follow_up_fee: doc.follow_up_fee,
      appointment_duration_mins: doc.appointment_duration_mins,
      max_patients_per_day: doc.max_patients_per_day,
      bio: doc.bio || '',
    })
    setShowDocModal(true)
  }

  const saveDoctor = async (e) => {
    e.preventDefault()
    setError('')
    setNotice('')
    const payload = {
      ...docForm,
      department_id: docForm.department_id ? Number(docForm.department_id) : null,
      experience_years: Number(docForm.experience_years),
      consultation_fee: Number(docForm.consultation_fee),
      follow_up_fee: Number(docForm.follow_up_fee),
      appointment_duration_mins: Number(docForm.appointment_duration_mins),
      max_patients_per_day: Number(docForm.max_patients_per_day),
    }
    try {
      if (editingDoc) {
        await apiFetch(`/api/doctors/${editingDoc.id}`, { method: 'PATCH', body: JSON.stringify(payload) })
        setNotice(`Updated ${payload.name}.`)
      } else {
        await apiFetch('/api/doctors', { method: 'POST', body: JSON.stringify(payload) })
        setNotice(`Added ${payload.name}.`)
      }
      setShowDocModal(false)
      load()
    } catch (err) {
      setError(err.message)
    }
  }

  const toggleDoctorActive = async (doc) => {
    setError('')
    setNotice('')
    try {
      const res = await apiFetch(`/api/doctors/${doc.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ is_active: !doc.is_active }),
      })
      if (res.flagged_appointments > 0) {
        setNotice(`${doc.name} deactivated. ${res.flagged_appointments} future appointment(s) flagged for staff rescheduling.`)
      } else {
        setNotice(`${doc.name} marked ${doc.is_active ? 'inactive' : 'active'}.`)
      }
      load()
    } catch (err) {
      setError(err.message)
    }
  }

  const uploadPhoto = async (docId, file) => {
    if (!file) return
    setError('')
    setNotice('')
    try {
      const fd = new FormData()
      fd.append('file', file)
      await apiFetch(`/api/doctors/${docId}/photo`, { method: 'POST', body: fd })
      setNotice('Doctor photo updated.')
      setFailedPhotos((prev) => ({ ...prev, [docId]: false }))
      load()
    } catch (err) {
      setError(err.message)
    }
  }

  return (
    <div className="space-y-6">
      {error && <div className="p-3 bg-rose-50 border border-rose-200 text-rose-700 text-sm rounded-xl">{error}</div>}
      {notice && <div className="p-3 bg-amber-50 border border-amber-200 text-amber-900 text-sm rounded-xl">{notice}</div>}

      <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm space-y-4">
        <h3 className="text-sm font-semibold text-slate-800">Departments</h3>
        <form onSubmit={addDepartment} className="grid grid-cols-1 md:grid-cols-4 gap-3">
          <input value={deptForm.name} onChange={(e) => setDeptForm({ ...deptForm, name: e.target.value })} placeholder="Department name" className="px-3 py-2 border rounded-lg text-sm border-slate-300" required />
          <input value={deptForm.floor_location} onChange={(e) => setDeptForm({ ...deptForm, floor_location: e.target.value })} placeholder="Floor / Wing" className="px-3 py-2 border rounded-lg text-sm border-slate-300" />
          <input value={deptForm.description} onChange={(e) => setDeptForm({ ...deptForm, description: e.target.value })} placeholder="Description" className="px-3 py-2 border rounded-lg text-sm border-slate-300" />
          <button type="submit" className="inline-flex items-center justify-center gap-1.5 px-4 py-2 bg-teal-600 text-white rounded-lg text-sm font-medium hover:bg-teal-700">
            <Plus className="w-4 h-4" /> Add Department
          </button>
        </form>
        <div className="flex flex-wrap gap-2">
          {departments.map((d) => (
            <div key={d.id} className={`flex items-center gap-2 px-3 py-1.5 rounded-lg border text-xs font-medium ${d.is_active ? 'bg-teal-50 border-teal-200 text-teal-800' : 'bg-slate-100 border-slate-200 text-slate-500'}`}>
              <span>{d.name} {d.floor_location ? `(${d.floor_location})` : ''}</span>
              <button type="button" onClick={() => toggleDept(d)} className="hover:underline">{d.is_active ? 'Deactivate' : 'Activate'}</button>
            </div>
          ))}
        </div>
      </div>

      <div className="flex items-center justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">Doctors Directory ({doctors.length})</h2>
          <p className="text-xs text-slate-500">Manage doctor profiles, fees, slot duration, daily capacity, and status</p>
        </div>
        <button type="button" onClick={openNewDoctor} className="inline-flex items-center gap-1.5 px-4 py-2 bg-teal-600 hover:bg-teal-700 text-white rounded-lg text-sm font-medium">
          <Plus className="w-4 h-4" /> Add Doctor
        </button>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
        {doctors.map((doc) => (
          <div key={doc.id} className={`bg-white p-5 rounded-xl border shadow-sm space-y-4 med-card-hover ${doc.is_active ? 'border-slate-200' : 'border-slate-200 opacity-70'}`}>
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-center gap-3">
                <div className="w-12 h-12 rounded-full bg-teal-50 border border-teal-200 flex items-center justify-center overflow-hidden shrink-0">
                  {doc.photo_url && !failedPhotos[doc.id] ? (
                    <img
                      src={resolveAssetUrl(doc.photo_url)}
                      alt={doc.name}
                      onError={() => setFailedPhotos((prev) => ({ ...prev, [doc.id]: true }))}
                      className="w-full h-full object-cover"
                    />
                  ) : (
                    <Stethoscope className="w-5 h-5 text-teal-600" />
                  )}
                </div>
                <div>
                  <h4 className="font-semibold text-slate-900 text-sm">{doc.name}</h4>
                  <p className="text-xs text-teal-700 font-medium">{doc.specialization} · {doc.department_name}</p>
                  <p className="text-xs text-slate-500">{doc.qualification} · {doc.experience_years} yrs exp</p>
                </div>
              </div>
              <span className={`px-2 py-0.5 text-xs font-semibold rounded-full ${doc.is_active ? 'bg-emerald-100 text-emerald-700' : 'bg-slate-200 text-slate-600'}`}>
                {doc.is_active ? 'Active' : 'Inactive'}
              </span>
            </div>

            <div className="grid grid-cols-2 gap-2 text-xs bg-slate-50 p-3 rounded-lg">
              <div><span className="text-slate-500">Consultation:</span> <strong className="text-slate-800">₹{doc.consultation_fee}</strong></div>
              <div><span className="text-slate-500">Follow-up:</span> <strong className="text-slate-800">₹{doc.follow_up_fee}</strong></div>
              <div><span className="text-slate-500">Slot Duration:</span> <strong className="text-slate-800">{doc.appointment_duration_mins} min</strong></div>
              <div><span className="text-slate-500">Max/Day:</span> <strong className="text-slate-800">{doc.max_patients_per_day}</strong></div>
            </div>

            <div className="flex items-center justify-between pt-1">
              <div className="flex items-center gap-2">
                <button type="button" onClick={() => openEditDoctor(doc)} className="px-3 py-1.5 text-xs font-medium bg-slate-100 hover:bg-slate-200 rounded-lg text-slate-700">Edit</button>
                <label className="cursor-pointer px-2.5 py-1.5 text-xs font-medium bg-slate-100 hover:bg-slate-200 rounded-lg text-slate-700 inline-flex items-center gap-1">
                  <Upload className="w-3 h-3" /> Photo
                  <input type="file" accept="image/*" onChange={(e) => { uploadPhoto(doc.id, e.target.files?.[0]); e.target.value = '' }} className="hidden" />
                </label>
              </div>
              <button type="button" onClick={() => toggleDoctorActive(doc)} className={`inline-flex items-center gap-1 text-xs font-medium ${doc.is_active ? 'text-rose-600 hover:text-rose-700' : 'text-emerald-600 hover:text-emerald-700'}`}>
                {doc.is_active ? <ToggleRight className="w-4 h-4" /> : <ToggleLeft className="w-4 h-4" />}
                {doc.is_active ? 'Deactivate' : 'Activate'}
              </button>
            </div>
          </div>
        ))}
        {doctors.length === 0 && (
          <div className="col-span-full bg-white p-8 text-center text-slate-400 rounded-xl border border-slate-200">
            No doctors added yet.
          </div>
        )}
      </div>

      {showDocModal && (
        <div className="fixed inset-0 bg-slate-900/60 flex items-center justify-center p-4 z-50">
          <form onSubmit={saveDoctor} className="bg-white rounded-2xl border border-slate-200 max-w-xl w-full p-6 space-y-4 shadow-2xl max-h-[90vh] overflow-y-auto">
            <h3 className="text-lg font-semibold text-slate-900">{editingDoc ? 'Edit Doctor' : 'Add New Doctor'}</h3>
            {error && <div className="p-2.5 bg-rose-50 text-rose-700 text-xs rounded-lg border border-rose-200">{error}</div>}
            <div className="grid grid-cols-2 gap-3 text-sm">
              <div className="col-span-2">
                <label className="block text-xs text-slate-500 mb-1">Full Name</label>
                <input required value={docForm.name} onChange={(e) => setDocForm({ ...docForm, name: e.target.value })} className="w-full px-3 py-2 border rounded-lg border-slate-300" />
              </div>
              <div>
                <label className="block text-xs text-slate-500 mb-1">Department</label>
                <select value={docForm.department_id} onChange={(e) => setDocForm({ ...docForm, department_id: e.target.value })} className="w-full px-3 py-2 border rounded-lg border-slate-300">
                  <option value="">General</option>
                  {departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
                </select>
              </div>
              <div>
                <label className="block text-xs text-slate-500 mb-1">Specialization</label>
                <input required value={docForm.specialization} onChange={(e) => setDocForm({ ...docForm, specialization: e.target.value })} className="w-full px-3 py-2 border rounded-lg border-slate-300" />
              </div>
              <div>
                <label className="block text-xs text-slate-500 mb-1">Qualification</label>
                <input value={docForm.qualification} onChange={(e) => setDocForm({ ...docForm, qualification: e.target.value })} className="w-full px-3 py-2 border rounded-lg border-slate-300" />
              </div>
              <div>
                <label className="block text-xs text-slate-500 mb-1">Experience (Years)</label>
                <input type="number" min="0" value={docForm.experience_years} onChange={(e) => setDocForm({ ...docForm, experience_years: e.target.value })} className="w-full px-3 py-2 border rounded-lg border-slate-300" />
              </div>
              <div>
                <label className="block text-xs text-slate-500 mb-1">Consultation Fee (₹)</label>
                <input type="number" min="0" value={docForm.consultation_fee} onChange={(e) => setDocForm({ ...docForm, consultation_fee: e.target.value })} className="w-full px-3 py-2 border rounded-lg border-slate-300" />
              </div>
              <div>
                <label className="block text-xs text-slate-500 mb-1">Follow-up Fee (₹)</label>
                <input type="number" min="0" value={docForm.follow_up_fee} onChange={(e) => setDocForm({ ...docForm, follow_up_fee: e.target.value })} className="w-full px-3 py-2 border rounded-lg border-slate-300" />
              </div>
              <div>
                <label className="block text-xs text-slate-500 mb-1">Slot Duration (mins)</label>
                <input type="number" min="5" value={docForm.appointment_duration_mins} onChange={(e) => setDocForm({ ...docForm, appointment_duration_mins: e.target.value })} className="w-full px-3 py-2 border rounded-lg border-slate-300" />
              </div>
              <div>
                <label className="block text-xs text-slate-500 mb-1">Max Patients/Day</label>
                <input type="number" min="1" value={docForm.max_patients_per_day} onChange={(e) => setDocForm({ ...docForm, max_patients_per_day: e.target.value })} className="w-full px-3 py-2 border rounded-lg border-slate-300" />
              </div>
              <div className="col-span-2">
                <label className="block text-xs text-slate-500 mb-1">Short Bio</label>
                <textarea rows={2} value={docForm.bio} onChange={(e) => setDocForm({ ...docForm, bio: e.target.value })} className="w-full px-3 py-2 border rounded-lg border-slate-300" />
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setShowDocModal(false)} className="px-4 py-2 text-sm bg-slate-100 hover:bg-slate-200 text-slate-700 rounded-lg">Cancel</button>
              <button type="submit" className="px-4 py-2 text-sm bg-teal-600 hover:bg-teal-700 text-white rounded-lg font-medium">Save Doctor</button>
            </div>
          </form>
        </div>
      )}
    </div>
  )
}
