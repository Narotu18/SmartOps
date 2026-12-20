import { beforeEach, describe, expect, it, vi } from 'vitest'
import { saveSession } from '../src/utils/session.js'
import { navigation } from '../src/router/navigation.js'

const state = vi.hoisted(() => ({ unauthorized: null }))
vi.mock('../src/utils/request.js', () => ({
  setUnauthorizedHandler: (handler) => { state.unauthorized = handler },
  default: vi.fn(),
}))
import router from '../src/router/index.js'

beforeEach(async () => {
  sessionStorage.clear()
  await router.push('/login')
})

function authenticate() {
  saveSession({ access_token: 'token', expires_at: new Date(Date.now() + 60000).toISOString(), user: { id: 1, username: 'admin', role: 'admin' } })
}

describe('页面路由集成', () => {
  it('未登录保护业务页面并保留回跳参数', async () => {
    await router.push('/nodes?cluster_id=2')
    expect(router.currentRoute.value.path).toBe('/login')
    expect(router.currentRoute.value.query.redirect).toBe('/nodes?cluster_id=2')
  })

  it.each(navigation)('菜单 $path 对应可访问的页面和布局', async (item) => {
    authenticate()
    await router.push(item.path)
    expect(router.currentRoute.value.path).toBe(item.path)
    expect(router.currentRoute.value.matched).toHaveLength(2)
    expect(router.currentRoute.value.meta.title).toBeTruthy()
  }, 15000)

  it('节点详情路由正确传递节点 ID', async () => {
    authenticate()
    await router.push('/nodes/12')
    expect(router.currentRoute.value.name).toBe('node-detail')
    expect(router.currentRoute.value.params.id).toBe('12')
  })

  it('已登录访问登录页回到大盘', async () => {
    authenticate()
    await router.push('/dashboard')
    await router.push('/login')
    expect(router.currentRoute.value.path).toBe('/dashboard')
  })

  it('401 回调跳转登录并保留当前路径', async () => {
    authenticate()
    await router.push('/risk-rules')
    sessionStorage.clear()
    state.unauthorized()
    await vi.waitFor(() => expect(router.currentRoute.value.path).toBe('/login'))
    expect(router.currentRoute.value.query.redirect).toBe('/risk-rules')
  })

  it('未知路径安全回到大盘', async () => {
    authenticate()
    await router.push('/missing-page')
    expect(router.currentRoute.value.path).toBe('/dashboard')
  })
})
