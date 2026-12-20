import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import MockAdapter from 'axios-mock-adapter'

const ui = vi.hoisted(() => ({ close: vi.fn(), service: vi.fn(), error: vi.fn() }))
vi.mock('element-plus', () => ({ ElLoading: { service: ui.service }, ElMessage: { error: ui.error } }))

import request, { http, setUnauthorizedHandler } from '../src/utils/request.js'
import { clearSession, readSession, saveSession } from '../src/utils/session.js'
import { login } from '../src/api/auth.js'

const mock = new MockAdapter(http)
const unauthorized = vi.fn()
const session = () => ({ access_token: 'test-token', expires_at: new Date(Date.now() + 60000).toISOString(), user: { id: 1, username: 'operator', role: 'operator' } })

beforeEach(() => {
  vi.clearAllMocks()
  sessionStorage.clear()
  ui.service.mockReturnValue({ close: ui.close })
  setUnauthorizedHandler(unauthorized)
})
afterEach(() => mock.reset())

describe('统一请求与认证', () => {
  it('统一 /api/v1 前缀并返回响应体', async () => {
    mock.onGet('/nodes').reply((config) => {
      expect(config.baseURL).toBe('/api/v1')
      expect(config.headers.get('Authorization')).toBeUndefined()
      return [200, { items: [] }]
    })
    await expect(request({ url: '/nodes' })).resolves.toEqual({ items: [] })
    expect(ui.service).toHaveBeenCalledOnce()
    expect(ui.close).toHaveBeenCalledOnce()
  })

  it('有效令牌使用 Bearer 请求头', async () => {
    saveSession(session())
    mock.onGet('/nodes').reply((config) => {
      expect(config.headers.get('Authorization')).toBe('Bearer test-token')
      return [200, []]
    })
    await request({ url: '/nodes' })
  })

  it('过期令牌不发送', async () => {
    sessionStorage.setItem('smartops.session', JSON.stringify({ ...session(), expires_at: '2000-01-01' }))
    mock.onGet('/nodes').reply((config) => {
      expect(config.headers.get('Authorization')).toBeUndefined()
      return [200, []]
    })
    await request({ url: '/nodes' })
    expect(readSession()).toBeNull()
  })

  it('受保护请求 401 清除会话并触发登录跳转', async () => {
    saveSession(session())
    mock.onGet('/nodes').reply(401, { detail: '登录已失效' })
    await expect(request({ url: '/nodes' })).rejects.toThrow()
    expect(readSession()).toBeNull()
    expect(unauthorized).toHaveBeenCalledOnce()
    expect(ui.error).toHaveBeenCalledWith('登录已失效')
    expect(ui.close).toHaveBeenCalledOnce()
  })

  it('登录失败不触发鉴权重定向', async () => {
    mock.onPost('/login').reply((config) => {
      expect(JSON.parse(config.data)).toEqual({ username: 'operator', password: 'wrong' })
      return [401, { detail: '用户名或密码错误' }]
    })
    await expect(login({ username: 'operator', password: 'wrong' })).rejects.toThrow()
    expect(unauthorized).not.toHaveBeenCalled()
  })

  it('403 保留会话且关闭 loading', async () => {
    saveSession(session())
    mock.onGet('/system').reply(403, { detail: '权限不足' })
    await expect(request({ url: '/system' })).rejects.toThrow()
    expect(readSession()).not.toBeNull()
    expect(unauthorized).not.toHaveBeenCalled()
    expect(ui.close).toHaveBeenCalledOnce()
  })

  it('网络失败与静默请求均释放 loading', async () => {
    mock.onGet('/nodes').networkError()
    await expect(request({ url: '/nodes', silent: true })).rejects.toThrow()
    expect(ui.error).not.toHaveBeenCalled()
    expect(ui.close).toHaveBeenCalledOnce()
  })

  it('并发请求共用 loading，全部结束后关闭', async () => {
    let finish
    mock.onGet('/slow').reply(() => new Promise((resolve) => { finish = resolve }))
    mock.onGet('/fast').reply(200, [])
    const slow = request({ url: '/slow' })
    await request({ url: '/fast' })
    expect(ui.service).toHaveBeenCalledOnce()
    expect(ui.close).not.toHaveBeenCalled()
    finish([200, []])
    await slow
    expect(ui.close).toHaveBeenCalledOnce()
  })

  it('旧请求 401 不清除重新登录得到的会话', async () => {
    saveSession(session())
    mock.onGet('/nodes').reply(() => {
      saveSession({ ...session(), access_token: 'new-token' })
      return [401, {}]
    })
    await expect(request({ url: '/nodes', silent: true })).rejects.toThrow()
    expect(readSession().access_token).toBe('new-token')
    expect(unauthorized).not.toHaveBeenCalled()
  })

  it('可关闭 loading，退出后删除令牌', async () => {
    saveSession(session())
    clearSession()
    mock.onGet('/nodes').reply(200, [])
    await request({ url: '/nodes', loading: false })
    expect(ui.service).not.toHaveBeenCalled()
    expect(readSession()).toBeNull()
  })
})
