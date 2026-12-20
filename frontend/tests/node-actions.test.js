import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia } from 'pinia'
import ElementPlus from 'element-plus'
import NodeActionDialog from '../src/components/nodes/NodeActionDialog.vue'
import ContractFields from '../src/components/ContractFields.vue'
import request from '../src/utils/request.js'
import { clearSession, saveSession } from '../src/utils/session.js'

vi.mock('../src/utils/request.js', () => ({ default: vi.fn() }))
const node = { id: 3, cluster_id: 7, hostname: 'node-3', ip: '192.0.2.3', ssh_user: 'cloud', ssh_port: 22, monitor_enabled: true, collect_interval_sec: 300 }
const wrappers = []
function login(role = 'operator') {
  saveSession({ access_token: 'test-token', expires_at: new Date(Date.now() + 60000).toISOString(), user: { id: 1, username: 'test', role } })
}
function render(action = 'edit', props = {}) {
  const wrapper = mount(NodeActionDialog, { props: { modelValue: true, node, action, ...props }, global: { plugins: [ElementPlus, createPinia()], stubs: { ElDialog: { template: '<div><slot /><slot name="footer" /></div>' } } } })
  wrappers.push(wrapper)
  return wrapper
}
const buttons = (wrapper) => wrapper.findAllComponents({ name: 'ElButton' })
async function submit(wrapper) { buttons(wrapper).at(-1).vm.$emit('click', new MouseEvent('click')); await flushPromises() }
const secrets = (wrapper) => wrapper.findAllComponents({ name: 'ElInput' }).filter((item) => item.props('autocomplete') === 'new-password')
async function setSecret(wrapper, value = '  test-secret\n') { secrets(wrapper)[0].vm.$emit('update:modelValue', value); await flushPromises() }
async function auth(wrapper, type) {
  const select = wrapper.findComponent({ name: 'ElSelect' })
  select.vm.$emit('update:modelValue', type)
  select.vm.$emit('change', type)
  await flushPromises()
}
beforeEach(() => { vi.resetAllMocks(); clearSession(); login(); request.mockResolvedValue(undefined) })
afterEach(() => { wrappers.splice(0).forEach((wrapper) => wrapper.unmount()); clearSession() })

describe('节点操作契约', () => {
  it('PATCH 只提交可编辑字段，保留集群且禁止注入 ssh_user 或凭据', async () => {
    const wrapper = render()
    const fields = wrapper.findComponent(ContractFields)
    expect(fields.props('fields').some((item) => item.key === 'ssh_user')).toBe(false)
    fields.vm.$emit('update:modelValue', { ...fields.props('modelValue'), hostname: 'edited', ssh_user: 'root', credential: 'forbidden' })
    await submit(wrapper)
    expect(request).toHaveBeenCalledWith(expect.objectContaining({ url: '/nodes/3', method: 'patch', data: expect.objectContaining({ hostname: 'edited', cluster_id: 7 }) }))
    expect(request.mock.calls[0][0].data).not.toHaveProperty('ssh_user')
    expect(request.mock.calls[0][0].data).not.toHaveProperty('credential')
    expect(wrapper.emitted('changed')).toEqual([[{ action: 'edit', id: 3 }]])
  })
  it('编辑校验阻止无效端口', async () => {
    const wrapper = render()
    const fields = wrapper.findComponent(ContractFields)
    fields.vm.$emit('update:modelValue', { ...fields.props('modelValue'), ssh_port: 0 })
    await submit(wrapper)
    expect(request).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('超出有效整数范围')
  })
  it('删除必须确认，取消不请求，确认发送 DELETE', async () => {
    const wrapper = render('delete')
    expect(request).not.toHaveBeenCalled()
    buttons(wrapper)[0].vm.$emit('click', new MouseEvent('click'))
    await flushPromises()
    expect(request).not.toHaveBeenCalled()
    await submit(wrapper)
    expect(request).toHaveBeenCalledWith({ url: '/nodes/3', method: 'delete' })
    expect(wrapper.emitted('changed')).toEqual([[{ action: 'delete', id: 3 }]])
  })
  it.each(['password', 'key'])('PUT %s 凭据保留空白、204 成功并清理秘密', async (type) => {
    let sent
    request.mockImplementation(async (config) => { sent = structuredClone(config); return undefined })
    const wrapper = render('credential')
    await auth(wrapper, type)
    await setSecret(wrapper)
    if (type === 'key') { secrets(wrapper)[1].vm.$emit('update:modelValue', ' passphrase '); await flushPromises() }
    await submit(wrapper)
    expect(sent).toMatchObject({ url: '/nodes/3/credential', method: 'put', silent: true, data: { auth_type: type, secret: '  test-secret\n' } })
    if (type === 'key') expect(sent.data.passphrase).toBe(' passphrase ')
    else expect(sent.data).not.toHaveProperty('passphrase')
    expect(secrets(wrapper).every((item) => item.props('modelValue') === '')).toBe(true)
    expect(request.mock.calls[0][0].data.secret).toBe('')
    expect(wrapper.emitted('changed')).toHaveLength(1)
  })
  it('轮换失败不泄露后端回显，清理秘密且不关闭，可重新录入重试', async () => {
    request.mockRejectedValueOnce({ response: { data: { detail: 'test-secret' } } })
    const wrapper = render('credential')
    await setSecret(wrapper)
    await submit(wrapper)
    expect(wrapper.text()).toContain('凭据轮换失败')
    expect(wrapper.text()).not.toContain('test-secret')
    expect(secrets(wrapper)[0].props('modelValue')).toBe('')
    expect(wrapper.emitted('changed')).toBeUndefined()
    expect(wrapper.emitted('update:modelValue')).toBeUndefined()
    await setSecret(wrapper, 'retry-secret')
    await submit(wrapper)
    expect(wrapper.emitted('changed')).toHaveLength(1)
  })
  it.each([true, false])('连接测试 success=%s 按实际结果展示耗时和消息', async (success) => {
    request.mockResolvedValue({ success, duration_ms: 17, message: 'SSH response' })
    const wrapper = render('test')
    await submit(wrapper)
    expect(request).toHaveBeenCalledWith({ url: '/nodes/3/test-connection', method: 'post' })
    expect(wrapper.find('.action-result').text()).toContain(`${success ? '连接成功' : '连接失败'} · 17 ms · SSH response`)
    expect(wrapper.findAllComponents({ name: 'ElAlert' }).at(-1).props('type')).toBe(success ? 'success' : 'error')
    expect(wrapper.emitted('changed')).toBeUndefined()
  })
  it('手动采集立即关闭弹窗并交由页面后台执行，不阻塞操作', async () => {
    const wrapper = render('collect')
    await submit(wrapper)
    expect(request).not.toHaveBeenCalled()
    expect(wrapper.emitted('collect-request')).toEqual([[{ id: 3, node: expect.objectContaining({ id: 3, hostname: 'node-3' }) }]])
    expect(wrapper.emitted('update:modelValue')).toEqual([[false]])
    expect(wrapper.emitted('changed')).toBeUndefined()
  })
  it.each(['edit', 'delete', 'test'])('%s HTTP 失败保留真实错误并允许重试', async (action) => {
    request.mockRejectedValueOnce({ response: { data: { detail: '服务暂不可用' } } })
    const wrapper = render(action)
    await submit(wrapper)
    expect(wrapper.text()).toContain('服务暂不可用')
    expect(wrapper.emitted('changed')).toBeUndefined()
    expect(buttons(wrapper).at(-1).props('loading')).toBe(false)
  })
  it('test 畸形响应不伪造成功', async () => {
    const action = 'test'
    request.mockResolvedValue({})
    const wrapper = render(action)
    await submit(wrapper)
    expect(wrapper.text()).toContain('响应格式无效')
    expect(wrapper.emitted('changed')).toBeUndefined()
  })
})

