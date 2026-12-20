import { fileURLToPath } from 'node:url'
import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'

const projectRoot = fileURLToPath(new URL('..', import.meta.url))

export default defineConfig(({ command, mode }) => {
  const env = loadEnv(mode, projectRoot, '')
  const config = { plugins: [vue()], envDir: projectRoot }
  if (command === 'serve') {
    const port = Number(env.VITE_PORT)
    if (!Number.isInteger(port) || port < 1 || port > 65535) {
      throw new Error('请在项目根目录 .env 配置现有前端端口 VITE_PORT（1–65535），不会自动分配或更改端口')
    }
    const target = env.VITE_API_PROXY_TARGET
    if (!target || !/^https?:\/\//.test(target)) {
      throw new Error('请在项目根目录 .env 配置真实后端地址 VITE_API_PROXY_TARGET')
    }
    config.server = { port, strictPort: true, proxy: { '/api': target } }
    if (env.VITE_HOST) {
      config.server.host = env.VITE_HOST
    }
    config.preview = { port, strictPort: true, proxy: { '/api': target } }
    if (env.VITE_HOST) {
      config.preview.host = env.VITE_HOST
    }
  }
  return config
})
