import React, { useEffect, useState } from 'react'
import { api, type Status } from './api'
import { Chat, Documents } from './components/Workspace'

export default function App() {
  const [status, setStatus] = useState<Status | null>(null)
  const [selected, setSelected] = useState<number[]>([])
  const [refreshKey, setRefreshKey] = useState(0)
  const [providers, setProviders] = useState<Array<{ provider: string; connected: boolean; models: string[] }>>([])
  const [activeModel, setActiveModel] = useState('')

  useEffect(() => {
    api.status().then(setStatus).catch(() => setStatus(null))
    api.llmProviders().then((r) => setProviders(r.providers)).catch(() => setProviders([]))
    api.llmActive().then((r) => setActiveModel(r.active.model)).catch(() => setActiveModel(''))
  }, [])

  const switchModel = async (value: string) => {
    const [provider, model] = value.split('::')
    if (!provider || !model) return
    try {
      const result = await api.llmSelect(provider, model)
      setActiveModel(result.active.model)
      api.status().then(setStatus).catch(() => setStatus(null))
    } catch (e) {
      alert(String(e))
    }
  }

  const toggle = (id: number) => {
    setSelected((prev) => prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id])
  }
  const selectAll = (ids: number[]) => setSelected(ids)
  const clearSelection = () => setSelected([])

  return (
    <div className="app">
      <header>
        <h1>Local PDF Intelligence</h1>
        <div className="status">
          <span className={status?.backend === 'running' ? 'ok' : 'bad'}>
            backend {status?.backend ?? 'offline'}
          </span>
          <span>active model: {activeModel || 'none'}</span>
          <span>embeddings: {status?.embedding?.model ?? 'unknown'}</span>
        </div>
        <select value={providers.flatMap((p) => p.models.map((m) => `${p.provider}::${m}`)).find((v) => v.endsWith(`::${activeModel}`)) || ''}
          onChange={(e) => switchModel(e.target.value)}
          style={{ padding: '0.4rem', borderRadius: 6, border: '1px solid #d1d5db' }}>
          {providers.filter((p) => p.connected).map((p) => (
            <optgroup key={p.provider} label={p.provider}>
              {p.models.map((m) => (
                <option key={`${p.provider}::${m}`} value={`${p.provider}::${m}`}>{m}</option>
              ))}
            </optgroup>
          ))}
        </select>
        <button onClick={() => setRefreshKey((k) => k + 1)}>Refresh</button>
      </header>
      <main>
        <Documents selected={selected} onToggle={toggle} onSelectAll={selectAll} onClear={clearSelection} refreshKey={refreshKey} />
        <Chat selectedIds={selected} />
      </main>
    </div>
  )
}
