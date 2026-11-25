import React, { useState } from 'react'
import axios from 'axios'

interface Message {
  id?: number
  role: 'user' | 'assistant' | 'system'
  content: string
}

const ChatPage = () => {
  const [messages, setMessages] = useState<Message[]>([])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const sendMessage = async () => {
    if (!input.trim()) return

    try {
      setLoading(true)
      setError('')

      // Add user message to history
      setMessages((prev) => [...prev, { role: 'user', content: input }])

      const response = await axios.post('/chats/1/messages/answer', {
        user_messages: [{ role: 'user', content: input }]
      })

      // Add assistant response to history
      setMessages((prev) => [
        ...prev,
        { role: 'assistant', content: response.data.answer }
      ])

      setInput('')
    } catch (err: any) {
      console.error(err)
      setError(err.response?.data || 'Failed to generate answer')
    } finally {
      setLoading(false)
    }
  }

  const handleSendMessage = (e: React.ChangeEvent<HTMLInputElement>) => {
    setInput(e.target.value)
  }

  return (
    <div className="chat-container">
      <h2>Ask a Question</h2>
      <div className="messages">
        {messages.map((msg, idx) => (
          <div key={idx} className={`message ${msg.role}`}>
            <strong>{msg.role === 'user' ? 'You:' : msg.role === 'system' ? '(System)' : 'Assistant:')}</strong>
            <p>{msg.content}</p>
          </div>
        ))}
      </div>

      {error && <div className="error-message">{error}</div>}

      <form onSubmit={(e: React.FormEvent) => { e.preventDefault(); sendMessage() }}>
        <input
          type="text"
          value={input}
          onChange={handleSendMessage}
          placeholder="Ask a question about your documents..."
          disabled={loading}
        />
        <button type="submit" disabled={loading}>Send</button>
      </form>

      {messages.length > 0 && (
        <Link to="/" className="back-link">← Back to Documents</Link>
      )}
    </div>
  )
}

export default ChatPage
