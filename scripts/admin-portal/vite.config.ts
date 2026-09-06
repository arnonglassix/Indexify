import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const apiProxy = process.env.VITE_API_PROXY || 'http://127.0.0.1:8777'
const proxy = {
  '/v1': { target: apiProxy, changeOrigin: true },
  '/qa': { target: apiProxy, changeOrigin: true },
  '/api': { target: apiProxy, changeOrigin: true, ws: true },
  '/live': { target: apiProxy, changeOrigin: true },
  '/health': { target: apiProxy, changeOrigin: true },
  '/docs': { target: apiProxy, changeOrigin: true },
  '/dashboard.html': { target: apiProxy, changeOrigin: true },
  '/catalogs': { target: apiProxy, changeOrigin: true },
  '/mcp': { target: apiProxy, changeOrigin: true },
}

export default defineConfig({
  base: './',
  plugins: [react()],
  server: {
    host: '0.0.0.0',
    port: 3000,
    proxy,
  },
  preview: {
    host: '0.0.0.0',
    port: 3000,
    allowedHosts: true,
    proxy,
  },
  build: {
    outDir: 'dist',
  },
})
