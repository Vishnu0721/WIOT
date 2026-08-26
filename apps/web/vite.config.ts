import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { defineConfig, type ProxyOptions } from 'vite'
import react from '@vitejs/plugin-react'

const __dirname = path.dirname(fileURLToPath(import.meta.url))

function apiProxy(): ProxyOptions {
  return {
    target: 'http://127.0.0.1:8000',
    changeOrigin: true,
    // Uvicorn --reload briefly drops the socket; give cold Atlas calls room.
    timeout: 60_000,
    proxyTimeout: 60_000,
    configure(proxy) {
      proxy.on('error', (err, _req, res) => {
        const message =
          err instanceof Error ? err.message : 'Portal API proxy error'
        console.warn(`[vite proxy] ${message}`)
        // http-proxy may pass a raw ServerResponse or a socket.
        const response = res as
          | { headersSent?: boolean; writeHead?: Function; end?: Function }
          | undefined
        if (
          response &&
          typeof response.writeHead === 'function' &&
          typeof response.end === 'function' &&
          !response.headersSent
        ) {
          response.writeHead(503, { 'Content-Type': 'application/json' })
          response.end(
            JSON.stringify({
              ok: false,
              error: {
                code: 'API_UNAVAILABLE',
                message:
                  'Portal API is unreachable (not running or restarting on :8000). Wait a second and retry.',
              },
            }),
          )
        }
      })
    },
  }
}

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
    },
  },
  server: {
    // Bind IPv4 explicitly so the portal URL matches the API (127.0.0.1).
    // Using localhost (::1) → 127.0.0.1 API triggers Chrome "Failed to fetch"
    // (Private Network Access) even when the API is healthy.
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: {
      // Same-origin /api + /health in dev — avoids CORS/PNA entirely.
      '/api': apiProxy(),
      '/health': apiProxy(),
    },
  },
})
