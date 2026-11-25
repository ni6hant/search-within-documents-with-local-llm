import React, { useEffect, useState } from 'react'
import { api, type Status } from './api'
import { Chat, Documents } from './components/Workspace'

export default function App() {
  const [status, setStatus] = useState<Status | null>(null)
  const [selected, setSelected] = useState<number[]>([])
  const [names, setNames] = useState<string[]>([])
  const [refreshKey, setRefreshKey] = useState(0)

  useEffect(() => {
    api.status().then(setStatus).catch(() => setStatus(null))
  }, [])

  const toggle = (id: number, name: string) => {
    setSelected((prev) => prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id])
    setNames((prev) => prev.includes(name) ? prev.filter((x) => x !== name) : [...prev, name])
  }

  return (
    <div className="app">
      <header>
        <h1>Local PDF Intelligence</h1>
        <div className="status">
          <span className={status?.backend === 'running' ? 'ok' : 'bad'}>
            backend {status?.backend ?? 'offline'}
          </span>
          <span className={status?.lm_studio?.connected && status.lm_studio.model_loaded ? 'ok' : 'bad'}>
            LM Studio {status?.lm_studio?.connected ? status.lm_studio.configured_model : 'offline'}
          </span>
          <span>embeddings: {status?.embedding?.model ?? 'unknown'}</span>
        </div>
        <button onClick={() => setRefreshKey((k) => k + 1)}>Refresh</button>
      </header>
      <main>
        <Documents selected={selected} onToggle={toggle} refreshKey={refreshKey} />
        <Chat selectedNames={names} />
      </main>
    </div>
  )
}
