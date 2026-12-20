import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import ElementPlus from 'element-plus'
import Clusters from '../src/views/Clusters.vue'
import { clearSession, saveSession } from '../src/utils/session.js'

const state = vi.hoisted(() => ({
  list: vi.fn(), update: vi.fn(), remove: vi.fn(), push: vi.fn(),
  success: vi.fn(), error: vi.fn(), confirm: vi.fn(),
}))
vi.mock('../src/api/ops.js', () => ({ listClusters: state.list, updateCluster: state.update, deleteCluster: state.remove }))
vi.mock('vue-router', () => ({ useRouter: () => ({ push: state.push }) }))
vi.mock('element-plus', async (importOriginal) => {
  const actual = await importOriginal()
  return { ...actual, ElMessage: { success: state.success, error: state.error }, ElMessageBox: { confirm: state.confirm } }
})
const cluster = { id: 2, cluster_code: 'test-1', name: '测试集群', env: 'test', region: '', owner: '', description: '', status: true, version: 1, updated_at: '2026-12-18T08:00:00Z' }
const wrappers = []
function login(role = 'admin') {
  saveSession({ access_token: 'token', expires_at: new Date(Date.now() + 60000).toISOString(), user: { id: 1, username: 'admin', role } })
}
async function render() {
  const wrapper = mount(Clusters, { global: { plugins: [ElementPlus, createPinia()] } })
  wrappers.push(wrapper)
  await flushPromises()
  return wrapper
}
function button(wrapper, text) {
  return wrapper.findAllComponents({ name: 'ElButton' }).find((item) => item.text() === text)
}
async function click(wrapper, text) {
  button(wrapper, text).vm.$emit('click', new MouseEvent('click'))
  await flushPromises()
}
beforeEach(() => {
  vi.clearAllMocks()
  state.list.mockResolvedValue({ items: [cluster], total: 1, page: 1, page_size: 20 })
  state.remove.mockResolvedValue(undefined)
  state.confirm.mockResolvedValue('confirm')
  clearSession()
  login()
})
afterEach(() => {
  wrappers.splice(0).forEach((wrapper) => wrapper.unmount())
  clearSession()
})

describe('集群删除防御交互', () => {
  it('确认后删除并刷新列表', async () => {
    const wrapper = await render()
    await click(wrapper, '删除')
    expect(state.confirm).toHaveBeenCalledWith(expect.stringContaining('仅允许删除没有有效节点的集群'), '删除集群', expect.any(Object))
    expect(state.remove).toHaveBeenCalledWith(2)
    expect(state.success).toHaveBeenCalledWith('集群已删除')
    expect(state.list).toHaveBeenCalledTimes(2)
  })

  it('后端拒绝删除时展示绑定节点原因', async () => {
    state.remove.mockRejectedValue({ response: { data: { detail: '集群下仍有 3 台有效节点，不能删除' } } })
    const wrapper = await render()
    await click(wrapper, '删除')
    expect(state.error).toHaveBeenCalledWith('集群下仍有 3 台有效节点，不能删除')
    expect(state.success).not.toHaveBeenCalled()
    expect(state.list).toHaveBeenCalledTimes(1)
  })

  it('取消确认不调用删除，viewer 无删除权限', async () => {
    state.confirm.mockRejectedValue(new Error('cancel'))
    const wrapper = await render()
    await click(wrapper, '删除')
    expect(state.remove).not.toHaveBeenCalled()
    wrapper.unmount()
    login('viewer')
    const readonly = await render()
    expect(button(readonly, '删除').props('disabled')).toBe(true)
  })
})
