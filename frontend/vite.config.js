import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { fileURLToPath, URL } from 'node:url'

// Build output goes directly into the Python package's static dir so that
// `xdl serve` picks up the compiled frontend without a manual copy step.
const distDir = fileURLToPath(new URL('../xdl/static/dist', import.meta.url))

export default defineConfig({
  plugins: [vue()],
  build: {
    outDir: distDir,
    emptyOutDir: true,
  },
  server: {
    proxy: {
      '/api': 'http://127.0.0.1:8080',
      '/media': 'http://127.0.0.1:8080',
      '/thumb': 'http://127.0.0.1:8080',
    },
  },
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
})
