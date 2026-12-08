import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// The /api proxy forwards browser calls to the local FastAPI backend
// (see PRD 07). If the backend is unavailable, the UI falls back to
// clearly labeled demo data.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.ts'],
    css: false,
  },
})
