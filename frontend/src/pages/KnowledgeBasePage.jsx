import React, { useEffect, useRef, useState } from 'react'
import { BookOpen, Pencil, Plus, Save, Search, Trash2, Upload } from 'lucide-react'
import { apiFetch } from '../api'

export default function KnowledgeBasePage({ refreshSignal }) {
  const [docs, setDocs] = useState([])
  const [editingId, setEditingId] = useState(null)
  const [form, setForm] = useState({ title: '', category: 'Policy', content_text: '' })
  const [uploadMeta, setUploadMeta] = useState({ title: '', category: 'Policy', file: null })
  const [searchQuery, setSearchQuery] = useState('')
  const [searchResults, setSearchResults] = useState([])
  const [searchPerformed, setSearchPerformed] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const fileInputRef = useRef(null)

  const load = () => {
    setError('')
    apiFetch('/api/knowledge')
      .then(setDocs)
      .catch((err) => setError(err.message || 'Failed to load knowledge base.'))
  }

  useEffect(() => { load() }, [refreshSignal])

  const saveDoc = async (e) => {
    e.preventDefault()
    setError('')
    setNotice('')
    try {
      if (editingId) {
        await apiFetch(`/api/knowledge/${editingId}`, { method: 'PUT', body: JSON.stringify({ ...form, status: 'approved' }) })
        setEditingId(null)
        setNotice('Knowledge entry updated and re-indexed.')
      } else {
        await apiFetch('/api/knowledge', { method: 'POST', body: JSON.stringify({ ...form, status: 'approved' }) })
        setNotice('Knowledge entry saved and indexed.')
      }
      setForm({ title: '', category: 'Policy', content_text: '' })
      load()
    } catch (err) {
      setError(err.message)
    }
  }

  const startEdit = (d) => {
    setEditingId(d.id)
    setForm({ title: d.title, category: d.category, content_text: d.content_text })
  }

  const uploadFileDoc = async (e) => {
    e.preventDefault()
    if (!uploadMeta.file) return
    setError('')
    setNotice('')
    try {
      const fd = new FormData()
      fd.append('title', uploadMeta.title.trim() || uploadMeta.file.name)
      fd.append('category', uploadMeta.category)
      fd.append('status', 'approved')
      fd.append('file', uploadMeta.file)
      await apiFetch('/api/knowledge/upload', { method: 'POST', body: fd })
      setUploadMeta({ title: '', category: 'Policy', file: null })
      if (fileInputRef.current) fileInputRef.current.value = ''
      setNotice('Document uploaded and indexed.')
      load()
    } catch (err) {
      setError(err.message)
    }
  }

  const runSearch = async (e) => {
    e.preventDefault()
    if (!searchQuery.trim()) return
    setError('')
    try {
      const res = await apiFetch(`/api/knowledge/search?q=${encodeURIComponent(searchQuery.trim())}`)
      setSearchResults(res.results || [])
      setSearchPerformed(true)
    } catch (err) {
      setError(err.message)
    }
  }

  const deleteDoc = async (doc) => {
    if (!window.confirm(`Delete "${doc.title}" from the knowledge base?`)) return
    setError('')
    setNotice('')
    try {
      await apiFetch(`/api/knowledge/${doc.id}`, { method: 'DELETE' })
      if (editingId === doc.id) {
        setEditingId(null)
        setForm({ title: '', category: 'Policy', content_text: '' })
      }
      setNotice('Document deleted.')
      load()
    } catch (err) {
      setError(err.message)
    }
  }

  return (
    <div className="space-y-6">
      {error && <div className="p-3 bg-rose-50 border border-rose-200 text-rose-700 text-sm rounded-xl">{error}</div>}
      {notice && <div className="p-3 bg-emerald-50 border border-emerald-200 text-emerald-800 text-sm rounded-xl">{notice}</div>}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <form onSubmit={saveDoc} className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-800">{editingId ? 'Edit Knowledge Base Entry' : 'Add Knowledge Base Entry'}</h3>
            {editingId && (
              <button type="button" onClick={() => { setEditingId(null); setForm({ title: '', category: 'Policy', content_text: '' }) }} className="text-xs text-slate-500 hover:text-slate-700">
                Cancel Edit
              </button>
            )}
          </div>
          <div className="grid grid-cols-2 gap-2">
            <input required placeholder="Document Title" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} className="px-3 py-2 border rounded-lg text-sm border-slate-300" />
            <select value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })} className="px-3 py-2 border rounded-lg text-sm border-slate-300">
              {['Policy', 'Visiting Hours', 'Insurance', 'Facility', 'Fees', 'FAQ', 'Doctors'].map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          </div>
          <textarea required rows={3} placeholder="Enter policy, FAQ, visiting hours, or facility details..." value={form.content_text} onChange={(e) => setForm({ ...form, content_text: e.target.value })} className="w-full px-3 py-2 border rounded-lg text-sm border-slate-300" />
          <button type="submit" className="inline-flex items-center gap-1.5 px-4 py-2 bg-teal-600 text-white rounded-lg text-sm font-medium hover:bg-teal-700">
            {editingId ? <Save className="w-4 h-4" /> : <Plus className="w-4 h-4" />}
            {editingId ? 'Update & Re-Index' : 'Save & Index'}
          </button>
        </form>

        <div className="space-y-6">
          <form onSubmit={uploadFileDoc} className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm space-y-3">
            <h3 className="text-sm font-semibold text-slate-800">Upload Hospital Policy PDF / Text</h3>
            <div className="grid grid-cols-2 gap-2">
              <input placeholder="Title" value={uploadMeta.title} onChange={(e) => setUploadMeta({ ...uploadMeta, title: e.target.value })} className="px-3 py-2 border rounded-lg text-sm border-slate-300" />
              <select value={uploadMeta.category} onChange={(e) => setUploadMeta({ ...uploadMeta, category: e.target.value })} className="px-3 py-2 border rounded-lg text-sm border-slate-300">
                {['Policy', 'Visiting Hours', 'Insurance', 'Facility', 'Fees', 'FAQ'].map((c) => <option key={c} value={c}>{c}</option>)}
              </select>
            </div>
            <input ref={fileInputRef} type="file" accept=".pdf,.txt,.md" onChange={(e) => setUploadMeta({ ...uploadMeta, file: e.target.files?.[0] || null })} className="text-xs text-slate-600 block w-full" />
            <button type="submit" disabled={!uploadMeta.file} className="inline-flex items-center gap-1.5 px-4 py-2 bg-indigo-600 text-white rounded-lg text-sm font-medium hover:bg-indigo-700 disabled:opacity-50">
              <Upload className="w-4 h-4" /> Upload & Embed
            </button>
          </form>

          <form onSubmit={runSearch} className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm space-y-3">
            <h3 className="text-sm font-semibold text-slate-800">Test RAG Retrieval</h3>
            <div className="flex gap-2">
              <input value={searchQuery} onChange={(e) => setSearchQuery(e.target.value)} placeholder="Ask e.g. 'What insurance providers do you accept?'" className="flex-1 px-3 py-2 border rounded-lg text-sm border-slate-300" />
              <button type="submit" className="px-3 py-2 bg-slate-800 text-white rounded-lg text-sm inline-flex items-center gap-1"><Search className="w-4 h-4" /> Search</button>
            </div>
            {searchResults.map((r, i) => (
              <div key={i} className="p-2.5 bg-slate-50 rounded-lg border border-slate-200 text-xs">
                <div className="font-semibold text-teal-700">{r.title} ({r.category}) · Score {r.score}</div>
                <p className="text-slate-700 mt-1">{r.content}</p>
              </div>
            ))}
            {searchPerformed && searchResults.length === 0 && (
              <p className="text-xs text-slate-400">No matching knowledge chunks found above threshold.</p>
            )}
          </form>
        </div>
      </div>

      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-200 flex items-center gap-2">
          <BookOpen className="w-4 h-4 text-teal-600" />
          <h3 className="text-sm font-semibold text-slate-800">Indexed Knowledge Documents ({docs.length})</h3>
        </div>
        <div className="divide-y divide-slate-100">
          {docs.map((d) => (
            <div key={d.id} className="p-4 flex items-start justify-between gap-4">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-semibold text-sm text-slate-900">{d.title}</span>
                  <span className="px-2 py-0.5 text-xs bg-teal-50 text-teal-700 rounded-full">{d.category}</span>
                  <span className="px-2 py-0.5 text-xs bg-slate-100 text-slate-600 rounded-full">{d.chunk_count} chunks</span>
                  {d.source_type === 'system_sync' && (
                    <span className="px-2 py-0.5 text-xs bg-indigo-50 text-indigo-700 rounded-full">Auto-synced</span>
                  )}
                </div>
                <p className="text-xs text-slate-600 mt-1 line-clamp-2">{d.content_text}</p>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                <button type="button" onClick={() => startEdit(d)} title="Edit & Re-Index" className="text-slate-400 hover:text-teal-600"><Pencil className="w-4 h-4" /></button>
                <button type="button" onClick={() => deleteDoc(d)} title="Delete" className="text-slate-400 hover:text-rose-600"><Trash2 className="w-4 h-4" /></button>
              </div>
            </div>
          ))}
          {docs.length === 0 && (
            <div className="p-6 text-center text-xs text-slate-400">No knowledge documents indexed yet.</div>
          )}
        </div>
      </div>
    </div>
  )
}
