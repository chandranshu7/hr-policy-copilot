import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  server: {
    // Forward API calls to FastAPI, so the browser sees one origin and we need no CORS setup.
    proxy: {
      '/chat': 'http://127.0.0.1:8000',
      '/employees': 'http://127.0.0.1:8000',
    },
  },
})
