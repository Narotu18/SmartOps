// @vitest-environment node
import { describe, expect, it, vi } from 'vitest'

const state = vi.hoisted(() => ({ env: {} }))

vi.mock('vite', () => ({
  defineConfig: (config) => config,
  loadEnv: () => state.env,
}))

vi.mock('@vitejs/plugin-vue', () => ({ default: () => ({ name: 'vue-test' }) }))

import config from '../vite.config.js'

describe('vite config', () => {
  it('reads host, port and proxy target from the unified config file', () => {
    state.env = {
      VITE_HOST: '0.0.0.0',
      VITE_PORT: '5173',
      VITE_API_PROXY_TARGET: 'http://127.0.0.1:8000',
    }
    const result = config({ command: 'serve', mode: 'development' })
    expect(result.server).toEqual({
      host: '0.0.0.0',
      port: 5173,
      strictPort: true,
      proxy: { '/api': 'http://127.0.0.1:8000' },
    })
    expect(result.preview).toEqual(result.server)
    expect(result.envDir.replace(/\\/g, '/')).toMatch(/\/smartOps\/?$/)
  })

  it('rejects missing or invalid runtime values', () => {
    for (const port of ['', '0', '65536', '1.5', 'invalid']) {
      state.env = { VITE_PORT: port, VITE_API_PROXY_TARGET: 'http://127.0.0.1:8000' }
      expect(() => config({ command: 'serve', mode: 'development' })).toThrow('VITE_PORT')
    }
    state.env = { VITE_PORT: '5173', VITE_API_PROXY_TARGET: '127.0.0.1:8000' }
    expect(() => config({ command: 'serve', mode: 'development' })).toThrow('VITE_API_PROXY_TARGET')
  })

  it('does not require runtime values for build', () => {
    state.env = {}
    const result = config({ command: 'build', mode: 'production' })
    expect(result.server).toBeUndefined()
    expect(result.preview).toBeUndefined()
    expect(result.envDir.replace(/\\/g, '/')).toMatch(/\/smartOps\/?$/)
  })
})