describe('节点操作权限、防重与生命周期', () => {
  it.each(['edit', 'delete', 'credential', 'test', 'collect'])('viewer 禁止 %s 包括直接触发提交', async (action) => {
    login('viewer')
    const wrapper = render(action)
    expect(buttons(wrapper).at(-1).props('disabled')).toBe(true)
    await submit(wrapper)
    expect(request).not.toHaveBeenCalled()
  })
  it.each(['operator', 'admin'])('%s 允许操作', async (role) => {
    login(role)
    await submit(render('delete'))
    expect(request).toHaveBeenCalledTimes(1)
  })
  it('请求中防重、阻止取消、切换目标后忽略旧结果', async () => {
    let resolve
    request.mockReturnValueOnce(new Promise((done) => { resolve = done }))
    const wrapper = render('test')
    await submit(wrapper)
    expect(buttons(wrapper).at(-1).props('loading')).toBe(true)
    await submit(wrapper)
    buttons(wrapper)[0].vm.$emit('click', new MouseEvent('click'))
    expect(wrapper.emitted('update:modelValue')).toBeUndefined()
    expect(request).toHaveBeenCalledTimes(1)
    await wrapper.setProps({ node: { ...node, id: 4 } })
    await submit(wrapper)
    expect(request).toHaveBeenCalledTimes(1)
    resolve({ success: true, duration_ms: 1, message: '旧结果' })
    await flushPromises()
    expect(wrapper.text()).not.toContain('旧结果')
    expect(buttons(wrapper).at(-1).props('loading')).toBe(false)
  })
  it('切换认证、撤销权限、关闭与换节点均清理秘密', async () => {
    const wrapper = render('credential')
    await setSecret(wrapper)
    await auth(wrapper, 'key')
    expect(secrets(wrapper)[0].props('modelValue')).toBe('')
    await setSecret(wrapper)
    login('viewer')
    await flushPromises()
    expect(secrets(wrapper)[0].props('modelValue')).toBe('')
    await submit(wrapper)
    expect(request).not.toHaveBeenCalled()
    login()
    await setSecret(wrapper)
    await wrapper.setProps({ modelValue: false })
    expect(secrets(wrapper)[0].props('modelValue')).toBe('')
    await wrapper.setProps({ modelValue: true })
    await setSecret(wrapper)
    await wrapper.setProps({ node: { ...node, id: 4 } })
    expect(secrets(wrapper)[0].props('modelValue')).toBe('')
  })
  it('卸载后异步响应不发出成功事件', async () => {
    let resolve
    request.mockReturnValueOnce(new Promise((done) => { resolve = done }))
    const wrapper = render('delete')
    await submit(wrapper)
    wrapper.unmount()
    resolve(undefined)
    await flushPromises()
    expect(wrapper.emitted('changed')).toBeUndefined()
  })
})
