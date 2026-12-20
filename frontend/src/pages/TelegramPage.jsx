import React, { useEffect, useRef, useState } from 'react'
import { Bot, RotateCcw, Send, User } from 'lucide-react'
import { apiFetch } from '../api'

const QUICK_PROMPTS = [
  'Hello',
  'I have fever and feel weak',
  'Book Dr. Ramesh Kumar tomorrow',
  'Hospital open timings',
  'Check my appointment status',
]

function renderTelegramText(text) {
  if (!text) return null
  // Parse basic Telegram Markdown (*bold*, `code`, \_escaped\_) safely into React nodes
  const unescaped = String(text)
  const parts = unescaped.split(/(\*[^*\n]+\*|`[^`\n]+`)/g)
  return parts.map((part, i) => {
    if (part.startsWith('*') && part.endsWith('*') && part.length > 2) {
      return <strong key={i}>{part.slice(1, -1).replace(/\\([_*[\]`])/g, '$1')}</strong>
    }
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
      return (
        <code key={i} className="px-1 py-0.5 rounded bg-slate-100 font-mono text-[12px]">
          {part.slice(1, -1).replace(/\\([_*[\]`])/g, '$1')}
        </code>
      )
    }
    return <React.Fragment key={i}>{part.replace(/\\([_*[\]`])/g, '$1')}</React.Fragment>
  })
}

