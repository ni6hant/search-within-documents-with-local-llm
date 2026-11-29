import React, { useEffect, useRef, useState } from 'react'
import { api, type Doc, type Message, type Citation } from '../api'

const SLASH_COMMANDS = [
  { cmd: '/test', desc: 'Run sample-PDF evaluation with the current (or specified) model. Usage: /test [model]' },
  { cmd: '/test all', desc: 'Test every model in LM Studio one at a time (unloads others first)' },
  { cmd: '/help', desc: 'List available slash commands' },
]

function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`
  return `${(n / 1048576).toFixed(2)} MB`
}

interface Props {
  selected: number[]
  onToggle: (id: number) => void
  onSelectAll: (ids: number[]) => void
  onClear: () => void
  refreshKey: number
}

export function Documents({ selected, onToggle, onSelectAll, onClear, refreshKey }: Props) {
  const [docs, setDocs] = useState<Doc[]>([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [deletingId, setDeletingId] = useState<number | null>(null)
  const [deleteProgress, setDeleteProgress] = useState(0)
  const input = useRef<HTMLInputElement>(null)

  const load = () => api.documents().then((r) => setDocs(r.documents)).catch((e) => setError(String(e)))
  useEffect(() => { load() }, [refreshKey])

  useEffect(() => {
    const pending = docs.some((d) => d.status === 'Processing')
    if (!pending) return
    const timer = window.setInterval(load, 1200)
    return () => window.clearInterval(timer)
  }, [docs])

  const upload = async (files: FileList | null) => {
    if (!files?.length) return
    setBusy(true)
    setError('')
    try {
      const result = await api.upload(Array.from(files))
      const failed = result.results.filter((r) => r.status === 'Failed')
      if (failed.length) setError(failed.map((f) => `${f.original_name}: ${f.error}`).join('; '))
      const fresh = (await api.documents()).documents
      setDocs(fresh)
      result.results.forEach((r) => {
        if (r.status === 'Processing' && r.document_id && !selected.includes(r.document_id)) {
          onToggle(r.document_id)
        }
      })
    } catch (e) {
      setError(String(e))
    } finally {
      setBusy(false)
      if (input.current) input.current.value = ''
    }
  }

  const remove = async (id: number) => {
    if (!window.confirm('Delete this document and all its indexed data?')) return
    setDeletingId(id)
    setDeleteProgress(0)
    const timer = window.setInterval(() => {
      setDeleteProgress((p) => (p < 85 ? p + 7 : p))
    }, 120)
    try {
      await api.deleteDocument(id)
      setDeleteProgress(100)
      await new Promise((r) => setTimeout(r, 250))
      if (selected.includes(id)) onToggle(id)
      await load()
    } catch (e) {
      setError(String(e))
    } finally {
      window.clearInterval(timer)
      setDeletingId(null)
      setDeleteProgress(0)
    }
  }

  return (
    <section className="panel">
      <div className="panel-header">
        <h2>Documents</h2>
        <div style={{ display: 'flex', gap: '0.4rem' }}>
          <button onClick={() => onSelectAll(docs.map((d) => d.id))} disabled={busy || docs.length === 0}>
            Select all
          </button>
          <button onClick={onClear} disabled={busy || selected.length === 0}>
            Deselect all
          </button>
          <button onClick={() => input.current?.click()} disabled={busy}>
            {busy ? 'Uploading…' : 'Upload Documents'}
          </button>
        </div>
        <input ref={input} type="file" accept=".pdf,.docx,.xlsx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" multiple hidden
          onChange={(e) => upload(e.target.files)} />
      </div>
      {error && <p className="error">{error}</p>}
      {docs.length === 0 && <p className="muted">No documents yet. Upload one or more PDFs.</p>}
      <ul className="doc-list">
        {docs.map((doc) => (
          <li key={doc.id} className={`doc ${doc.status.toLowerCase()}`}>
            <label className="doc-select">
              <input type="checkbox" checked={selected.includes(doc.id)}
                onChange={() => onToggle(doc.id)} />
              <span className="doc-name">{doc.original_name}</span>
            </label>
            <div className="doc-meta">
              <span className={`badge ${doc.status.toLowerCase()}`}>{doc.status}</span>
              <span>{formatBytes(doc.size_bytes)}</span>
              <span>{doc.page_count} pages</span>
            </div>
            {doc.error_message && <p className="error small">{doc.error_message}</p>}
            {deletingId === doc.id && (
              <div className="progress-wrap">
                <div className="progress-bar" style={{ width: `${deleteProgress}%` }} />
                <span className="progress-label">Deleting… {deleteProgress}%</span>
              </div>
            )}
            <button className="danger" onClick={() => remove(doc.id)} disabled={deletingId !== null}>
              {deletingId === doc.id ? 'Deleting…' : 'Delete'}
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}

interface ChatProps {
  selectedIds: number[]
}

export function Chat({ selectedIds }: ChatProps) {
  const [chats, setChats] = useState<Array<{ id: number; title: string }>>([])
  const [chatId, setChatId] = useState<number | null>(null)
  const [messages, setMessages] = useState<Message[]>([])
  const [question, setQuestion] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [detail, setDetail] = useState<Citation | null>(null)
  const [testProgress, setTestProgress] = useState('')
  const abortRef = useRef<AbortController | null>(null)
  const requestIdRef = useRef<string | null>(null)
  const bottom = useRef<HTMLDivElement>(null)

  useEffect(() => {
    api.chats().then((r) => {
      setChats(r.chats)
      if (r.chats.length) setChatId(r.chats[0].id)
    }).catch((e) => setError(String(e)))
  }, [])

  useEffect(() => {
    if (chatId) api.messages(chatId).then((r) => setMessages(r.messages)).catch((e) => setError(String(e)))
  }, [chatId])

  useEffect(() => { bottom.current?.scrollIntoView({ behavior: 'smooth' }) }, [messages])

  const newChat = async () => {
    const created = await api.createChat()
    setChats((prev) => [...prev, created.chat])
    setChatId(created.chat.id)
    setMessages([])
  }

  const send = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!question.trim() || busy) return
    if (!chatId) { await newChat(); return }
    setBusy(true)
    setError('')
    const asked = question
    const controller = new AbortController()
    abortRef.current = controller
    setQuestion('')
    setMessages((prev) => [...prev, { id: Date.now(), role: 'user', content: asked, status: 'Sent', citations: [] }])
    try {
      if (asked.trim().toLowerCase() === '/help') {
        const help = SLASH_COMMANDS.map((c) => `${c.cmd} — ${c.desc}`).join('\\n')
        setMessages((prev) => [...prev, { id: Date.now() + 1, role: 'assistant', content: `Available commands:\\n${help}`, status: 'Sent', citations: [] }])
        return
      }
      if (asked.trim().toLowerCase() === '/test all') {
        setTestProgress('Starting test across all models...')
        const result = await api.testAll((evt: any) => {
          if (evt.type === 'status') setTestProgress(evt.message)
          else if (evt.type === 'model_start') setTestProgress(`[${evt.current}/${evt.total}] ${evt.model}: unloading others, loading...`)
          else if (evt.type === 'model_ready') setTestProgress(`[${evt.current}/${evt.total}] ${evt.model}: ${evt.message}`)
          else if (evt.type === 'progress') setTestProgress(`[${evt.current}/${evt.total}] ${evt.model} — ${evt.id}: ${evt.question}`)
          else if (evt.type === 'model_done') setTestProgress(`[${evt.current}/${evt.total}] ${evt.model}: answer=${evt.result.answer_score} cite=${evt.result.citation_score} refusals=${evt.result.negative_refusals}/${evt.result.negative_total}`)
          else if (evt.type === 'model_error') setTestProgress(`[${evt.current}/${evt.total}] ${evt.model}: ERROR ${evt.error}`)
          else if (evt.type === 'all_done') setTestProgress('All models tested.')
        }, controller.signal)
        setTestProgress('')
        const summary = `Tested ${result.results.length} models (restored to ${result.original_model}):\n\n` +
          result.results.map((r: any) => r.error ? `${r.model}: ERROR ${r.error}` : `${r.model}: answer=${r.answer_score} (${r.answer_total}/${r.total}) cite=${r.citation_score} (${r.citation_total}/${r.total}) refusals=${r.negative_refusals}/${r.negative_total}`).join('\n')
        setMessages((prev) => [...prev, { id: Date.now() + 1, role: 'assistant', content: summary, status: 'Sent', citations: [] }])
      } else if (asked.trim().toLowerCase().startsWith('/test')) {
        const parts = asked.trim().split(/\s+/)
        const model = parts.length > 1 ? parts.slice(1).join(' ') : undefined
        setTestProgress('Starting test...')
        const result = await api.testRun(model, (evt: any) => {
          if (evt.type === 'status') setTestProgress(evt.message)
          else if (evt.type === 'progress') setTestProgress(`Running ${evt.id} (${evt.current}/${evt.total}): ${evt.question}`)
          else if (evt.type === 'question_done') setTestProgress(`Finished ${evt.id}: answer=${evt.answer_score} cite=${evt.citation_score}`)
        }, controller.signal)
        setTestProgress('')
        const summary = `Model: ${result.model}\nAnswer score: ${result.answer_score} (${result.answer_total}/${result.total})\nCitation score: ${result.citation_score} (${result.citation_total}/${result.total})\nNegative refusals: ${result.negative_refusals}/${result.negative_total}\n\nPer question:\n` +
          result.questions.map((q: any) => `${q.id}: answer=${q.answer_score} cite=${q.citation_score} hits=${q.evidence_chunks} files=${q.cited_files.join(',') || 'none'}`).join('\n')
        setMessages((prev) => [...prev, { id: Date.now() + 1, role: 'assistant', content: summary, status: 'Sent', citations: [] }])
      } else {
        const requestId = crypto.randomUUID()
        requestIdRef.current = requestId
        const result = await api.ask(chatId, asked, selectedIds, controller.signal, requestId)
        if (result.cancelled) {
          setMessages((prev) => [...prev, { id: Date.now() + 1, role: 'assistant', content: 'Stopped.', status: 'Sent', citations: [] }])
        } else {
          setMessages(await api.messages(chatId).then((r) => r.messages))
          if (result.service_error) setError(result.service_error)
        }
      }
    } catch (e: any) {
      if (e?.name === 'AbortError') {
        setMessages((prev) => [...prev, { id: Date.now() + 1, role: 'assistant', content: 'Stopped.', status: 'Sent', citations: [] }])
      } else {
        setError(String(e))
      }
    } finally {
      abortRef.current = null
      setBusy(false)
    }
  }

  return (
    <section className="panel chat">
      <div className="panel-header">
        <h2>Ask your documents</h2>
        <div>
          <select value={chatId ?? ''} onChange={(e) => setChatId(Number(e.target.value))}>
            {chats.map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
          </select>
          <button onClick={newChat}>New chat</button>
        </div>
      </div>
      {selectedIds.length > 0 && <p className="muted">Scope: {selectedIds.length} selected document(s)</p>}
      <div className="messages">
        {messages.map((m) => (
          <div key={m.id} className={`message ${m.role}`}>
            <strong>{m.role === 'user' ? 'You' : 'Assistant'}</strong>
            <p>{m.content}</p>
            {m.citations.length > 0 && (
              <div className="citations">
                {m.citations.map((c) => (
                  <button key={c.source_id} className="citation" onClick={() => setDetail(c)}>
                    {c.filename} · p.{c.page_number}
                  </button>
                ))}
              </div>
            )}
          </div>
        ))}
        <div ref={bottom} />
      </div>
      {error && <p className="error">{error}</p>}
      {question.trim().startsWith('/') && (
        <div className="slash-menu">
          {SLASH_COMMANDS.filter((c) => c.cmd.startsWith(question.trim().split(/\s+/)[0])).map((c) => (
            <button key={c.cmd} type="button" className="slash-item" onClick={() => setQuestion(c.cmd + ' ')}>
              <strong>{c.cmd}</strong> <span>{c.desc}</span>
            </button>
          ))}
        </div>
      )}
      {testProgress && <p className="muted" style={{ padding: '0.4rem 0' }}>⏳ {testProgress}</p>}
      <form onSubmit={send} className="ask-form">
        <input value={question} onChange={(e) => setQuestion(e.target.value)}
          placeholder="Ask a question about your PDFs… (type / for commands)" disabled={busy} />
        <button type="submit" disabled={busy}>{busy ? 'Thinking…' : 'Ask'}</button>
        <button type="button" className="danger" disabled={!busy} onClick={() => {
          const rid = requestIdRef.current
          if (rid && chatId) api.cancelRequest(chatId, rid).catch(() => {})
          abortRef.current?.abort()
        }}>
          Stop
        </button>
      </form>
      {detail && (
        <div className="modal" onClick={() => setDetail(null)}>
          <div className="modal-body" onClick={(e) => e.stopPropagation()}>
            <h3>Source excerpt</h3>
            <p className="muted">{detail.filename} · physical page {detail.page_number}</p>
            <pre>{detail.excerpt}</pre>
            <button onClick={() => setDetail(null)}>Close</button>
          </div>
        </div>
      )}
    </section>
  )
}