export const API = (import.meta.env.VITE_API_URL as string | undefined) || 'http://127.0.0.1:8000'

export interface Doc {
  id: number
  original_name: string
  size_bytes: number
  page_count: number
  status: string
  error_message: string | null
  created_at: string
}

export interface Citation {
  source_id: string
  chunk_id: number
  filename: string
  page_number: number
  excerpt: string
}

export interface Message {
  id: number
  role: string
  content: string
  status: string
  citations: Citation[]
}

export interface Status {
  backend: string
  llm: { connected: boolean; configured_model: string; model_loaded: boolean; error?: string }
  active_llm: { provider: string; model: string }
  embedding: { model: string; device: string; available: boolean; neural: boolean }
  documents_ready: number
  pending_jobs: number
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API}${path}`, init)
  if (!response.ok) {
    let detail = `HTTP ${response.status}`
    try { detail = (await response.json()).detail || detail } catch { /* ignore */ }
    throw new Error(detail)
  }
  return response.json() as Promise<T>
}

export const api = {
  status: () => request<Status>('/api/status'),
  documents: () => request<{ documents: Doc[]; ready_count: number }>('/documents'),
  document: (id: number) => request<{ document: Doc; pages: unknown[] }>(`/documents/${id}`),
  chunks: (id: number) => request<{ chunks: Array<{ id: number; page_number: number; text: string }> }>(`/documents/${id}/chunks`),
  upload: async (files: File[]) => {
    const form = new FormData()
    files.forEach((file) => form.append('files', file))
    return request<{ results: Array<{ status: string; original_name: string; document_id?: number; error?: string }> }>('/documents', { method: 'POST', body: form })
  },
  chats: () => request<{ chats: Array<{ id: number; title: string }> }>('/chats'),
  createChat: () => request<{ chat: { id: number; title: string } }>('/chats', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title: 'New chat' }),
  }),
  messages: (id: number) => request<{ messages: Message[] }>(`/chats/${id}`),
  ask: (id: number, question: string, documentIds: number[], signal?: AbortSignal, requestId?: string) => request<{
    answer: string; citations: Citation[]; not_found: boolean; service_error: string | null; cancelled?: boolean; request_id?: string
  }>(`/chats/${id}/ask`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question, document_ids: documentIds.length ? documentIds : null, request_id: requestId }),
    signal,
  }),
  deleteDocument: (id: number) => request<{ deleted: number }>(`/documents/${id}`, { method: 'DELETE' }),
  cancelRequest: (chatId: number, requestId: string) => request<{ cancelled: boolean }>(`/chats/${chatId}/cancel/${requestId}`, { method: 'POST' }),
  llmProviders: () => request<{ providers: Array<{ provider: string; connected: boolean; models: string[]; error?: string }> }>('/api/llm/providers'),
  llmActive: () => request<{ active: { provider: string; model: string }; health: { connected: boolean; model_loaded: boolean } }>('/api/llm/active'),
  llmSelect: (provider: string, model: string) => request<{ active: { provider: string; model: string } }>('/api/llm/active', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ provider, model }),
  }),
  testAll: async (onProgress?: (event: any) => void, signal?: AbortSignal) => {
    const response = await fetch(`${API}/test/all`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({}),
      signal,
    })
    if (!response.ok || !response.body) {
      let detail = `HTTP ${response.status}`
      try { detail = (await response.json()).detail || detail } catch { /* ignore */ }
      throw new Error(detail)
    }
    const reader = response.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''
    let final: any = null
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      const lines = buffer.split('\\n')
      buffer = lines.pop() || ''
      for (const line of lines) {
        const trimmed = line.trim()
        if (!trimmed.startsWith('data:')) continue
        try {
          const event = JSON.parse(trimmed.slice(5).trim())
          if (event.type === 'all_done') final = event
          else onProgress?.(event)
        } catch { /* ignore malformed */ }
      }
    }
    if (!final) throw new Error('Test-all stream ended without a result')
    return final
  },
  testRun: async (model?: string, onProgress?: (event: any) => void, signal?: AbortSignal) => {
    const response = await fetch(`${API}/test/run`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ model: model || null }),
      signal,
    })
    if (!response.ok || !response.body) {
      let detail = `HTTP ${response.status}`
      try { detail = (await response.json()).detail || detail } catch { /* ignore */ }
      throw new Error(detail)
    }
    const reader = response.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''
    let final: any = null
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      const lines = buffer.split('\\n')
      buffer = lines.pop() || ''
      for (const line of lines) {
        const trimmed = line.trim()
        if (!trimmed.startsWith('data:')) continue
        try {
          const event = JSON.parse(trimmed.slice(5).trim())
          if (event.type === 'result') final = event
          else onProgress?.(event)
        } catch { /* ignore malformed */ }
      }
    }
    if (!final) throw new Error('Test stream ended without a result')
    return final
  },
}
