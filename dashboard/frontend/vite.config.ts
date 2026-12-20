import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

// The dashboard server: autopromptix serve
const server = 'http://127.0.0.1:8001'

export default defineConfig({
  plugins: [react()],
  resolve: {
    // The default path leads to CommonJS files, whose default export Vite does not unwrap: the
    // built page would stay blank.
    alias: [{ find: /^@mui\/icons-material\/(\w+)$/, replacement: '@mui/icons-material/esm/$1' }],
  },
  server: {
    port: 3000,
    proxy: {
      '/api': server,
      '/socket.io': { target: server, ws: true },
    },
  },
  build: {
    // Where the Python package serves it from.
    outDir: '../../autopromptix/static',
    emptyOutDir: true,
  },
  test: {
    environment: 'jsdom',
    setupFiles: './src/test/setup.ts',
    server: { deps: { inline: [/@mui\/icons-material/] } },
  },
})
