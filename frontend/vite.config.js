import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  // The API shares the page's origin, so the session cookie works without CORS
  server: { proxy: { '/api': 'http://127.0.0.1:8000' } },
})
