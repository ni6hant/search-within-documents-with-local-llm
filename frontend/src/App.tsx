import React from 'react'
import { BrowserRouter, Routes, Route, Link } from 'react-router-dom'
import { DocumentList } from './components/DocumentList'
import ChatPage from './pages/ChatPage'
import './App.css'

function App() {
  return (
    <BrowserRouter>
      <div className="app">
        <nav className="navbar">
          <Link to="/">Local PDF Intelligence</Link>
          <button onClick={() => window.location.reload()} className="refresh-btn">
            🔄 Refresh
          </button>
        </nav>
        <main className="main-content">
          <Routes>
            <Route path="/" element={<DocumentList />} />
            <Route path="/chat" element={<ChatPage />} />
          </Routes>
        </main>
      </div>
    </BrowserRouter>
  )
}

export default App
