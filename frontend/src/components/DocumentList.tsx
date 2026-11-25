import React from 'react'
import { Link } from 'react-router-dom'
import axios from 'axios'

interface Document {
  id: number
  original_name: string
  stored_path: string
  sha256: string
  size_bytes: number
  page_count: number
  status: string
  error_message?: string
}

const formatBytes = (bytes: number) => {
  if (bytes < 1024) return bytes + ' B'
  if (bytes < 1048576) return (bytes / 1024).toFixed(1) + ' KB'
  if (bytes < 1073741824) return (bytes / 1048576).toFixed(2) + ' MB'
  return (bytes / 1073741824).toFixed(2) + ' GB'
}

const DocumentList = () => {
  const [documents, setDocuments] = React.useState<Document[]>([])
  const [loading, setLoading] = React.useState(true)
  const [error, setError] = React.useState('')

  const fetchDocuments = async () => {
    try {
      setLoading(true)
      const response = await axios.get('/documents')
      setDocuments(response.data.documents)
      setError('')
    } catch (err: any) {
      console.error(err)
      setError('Failed to load documents')
    } finally {
      setLoading(false)
    }
  }

  const handleUpload = async () => {
    const files = await window.prompt('Select PDF files', '')
    if (!files) return

    // In a real app, you'd use the browser's file input API
    // This is a simplified approach for demonstration
    alert('File selection required. Use the upload form in the UI.')
  }

  const handleDelete = async (documentId: number) => {
    if (!window.confirm('Are you sure you want to delete this document?')) return
    try {
      await axios.delete(`/documents/${documentId}`)
      fetchDocuments()
    } catch (err: any) {
      console.error(err)
      setError('Failed to delete document')
    }
  }

  if (loading) return <div className="loading">Loading documents...</div>

  return (
    <div className="document-list">
      <h2>Documents</h2>
      <button onClick={handleUpload} className="upload-btn">+ Upload PDFs</button>
      {documents.length === 0 ? (
        <p>No documents uploaded yet. Click "Upload PDFs" to get started.</p>
      ) : (
        <>
          <div className="document-grid">
            {documents.map((doc) => (
              <div key={doc.id} className={`document-card ${doc.status}`}>
                <h3>{doc.original_name}</h3>
                <div className="meta">
                  <span className="status-badge status-{doc.status.toLowerCase()}">{doc.status}</span>
                  <span>{formatBytes(doc.size_bytes)}</span>
                  <span>{doc.page_count} pages</span>
                </div>
                {doc.error_message && (
                  <p className="error-message">⚠️ {doc.error_message}</p>
                )}
                <button onClick={() => handleDelete(doc.id)} className="delete-btn">🗑️ Delete</button>
              </div>
            ))}
          </div>

          {documents.length > 0 && (
            <Link to="/chat" className="back-link">Continue to Chat →</Link>
          )}
        </>
      )}
    </div>
  )
}

export default DocumentList