export default function TelegramPage({ onBooked, refreshSignal }) {
  const [messages, setMessages] = useState([
    { role: 'assistant', message: 'Hi! I am the MediDesk Telegram AI Bot. Try a quick prompt below or type your own message.' },
  ])
  const [input, setInput] = useState('')
  const [history, setHistory] = useState([])
  const [sending, setSending] = useState(false)
  const [error, setError] = useState('')
  const chatEndRef = useRef(null)

  const loadHistory = () => {
    apiFetch('/api/telegram/conversations?limit=30').then(setHistory).catch(() => {})
  }

  useEffect(() => { loadHistory() }, [refreshSignal])

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, sending])

  const sendText = async (userText) => {
    const clean = userText.trim()
    if (!clean || sending) return
    setError('')
    setMessages((prev) => [
      ...prev.map((m) => (m.buttons ? { ...m, buttons: [] } : m)),
      { role: 'user', message: clean },
    ])
    setSending(true)
    try {
      const res = await apiFetch('/api/telegram/simulate', {
        method: 'POST',
        body: JSON.stringify({ telegram_id: 'sim_user_1001', username: 'rahul_sharma', first_name: 'Rahul', message: clean }),
      })
      setMessages((prev) => [
        ...prev,
        { role: 'assistant', message: res.reply, intent: res.intent, buttons: res.metadata?.buttons || [] },
      ])
      loadHistory()
      if (res.metadata?.step === 'booked' && onBooked) onBooked()
    } catch (err) {
      const msg = err.message || 'Unable to reach MediDesk AI backend.'
      setError(msg)
      setMessages((prev) => [
        ...prev,
        { role: 'assistant', message: `⚠️ ${msg}`, intent: 'error' },
      ])
    } finally {
      setSending(false)
    }
  }

  const sendMessage = async (e) => {
    e.preventDefault()
    if (!input.trim() || sending) return
    const text = input.trim()
    setInput('')
    await sendText(text)
  }

  const resetChat = async () => {
    await sendText('reset')
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <div className="bg-white rounded-2xl border border-slate-200 shadow-sm flex flex-col h-[580px]">
        <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between gap-2.5">
          <div className="flex items-center gap-2.5">
            <Bot className="w-5 h-5 text-teal-600 shrink-0" />
            <div>
              <h3 className="text-sm font-semibold text-slate-900">Telegram AI Simulator (LangGraph Supervisor)</h3>
              <p className="text-xs text-slate-500">Uses live SQL, RAG, Groq LLM & @MediDesk_bot pipeline</p>
            </div>
          </div>
          <button
            type="button"
            disabled={sending}
            onClick={resetChat}
            className="inline-flex items-center gap-1 px-2.5 py-1 text-xs bg-slate-100 hover:bg-slate-200 rounded-lg text-slate-700 disabled:opacity-50"
          >
            <RotateCcw className="w-3.5 h-3.5" /> Reset
          </button>
        </div>

        {error && (
          <div className="mx-4 mt-2 p-2 bg-rose-50 border border-rose-200 text-rose-700 text-xs rounded-lg">
            {error}
          </div>
        )}

        <div className="px-4 py-2 border-b border-slate-100 flex flex-wrap gap-1.5 bg-slate-50/70">
          {QUICK_PROMPTS.map((q) => (
            <button
              key={q}
              type="button"
              disabled={sending}
              onClick={() => sendText(q)}
              className="px-2.5 py-1 text-xs bg-white border border-slate-200 hover:border-teal-400 hover:text-teal-700 rounded-full disabled:opacity-50"
            >
              {q}
            </button>
          ))}
        </div>

        <div className="flex-1 overflow-y-auto p-4 space-y-3 bg-slate-50">
          {messages.map((m, idx) => (
            <div key={idx} className={`flex flex-col ${m.role === 'user' ? 'items-end' : 'items-start'}`}>
              <div
                className={`max-w-[85%] px-4 py-2.5 rounded-2xl text-sm whitespace-pre-line shadow-sm ${
                  m.role === 'user'
                    ? 'bg-gradient-to-r from-teal-600 to-emerald-600 text-white rounded-br-sm'
                    : m.intent === 'error'
                      ? 'bg-rose-50 border border-rose-200 text-rose-700 rounded-bl-sm'
                      : 'bg-white border border-slate-200 text-slate-800 rounded-bl-sm'
                }`}
              >
                {m.role === 'user' ? m.message : renderTelegramText(m.message)}
              </div>
              {m.buttons && m.buttons.length > 0 && (
                <div className="flex flex-wrap gap-1.5 mt-1.5 max-w-[90%]">
                  {m.buttons.flat().map((b, bIdx) => (
                    <button
                      key={bIdx}
                      type="button"
                      disabled={sending}
                      onClick={() => sendText(b.callback_data)}
                      className="px-2.5 py-1 text-xs font-medium bg-white border border-teal-300 text-teal-700 hover:bg-teal-50 rounded-lg shadow-sm transition disabled:opacity-50"
                    >
                      {b.text}
                    </button>
                  ))}
                </div>
              )}
            </div>
          ))}
          {sending && (
            <div className="flex items-start">
              <div className="px-4 py-2.5 rounded-2xl rounded-bl-sm bg-white border border-slate-200 text-xs text-slate-500 animate-pulse">
                MediDesk AI is typing...
              </div>
            </div>
          )}
          <div className="flex flex-wrap gap-2 pt-1">
            {[
              { label: 'Book Appointment', text: 'Book an appointment' },
              { label: 'Hospital Timings', text: 'Hospital open timings' },
              { label: 'My Appointments', text: 'Check my appointment status' },
              { label: 'Cancel Appointment', text: 'Cancel my appointment' },
            ].map((btn) => (
              <button
                key={btn.label}
                type="button"
                disabled={sending}
                onClick={() => sendText(btn.text)}
                className="px-3 py-1.5 text-xs font-medium bg-white border border-slate-200 hover:border-teal-500 hover:text-teal-700 rounded-xl shadow-sm transition disabled:opacity-50"
              >
                {btn.label}
              </button>
            ))}
          </div>
          <div ref={chatEndRef} />
        </div>

        <form onSubmit={sendMessage} className="p-3 border-t border-slate-200 flex gap-2">
          <input
            value={input}
            disabled={sending}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Type a Telegram message..."
            className="flex-1 px-3 py-2 border rounded-lg text-sm border-slate-300 disabled:opacity-60"
          />
          <button
            type="submit"
            disabled={sending || !input.trim()}
            className="px-4 py-2 bg-gradient-to-r from-teal-600 to-emerald-600 hover:from-teal-700 hover:to-emerald-700 text-white rounded-lg text-sm font-medium inline-flex items-center gap-1.5 disabled:opacity-50"
          >
            <Send className="w-4 h-4" /> Send
          </button>
        </form>
      </div>

      <div className="bg-white rounded-2xl border border-slate-200 shadow-sm flex flex-col h-[580px]">
        <div className="px-5 py-4 border-b border-slate-200">
          <h3 className="text-sm font-semibold text-slate-900">Runtime Chat Session (In-Memory Only)</h3>
          <p className="text-xs text-slate-500">Chats are not stored in the database — only confirmed bookings, Telegram ID & patient details (Name, Age, Gender, City) are saved</p>
        </div>
        <div className="flex-1 overflow-y-auto divide-y divide-slate-100">
          {history.map((h) => (
            <div key={h.id} className="p-3.5 text-xs space-y-1">
              <div className="flex items-center justify-between text-slate-500">
                <span className="font-semibold text-slate-700 inline-flex items-center gap-1">
                  {h.role === 'user' ? <User className="w-3 h-3" /> : <Bot className="w-3 h-3 text-teal-600" />}
                  {h.display_name || h.role.toUpperCase()} ({h.telegram_id})
                </span>
                {h.intent && <span className="px-2 py-0.5 bg-slate-100 rounded-full">{h.intent}</span>}
              </div>
              <p className="text-slate-800 whitespace-pre-line">{h.message}</p>
            </div>
          ))}
          {history.length === 0 && (
            <div className="p-8 text-center text-xs text-slate-400">No runtime messages yet. Send a message on the left or via @MediDesk_bot.</div>
          )}
        </div>
      </div>
    </div>
  )
}
