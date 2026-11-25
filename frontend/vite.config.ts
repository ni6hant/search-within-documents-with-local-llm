import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const target = 'http://127.0.0.1:8000'

export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    proxy: {
      '/api': { target, changeOrigin: true },
      '/documents': { target, changeOrigin: true },
      '/chats': { target, changeOrigin: true },
      '/chunks': { target, changeOrigin: true },
    },
  },
})
