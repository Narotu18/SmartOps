import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import ElementPlus from 'element-plus'
import ClusterFormDialog from '../src/components/clusters/ClusterFormDialog.vue'
import ContractFields from '../src/components/ContractFields.vue'
import { clearSession, saveSession } from '../src/utils/session.js'

const api = vi.hoisted(() => ({ create: vi.fn(), update: vi.fn() }))
vi.mock('../src/api/ops.js', () => ({ createCluster: api.create, updateCluster: api.update }))
const wrappers = []
function login(role = 'admin') {
  saveSession({ access_token: 'token', expires_at: new Date(Date.now() + 60000).toISOString(), user: { id: 1, username: 'admin', role } })
}
function render(props = {}) {
  const wrapper = mount(ClusterFormDialog, {
    props: { modelValue: true, ...props },
    global: { plugins: [ElementPlus, createPinia()], stubs: { ElDialog: { template: '<div><slot /><slot name="footer" /></div>' } } },
  })
  wrappers.push(wrapper)
  return wrapper
}
function button(wrapper, text) {
  return wrapper.findAllComponents({ name: 'ElButton' }).find((item) => item.text() === text)
}
async function click(wrapper, text) {
  button(wrapper, text).vm.$emit('click', new MouseEvent('click'))
  await flushPromises()
}
async function fill(wrapper, values) {
  const fields = wrapper.findComponent(ContractFields)
  fields.vm.$emit('update:modelValue', { ...fields.props('modelValue'), ...values })
  await flushPromises()
}
beforeEach(() => {
  api.create.mockReset(); api.update.mockReset()
  api.create.mockResolvedValue({ id: 3, name: '生产集群' })
  api.update.mockResolvedValue({ id: 2, name: '修改后的集群' })
  clearSession()
  login()
})
afterEach(() => {
  wrappers.splice(0).forEach((wrapper) => wrapper.unmount())
  clearSession()
})

describe('ClusterFormDialog 新建与编辑', () => {
  it('独立新建集群并提交后端契约', async () => {
    const wrapper = render()
    await fill(wrapper, { cluster_code: 'prod-1', name: '生产集群', env: 'prod', region: '上海', owner: '运维组' })
    await click(wrapper, '创建集群')
    expect(api.create).toHaveBeenCalledWith(expect.objectContaining({ cluster_code: 'prod-1', name: '生产集群', env: 'prod', region: '上海', owner: '运维组' }))
    expect(wrapper.emitted('saved')).toEqual([[{ id: 3, name: '生产集群' }]])
    expect(wrapper.emitted('update:modelValue')).toEqual([[false]])
  })

  it('编辑时使用 PATCH，并可修改启停状态', async () => {
    const cluster = { id: 2, cluster_code: 'test-1', name: '测试集群', env: 'test', region: '', owner: '', description: '', status: true }
    const wrapper = render({ cluster })
    await fill(wrapper, { name: '修改后的集群', status: false })
    expect(wrapper.text()).toContain('停用集群会影响其下机器')
    await click(wrapper, '保存修改')
    expect(api.update).toHaveBeenCalledWith(2, expect.objectContaining({ name: '修改后的集群', status: false }))
    expect(api.create).not.toHaveBeenCalled()
  })

  it('保存失败保留输入且不关闭', async () => {
    api.create.mockRejectedValue({ response: { data: { detail: '集群编码或名称已存在' } } })
    const wrapper = render()
    await fill(wrapper, { cluster_code: 'duplicate', name: '重复集群', env: 'prod' })
    await click(wrapper, '创建集群')
    expect(wrapper.text()).toContain('集群编码或名称已存在')
    expect(wrapper.emitted('update:modelValue')).toBeUndefined()
    expect(wrapper.findComponent(ContractFields).props('modelValue').name).toBe('重复集群')
  })

  it('重复点击只提交一次', async () => {
    let resolve
    api.create.mockReturnValue(new Promise((done) => { resolve = done }))
    const wrapper = render()
    await fill(wrapper, { cluster_code: 'prod-1', name: '生产集群', env: 'prod' })
    button(wrapper, '创建集群').vm.$emit('click', new MouseEvent('click'))
    button(wrapper, '创建集群').vm.$emit('click', new MouseEvent('click'))
    await flushPromises()
    expect(api.create).toHaveBeenCalledTimes(1)
    resolve({ id: 3 })
    await flushPromises()
  })

  it('viewer 不能提交', async () => {
    login('viewer')
    const wrapper = render()
    expect(button(wrapper, '创建集群').props('disabled')).toBe(true)
    await click(wrapper, '创建集群')
    expect(api.create).not.toHaveBeenCalled()
  })
})
