import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
  },
  server: {
    port: 5173,
    proxy: {
      // 前端只说 /api，后端地址只在 vite.config 里出现一次
      // 8000 在本机已被另一个服务占用，这里用 8010
      '/api': { target: 'http://127.0.0.1:8010', changeOrigin: true },
    },
  },
})