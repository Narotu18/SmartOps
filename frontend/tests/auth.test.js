import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

vi.mock('../src/api/auth.js', () => ({ login: vi.fn() }))
import { login } from '../src/api/auth.js'
import { useAuthStore } from '../src/stores/auth.js'
import { readSession } from '../src/utils/session.js'
import { safeRedirect } from '../src/router/navigation.js'

beforeEach(() => {
  sessionStorage.clear()
  setActivePinia(createPinia())
})

describe('登录状态与安全回跳', () => {
  it('保存真实登录响应并同步 Pinia，退出清理状态', async () => {
    const response = { access_token: 'token', expires_at: new Date(Date.now() + 60000).toISOString(), user: { id: 1, username: 'admin', role: 'admin' } }
    login.mockResolvedValue(response)
    const store = useAuthStore()
    expect(store.isAuthenticated).toBe(false)
    await store.signIn({ username: 'admin', password: 'test' })
    expect(store.user.username).toBe('admin')
    expect(readSession().access_token).toBe('token')
    store.signOut()
    expect(store.isAuthenticated).toBe(false)
    expect(store.user).toBeNull()
  })

  it('不接受缺失令牌的登录响应', async () => {
    login.mockResolvedValue({ user: {} })
    await expect(useAuthStore().signIn({})).rejects.toThrow('登录响应')
    expect(readSession()).toBeNull()
  })

  it.each(['https://evil.example', '//evil.example', '/\\evil.example', '/login', undefined])('拒绝危险回跳 %s', (value) => {
    expect(safeRedirect(value)).toBe('/dashboard')
  })

  it('保留站内路径和查询参数', () => {
    expect(safeRedirect('/nodes/12?tab=metrics')).toBe('/nodes/12?tab=metrics')
  })
})
